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


if __name__ == "__main__":
    unittest.main()
