"""
SQLite persistence layer.

Three normalised tables -- students, subjects, marks -- with marks holding a
composite unique key so re-importing a CSV updates rows instead of duplicating
them. sqlite3 ships with Python, so the project needs no database server.
"""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

DEFAULT_DB = Path("data/marksense.db")

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS students (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    roll_no    TEXT    NOT NULL UNIQUE,
    name       TEXT    NOT NULL,
    branch     TEXT    NOT NULL,
    semester   INTEGER NOT NULL,
    attendance REAL    NOT NULL DEFAULT 100
);

CREATE TABLE IF NOT EXISTS subjects (
    code         TEXT    PRIMARY KEY,
    name         TEXT    NOT NULL,
    credits      INTEGER NOT NULL DEFAULT 4,
    max_internal INTEGER NOT NULL DEFAULT 40,
    max_external INTEGER NOT NULL DEFAULT 60
);

CREATE TABLE IF NOT EXISTS marks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id   INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    subject_code TEXT    NOT NULL REFERENCES subjects(code) ON DELETE CASCADE,
    internal     REAL    NOT NULL,
    external     REAL    NOT NULL,
    UNIQUE (student_id, subject_code)
);

CREATE INDEX IF NOT EXISTS idx_marks_student ON marks(student_id);
CREATE INDEX IF NOT EXISTS idx_marks_subject ON marks(subject_code);
"""


def connect(db_path: str | Path = DEFAULT_DB) -> sqlite3.Connection:
    """Open a connection that returns dict-like rows."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def reset(conn: sqlite3.Connection) -> None:
    """Empty every table but keep the schema."""
    conn.executescript("DELETE FROM marks; DELETE FROM students; DELETE FROM subjects;")
    conn.commit()


# --------------------------------------------------------------------------
# CSV import
# --------------------------------------------------------------------------

def import_subjects(conn: sqlite3.Connection, csv_path: str | Path) -> int:
    """Load subjects.csv -> code, name, credits, max_internal, max_external."""
    rows = _read_csv(csv_path, {"code", "name", "credits"})
    for row in rows:
        conn.execute(
            """INSERT INTO subjects (code, name, credits, max_internal, max_external)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(code) DO UPDATE SET
                   name = excluded.name,
                   credits = excluded.credits,
                   max_internal = excluded.max_internal,
                   max_external = excluded.max_external""",
            (
                row["code"].strip(),
                row["name"].strip(),
                int(row["credits"]),
                int(row.get("max_internal") or 40),
                int(row.get("max_external") or 60),
            ),
        )
    conn.commit()
    return len(rows)


def import_marks(conn: sqlite3.Connection, csv_path: str | Path) -> tuple[int, int]:
    """
    Load marks.csv in long format:
        roll_no, name, branch, semester, attendance, subject_code, internal, external

    Students are created on first sight. Returns (students_touched, marks_rows).
    """
    required = {"roll_no", "name", "branch", "semester", "subject_code", "internal", "external"}
    rows = _read_csv(csv_path, required)

    known_subjects = {r["code"] for r in conn.execute("SELECT code FROM subjects")}
    seen_students: set[str] = set()

    for line_no, row in enumerate(rows, start=2):
        roll = row["roll_no"].strip()
        subject = row["subject_code"].strip()

        if subject not in known_subjects:
            raise ValueError(
                f"{csv_path} line {line_no}: subject '{subject}' is not in the subjects table. "
                "Import subjects.csv first."
            )

        conn.execute(
            """INSERT INTO students (roll_no, name, branch, semester, attendance)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(roll_no) DO UPDATE SET
                   name = excluded.name,
                   branch = excluded.branch,
                   semester = excluded.semester,
                   attendance = excluded.attendance""",
            (
                roll,
                row["name"].strip(),
                row["branch"].strip(),
                int(row["semester"]),
                float(row.get("attendance") or 100),
            ),
        )
        student_id = conn.execute(
            "SELECT id FROM students WHERE roll_no = ?", (roll,)
        ).fetchone()["id"]

        conn.execute(
            """INSERT INTO marks (student_id, subject_code, internal, external)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(student_id, subject_code) DO UPDATE SET
                   internal = excluded.internal,
                   external = excluded.external""",
            (student_id, subject, float(row["internal"]), float(row["external"])),
        )
        seen_students.add(roll)

    conn.commit()
    return len(seen_students), len(rows)


def _read_csv(csv_path: str | Path, required: set[str]) -> list[dict]:
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"No CSV at {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path} is missing column(s): {', '.join(sorted(missing))}")
        return [row for row in reader if any(v.strip() for v in row.values() if v)]


# --------------------------------------------------------------------------
# Queries
# --------------------------------------------------------------------------

def all_students(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM students ORDER BY roll_no").fetchall()


def student_by_roll(conn: sqlite3.Connection, roll_no: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM students WHERE roll_no = ?", (roll_no,)).fetchone()


def all_subjects(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM subjects ORDER BY code").fetchall()


def marks_with_subjects(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Every mark row joined to its subject and student -- the analysis input."""
    return conn.execute(
        """SELECT m.student_id, s.roll_no, s.name AS student_name, s.branch,
                  s.semester, s.attendance, m.subject_code, sub.name AS subject_name,
                  sub.credits, sub.max_internal, sub.max_external,
                  m.internal, m.external
           FROM marks m
           JOIN students s ON s.id = m.student_id
           JOIN subjects sub ON sub.code = m.subject_code
           ORDER BY s.roll_no, m.subject_code"""
    ).fetchall()


def marks_for_student(conn: sqlite3.Connection, student_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        """SELECT m.subject_code, sub.name AS subject_name, sub.credits,
                  sub.max_internal, sub.max_external, m.internal, m.external
           FROM marks m
           JOIN subjects sub ON sub.code = m.subject_code
           WHERE m.student_id = ?
           ORDER BY m.subject_code""",
        (student_id,),
    ).fetchall()


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    def one(sql: str) -> int:
        return conn.execute(sql).fetchone()[0]

    return {
        "students": one("SELECT COUNT(*) FROM students"),
        "subjects": one("SELECT COUNT(*) FROM subjects"),
        "marks": one("SELECT COUNT(*) FROM marks"),
    }
