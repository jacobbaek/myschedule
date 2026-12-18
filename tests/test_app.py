import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app


class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = {
            "TESTING": True,
            "DATABASE": str(Path(self.temp.name) / "calendar.db"),
        }
        self.client = create_app(self.config).test_client()
        self.event = {
            "title": "주간 계획",
            "date": "2026-12-18",
            "start_time": "09:00",
            "end_time": "10:00",
            "kind": "event",
            "color": "blue",
            "notes": "회의 메모",
            "completed": False,
        }

    def test_create_update_persist_and_delete(self):
        response = self.client.post("/api/events", json=self.event)
        self.assertEqual(response.status_code, 201)
        event_id = response.json["id"]
        updated = {**self.event, "kind": "task", "color": "green", "completed": True}
        response = self.client.put(f"/api/events/{event_id}", json=updated)
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.json["completed"], True)
        self.assertEqual(response.json["color"], "green")
        restarted_client = create_app(self.config).test_client()
        result = restarted_client.get("/api/events?start=2026-12-14&end=2026-12-21")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["events"], [{**updated, "id": event_id}])
        self.assertEqual(self.client.delete(f"/api/events/{event_id}").status_code, 204)
        self.assertEqual(self.client.delete(f"/api/events/{event_id}").status_code, 404)
        self.assertEqual(self.client.put(f"/api/events/{event_id}", json=updated).status_code, 404)

    def test_week_range_is_end_exclusive_and_sorted(self):
        for day, start in [("2026-12-21", "09:00"), ("2026-12-14", "09:30"), ("2026-12-14", "09:00"), ("2026-12-13", "09:00")]:
            response = self.client.post("/api/events", json={
                **self.event, "date": day, "start_time": start,
            })
            self.assertEqual(response.status_code, 201)
        rows = self.client.get("/api/events?start=2026-12-14&end=2026-12-21").json["events"]
        self.assertEqual([(row["date"], row["start_time"]) for row in rows], [
            ("2026-12-14", "09:00"), ("2026-12-14", "09:30"),
        ])

    def test_invalid_input_never_creates_event(self):
        cases = [
            {"title": " "}, {"title": "x" * 101}, {"date": "2026-02-30"},
            {"date": "20261218"}, {"date": None}, {"start_time": "25:00"},
            {"start_time": "9:00"}, {"end_time": "09:00"}, {"end_time": "08:59"},
            {"kind": "other"}, {"color": "#ffffff"}, {"color": []},
            {"completed": "false"},
            {"notes": "x" * 2001},
        ]
        for changes in cases:
            with self.subTest(changes=changes):
                response = self.client.post("/api/events", json={**self.event, **changes})
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json)
        self.assertEqual(self.client.post("/api/events", json=[]).status_code, 400)
        self.assertEqual(self.client.post("/api/events", data="{", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post("/api/events", data="text").status_code, 415)
        self.assertEqual(self.client.get("/api/events?start=2026-12-14&end=2026-12-21").json, {"events": []})

    def test_invalid_ranges(self):
        for query in ["", "?start=bad&end=2026-12-21", "?start=2026-12-21&end=2026-12-14", "?start=2026-01-01&end=2028-01-01"]:
            self.assertEqual(self.client.get(f"/api/events{query}").status_code, 400)

    def test_regular_event_cannot_be_completed(self):
        response = self.client.post("/api/events", json={**self.event, "completed": True})
        self.assertEqual(response.status_code, 201)
        self.assertIs(response.json["completed"], False)

    def test_page_and_assets(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("나의 일주일", response.text)
        for path in ["/static/app.js", "/static/style.css"]:
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)

    def test_daily_and_weekly_repeat_includes_end_and_tasks_are_independent(self):
        for frequency, until, expected in [
            ("daily", "2026-12-20", ["2026-12-18", "2026-12-19", "2026-12-20"]),
            ("weekly", "2027-01-01", ["2026-12-18", "2026-12-25", "2027-01-01"]),
        ]:
            with self.subTest(frequency=frequency):
                response = self.client.post("/api/events/repeat", json={
                    **self.event, "frequency": frequency, "until": until,
                    "kind": "task", "completed": True, "color": "pink",
                })
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.json, {
                    "created": 3, "first_date": expected[0], "last_date": expected[-1],
                })
        rows = self.client.get("/api/admin/backup").json["events"]
        self.assertEqual([row["date"] for row in rows], [
            "2026-12-18", "2026-12-19", "2026-12-20",
            "2026-12-18", "2026-12-25", "2027-01-01",
        ])
        self.assertTrue(all(not row["completed"] and row["color"] == "pink" for row in rows))
        first = rows[0]
        response = self.client.put(f'/api/events/{first["id"]}', json={**first, "completed": True})
        self.assertEqual(response.status_code, 200)
        persisted = create_app(self.config).test_client().get("/api/admin/backup").json["events"]
        self.assertEqual([row["completed"] for row in persisted], [True, False, False, False, False, False])

    def test_monthly_repeat_skips_missing_days_without_drifting(self):
        for start, until, expected in [
            ("2028-01-31", "2028-05-30", ["2028-01-31", "2028-03-31"]),
            ("2028-01-29", "2028-03-29", ["2028-01-29", "2028-02-29", "2028-03-29"]),
            ("2026-12-18", "2026-12-18", ["2026-12-18"]),
            ("9999-12-31", "9999-12-31", ["9999-12-31"]),
        ]:
            with self.subTest(start=start):
                response = self.client.post("/api/events/repeat", json={
                    **self.event, "date": start, "frequency": "monthly", "until": until,
                })
                self.assertEqual(response.status_code, 201)
                rows = self.client.get("/api/admin/backup").json["events"]
                self.assertEqual([row["date"] for row in rows][-len(expected):], expected)
                self.assertEqual(response.json["created"], len(expected))

    def test_invalid_repeat_leaves_data_unchanged(self):
        for changes in [
            {"until": None}, {"until": "2026-12-17"}, {"until": "2040-01-01"},
            {"until": "2026-02-30"}, {"frequency": "yearly"}, {"frequency": []},
            {"end_time": "08:00"}, {"color": []},
        ]:
            with self.subTest(changes=changes):
                response = self.client.post("/api/events/repeat", json={
                    **self.event, "frequency": "daily", "until": "2026-12-20", **changes,
                })
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json)
        self.assertEqual(self.client.post("/api/events/repeat", json=[]).status_code, 400)
        self.assertEqual(self.client.get("/api/admin/backup").json["events"], [])

    def test_backup_restore_roundtrip_replaces_and_preserves_fields(self):
        event = self.client.post("/api/events", json=self.event).json
        task = self.client.post("/api/events", json={
            **self.event, "kind": "task", "completed": True, "color": "green",
            "date": "2027-01-04", "title": "완료한 할 일",
        }).json
        backup = self.client.get("/api/admin/backup")
        self.assertIn("attachment;", backup.headers["Content-Disposition"])
        self.assertEqual(backup.headers["Cache-Control"], "no-store")
        self.assertEqual(backup.json["format"], "myschedule")
        self.assertEqual(backup.json["version"], 1)
        self.assertEqual(backup.json["events"], [event, task])
        self.client.post("/api/events", json={**self.event, "title": "복원으로 사라질 항목"})
        response = self.client.post("/api/admin/restore", json=backup.json)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"restored": 2})
        restarted = create_app(self.config).test_client()
        self.assertEqual(restarted.get("/api/admin/backup").json["events"], [event, task])
        self.assertEqual(self.client.post("/api/events", json=self.event).status_code, 201)

    def test_invalid_backup_does_not_replace_existing_data(self):
        saved = self.client.post("/api/events", json=self.event).json
        valid = self.client.get("/api/admin/backup").json
        for invalid in [
            [], {}, {**valid, "version": True}, {**valid, "version": 2},
            {**valid, "format": "other"}, {**valid, "events": {}},
            {**valid, "events": [saved, saved]},
            {**valid, "events": [saved, {**saved, "id": 2, "date": "bad"}]},
            {**valid, "events": [{**saved, "id": True}]},
            {**valid, "events": [{**saved, "id": 2**63}]},
            {**valid, "events": [{**saved, "id": 0}]},
            {**valid, "events": [{**saved, "extra": "unexpected"}]},
            {**valid, "events": [self.event]},
            {**valid, "events": [None]},
        ]:
            with self.subTest(invalid=invalid):
                response = self.client.post("/api/admin/restore", json=invalid)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json)
                self.assertEqual(self.client.get("/api/admin/backup").json["events"], [saved])

    def test_restore_transaction_rolls_back_on_insert_failure(self):
        saved = self.client.post("/api/events", json=self.event).json
        backup = self.client.get("/api/admin/backup").json
        with sqlite3.connect(self.config["DATABASE"]) as db:
            db.execute("""CREATE TRIGGER reject_restore BEFORE INSERT ON events
                BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        with self.assertLogs("app", level="ERROR"):
            response = self.client.post("/api/admin/restore", json=backup)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.client.get("/api/admin/backup").json["events"], [saved])

    def test_empty_backup_and_upload_limit(self):
        backup = self.client.get("/api/admin/backup").json
        self.client.post("/api/events", json=self.event)
        self.assertEqual(self.client.post("/api/admin/restore", json=backup).json, {"restored": 0})
        self.assertEqual(self.client.get("/api/admin/backup").json["events"], [])
        large_backup = {**backup, "exported_at": " " * (17 * 1024)}
        self.assertEqual(self.client.post("/api/admin/restore", json=large_backup).status_code, 200)
        self.assertEqual(self.client.post("/api/events", json={**self.event, "notes": " " * (17 * 1024)}).status_code, 413)
        self.assertEqual(self.client.post("/api/admin/restore", json={
            **backup, "exported_at": " " * (32 * 1024 * 1024),
        }).status_code, 413)

    def test_admin_page_and_assets(self):
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('id="repeat-form"', response.text)
        self.assertNotIn('name="frequency"', response.text)
        self.assertIn("JSON 백업 / 복원", response.text)
        home = self.client.get("/").text
        self.assertNotIn("admin.js", home)
        self.assertIn('name="frequency"', home)
        self.assertIn('id="repeat-until-field"', home)
        for path in ["/static/admin.js", "/static/admin.css"]:
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
