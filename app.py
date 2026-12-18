import os
import re
import sqlite3
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException


COLORS = {
    "blue": "#4f6ef7",
    "purple": "#9561de",
    "green": "#209c81",
    "orange": "#e78b36",
    "pink": "#db6392",
    "slate": "#64748b",
}


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.environ.get(
            "DATABASE_PATH", str(Path(app.instance_path) / "myschedule.db")
        ),
        MAX_CONTENT_LENGTH=16 * 1024,
        JSON_AS_ASCII=False,
    )
    if test_config:
        app.config.update(test_config)
    app.json.ensure_ascii = False

    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"], timeout=10)
            g.db.row_factory = sqlite3.Row
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        if "db" in g:
            g.pop("db").close()

    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    with app.app_context():
        db = get_db()
        db.execute("PRAGMA journal_mode=WAL")
        db.execute(
            """CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('event', 'task')),
                color TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                completed INTEGER NOT NULL DEFAULT 0
            )"""
        )
        db.execute("CREATE INDEX IF NOT EXISTS events_date ON events(date)")
        db.commit()

    def read_date(value):
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("날짜는 YYYY-MM-DD 형식으로 입력해 주세요.")
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValueError("유효한 날짜를 입력해 주세요.") from None

    def validate_event(data):
        if not isinstance(data, dict):
            raise ValueError("올바른 일정 데이터를 보내 주세요.")
        title = data.get("title")
        if not isinstance(title, str) or not 1 <= len(title.strip()) <= 100:
            raise ValueError("제목을 1~100자로 입력해 주세요.")
        read_date(data.get("date"))
        for field in ("start_time", "end_time"):
            value = data.get(field)
            if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}", value):
                raise ValueError("시간은 HH:MM 형식으로 입력해 주세요.")
            try:
                time.fromisoformat(value)
            except ValueError:
                raise ValueError("유효한 시간을 입력해 주세요.") from None
        if data["start_time"] >= data["end_time"]:
            raise ValueError("종료 시간은 시작 시간보다 늦어야 합니다. 자정을 넘는 일정은 나누어 등록해 주세요.")
        if data.get("kind") not in ("event", "task"):
            raise ValueError("일정 또는 할 일을 선택해 주세요.")
        if not isinstance(data.get("color"), str) or data["color"] not in COLORS:
            raise ValueError("지원하는 색상을 선택해 주세요.")
        notes = data.get("notes", "")
        if not isinstance(notes, str) or len(notes) > 2000:
            raise ValueError("메모는 2,000자 이내로 입력해 주세요.")
        completed = data.get("completed", False)
        if not isinstance(completed, bool):
            raise ValueError("완료 여부는 참 또는 거짓이어야 합니다.")
        return (
            title.strip(), data["date"], data["start_time"], data["end_time"],
            data["kind"], data["color"], notes.strip(),
            int(completed and data["kind"] == "task"),
        )

    def serialize(row):
        event = dict(row)
        event["completed"] = bool(event["completed"])
        return event

    @app.before_request
    def restore_upload_limit():
        if request.endpoint == "restore_backup":
            request.max_content_length = 32 * 1024 * 1024

    @app.get("/")
    def index():
        return render_template("index.html", colors=COLORS)

    @app.get("/admin")
    def admin():
        return render_template("admin.html", colors=COLORS)

    @app.post("/api/events/repeat")
    def create_repeated_events():
        data = request.get_json()
        try:
            values = validate_event(data)
            start = read_date(data["date"])
            until = read_date(data.get("until"))
            if not 0 <= (until - start).days <= 3660:
                raise ValueError("종료일은 시작일 이후, 시작일로부터 3,660일 이내로 지정해 주세요.")
            frequency = data.get("frequency")
            if frequency not in ("daily", "weekly", "monthly"):
                raise ValueError("매일, 매주 또는 매월 반복을 선택해 주세요.")
            dates = []
            if frequency == "monthly":
                month = start.year * 12 + start.month - 1
                last_month = until.year * 12 + until.month - 1
                for current in range(month, last_month + 1):
                    year, zero_month = divmod(current, 12)
                    month_number = zero_month + 1
                    if start.day <= monthrange(year, month_number)[1]:
                        occurrence = date(year, month_number, start.day)
                        if occurrence <= until:
                            dates.append(occurrence.isoformat())
            else:
                step = 1 if frequency == "daily" else 7
                dates = [
                    (start + timedelta(days=offset)).isoformat()
                    for offset in range(0, (until - start).days + 1, step)
                ]
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db = get_db()
        with db:
            db.executemany(
                """INSERT INTO events
                (title, date, start_time, end_time, kind, color, notes, completed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [(values[0], day, *values[2:7], 0) for day in dates],
            )
        return jsonify(created=len(dates), first_date=dates[0], last_date=dates[-1]), 201

    @app.get("/api/admin/backup")
    def download_backup():
        rows = get_db().execute("SELECT * FROM events ORDER BY id").fetchall()
        response = jsonify(
            format="myschedule",
            version=1,
            exported_at=datetime.now(timezone.utc).isoformat(),
            events=[serialize(row) for row in rows],
        )
        response.headers["Content-Disposition"] = (
            f'attachment; filename="myschedule-{date.today().isoformat()}.json"'
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/admin/restore")
    def restore_backup():
        data = request.get_json()
        try:
            if (
                not isinstance(data, dict)
                or data.get("format") != "myschedule"
                or type(data.get("version")) is not int
                or data["version"] != 1
                or not isinstance(data.get("events"), list)
            ):
                raise ValueError("지원하는 myschedule JSON 백업 파일이 아닙니다.")
            rows = []
            ids = set()
            fields = {
                "id", "title", "date", "start_time", "end_time",
                "kind", "color", "notes", "completed",
            }
            for index, event in enumerate(data["events"], start=1):
                if not isinstance(event, dict) or set(event) != fields:
                    raise ValueError(f"{index}번째 항목의 필드가 올바르지 않습니다.")
                event_id = event["id"]
                if (
                    type(event_id) is not int
                    or not 1 <= event_id <= 9223372036854775807
                    or event_id in ids
                ):
                    raise ValueError(f"{index}번째 항목의 ID가 잘못되었거나 중복되었습니다.")
                rows.append((event_id, *validate_event(event)))
                ids.add(event_id)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db = get_db()
        with db:
            db.execute("DELETE FROM events")
            db.executemany(
                """INSERT INTO events
                (id, title, date, start_time, end_time, kind, color, notes, completed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )
        return jsonify(restored=len(rows))

    @app.get("/api/events")
    def list_events():
        try:
            start = read_date(request.args.get("start"))
            end = read_date(request.args.get("end"))
            if not 0 < (end - start).days <= 366:
                raise ValueError("조회 기간은 1~366일이어야 합니다.")
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        rows = get_db().execute(
            "SELECT * FROM events WHERE date >= ? AND date < ? ORDER BY date, start_time, id",
            (start.isoformat(), end.isoformat()),
        ).fetchall()
        return jsonify(events=[serialize(row) for row in rows])

    @app.post("/api/events")
    def create_event():
        try:
            values = validate_event(request.get_json())
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db = get_db()
        with db:
            cursor = db.execute(
                """INSERT INTO events
                (title, date, start_time, end_time, kind, color, notes, completed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                values,
            )
        row = db.execute("SELECT * FROM events WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return jsonify(serialize(row)), 201

    @app.put("/api/events/<int:event_id>")
    def update_event(event_id):
        try:
            values = validate_event(request.get_json())
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        db = get_db()
        with db:
            cursor = db.execute(
                """UPDATE events SET title=?, date=?, start_time=?, end_time=?,
                kind=?, color=?, notes=?, completed=? WHERE id=?""",
                (*values, event_id),
            )
        if not cursor.rowcount:
            return jsonify(error="일정을 찾을 수 없습니다."), 404
        return jsonify(serialize(db.execute(
            "SELECT * FROM events WHERE id = ?", (event_id,)
        ).fetchone()))

    @app.delete("/api/events/<int:event_id>")
    def delete_event(event_id):
        db = get_db()
        with db:
            cursor = db.execute("DELETE FROM events WHERE id = ?", (event_id,))
        if not cursor.rowcount:
            return jsonify(error="일정을 찾을 수 없습니다."), 404
        return "", 204

    @app.errorhandler(HTTPException)
    def http_error(exc):
        if request.path.startswith("/api/"):
            return jsonify(error={
                400: "요청 데이터가 올바른 JSON 형식이 아닙니다.",
                413: "입력 데이터가 너무 큽니다.",
                415: "JSON 형식으로 요청해 주세요.",
            }.get(exc.code, exc.description)), exc.code
        return exc

    @app.errorhandler(sqlite3.Error)
    def database_error(exc):
        app.logger.exception("Database operation failed")
        return jsonify(error="데이터 저장소에 접근할 수 없습니다. 잠시 후 다시 시도해 주세요."), 503

    return app


if __name__ == "__main__":
    create_app().run(host="0.0.0.0", port=8000)
