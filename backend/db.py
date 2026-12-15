"""Работа с базой данных SQLite: подключение, создание схемы, сохранение результатов парсинга."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Iterable

from parsers.base import ExamRequirement, ParsedProgram, UniversityInfo
from parsers.mirea import mirea_exams

BASE_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = BASE_DIR / "schema.sql"
DEFAULT_DB_PATH = BASE_DIR / "data" / "univer.db"


def get_db_path() -> Path:
    return Path(os.environ.get("UNIVER_DB", DEFAULT_DB_PATH))


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    # Встроенный LIKE в SQLite не сводит регистр кириллицы.
    conn.create_function("casefold", 1, lambda text: text.casefold() if text is not None else None,
                         deterministic=True)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    # Базы, загруженные старым парсером, содержат программы без вступительных испытаний.
    with conn:
        rows = conn.execute("""
            SELECT p.id, p.code, p.city, p.name
            FROM programs p JOIN universities u ON u.id = p.university_id
            WHERE u.slug = 'mirea' AND NOT EXISTS (
                SELECT 1 FROM exam_requirements e WHERE e.program_id = p.id
            )
        """).fetchall()
        for row in rows:
            exams = mirea_exams(row["code"], row["city"], row["name"])
            if exams:
                _insert_exams(conn, row["id"], exams)


# ---------- сохранение данных парсера ----------

def upsert_university(conn: sqlite3.Connection, info: UniversityInfo) -> int:
    row = conn.execute("SELECT id FROM universities WHERE slug = ?", (info.slug,)).fetchone()
    fields = dict(
        name=info.name, short_name=info.short_name, city=info.city, type=info.type,
        website=info.website, admission_site=info.admission_site, description=info.description,
        has_dormitory=_bool(info.has_dormitory), has_military=_bool(info.has_military),
    )
    if row:
        sets = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(
            f"UPDATE universities SET {sets}, updated_at = datetime('now') WHERE id = ?",
            (*fields.values(), row["id"]),
        )
        return row["id"]
    cols = ", ".join(["slug", *fields])
    marks = ", ".join("?" for _ in range(len(fields) + 1))
    cur = conn.execute(f"INSERT INTO universities ({cols}) VALUES ({marks})", (info.slug, *fields.values()))
    return cur.lastrowid


def upsert_institute(conn, university_id: int, name: str, city: str | None, is_branch: bool) -> int:
    row = conn.execute(
        "SELECT id FROM institutes WHERE university_id = ? AND name = ?", (university_id, name)
    ).fetchone()
    if row:
        conn.execute("UPDATE institutes SET city = ?, is_branch = ? WHERE id = ?", (city, int(is_branch), row["id"]))
        return row["id"]
    cur = conn.execute(
        "INSERT INTO institutes (university_id, name, city, is_branch) VALUES (?, ?, ?, ?)",
        (university_id, name, city, int(is_branch)),
    )
    return cur.lastrowid


def upsert_program(conn, university_id: int, institute_id: int | None, p: ParsedProgram) -> int:
    row = conn.execute(
        """SELECT id FROM programs
           WHERE university_id = ? AND code = ? AND name = ? AND form = ?
             AND institute_id IS ?""",
        (university_id, p.code, p.name, p.form, institute_id),
    ).fetchone()
    values = (p.direction, p.level, p.city, p.duration_years, p.price_per_year, p.source_url)
    if row:
        conn.execute(
            """UPDATE programs SET direction = ?, level = ?, city = ?,
                   duration_years = COALESCE(?, duration_years),
                   price_per_year = COALESCE(?, price_per_year),
                   source_url = ?, updated_at = datetime('now')
               WHERE id = ?""",
            (*values, row["id"]),
        )
        return row["id"]
    cur = conn.execute(
        """INSERT INTO programs (university_id, institute_id, code, name, form,
               direction, level, city, duration_years, price_per_year, source_url)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (university_id, institute_id, p.code, p.name, p.form, *values),
    )
    return cur.lastrowid


def upsert_stats(conn, program_id: int, p: ParsedProgram) -> None:
    if p.year is None:
        return
    conn.execute(
        """INSERT INTO admission_stats (program_id, year, budget_places, competition,
               passing_score, avg_score, paid_admitted, paid_places, source_url)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT (program_id, year) DO UPDATE SET
               budget_places = excluded.budget_places,
               competition   = excluded.competition,
               passing_score = excluded.passing_score,
               avg_score     = excluded.avg_score,
               paid_admitted = excluded.paid_admitted,
               paid_places   = COALESCE(excluded.paid_places, admission_stats.paid_places),
               source_url    = excluded.source_url,
               parsed_at     = datetime('now')""",
        (program_id, p.year, p.budget_places, p.competition, p.passing_score,
         p.avg_score, p.paid_admitted, p.paid_places, p.source_url),
    )


def _insert_exams(conn, program_id: int, exams: list[ExamRequirement]) -> None:
    conn.executemany(
        "INSERT OR IGNORE INTO exam_requirements (program_id, subject, min_score, choice_group) VALUES (?, ?, ?, ?)",
        [(program_id, e.subject, e.min_score, e.choice_group) for e in exams],
    )


def replace_exams(conn, program_id: int, p: ParsedProgram) -> None:
    if p.exams:
        conn.execute("DELETE FROM exam_requirements WHERE program_id = ?", (program_id,))
        _insert_exams(conn, program_id, p.exams)


def save_parsed(conn: sqlite3.Connection, info: UniversityInfo, programs: Iterable[ParsedProgram]) -> int:
    """Сохраняет вуз и все его программы в одной транзакции. Возвращает число программ."""
    count = 0
    with conn:
        uni_id = upsert_university(conn, info)
        institute_cache: dict[str, int] = {}
        for p in programs:
            inst_id = None
            if p.institute:
                if p.institute not in institute_cache:
                    institute_cache[p.institute] = upsert_institute(
                        conn, uni_id, p.institute, p.city, p.is_branch
                    )
                inst_id = institute_cache[p.institute]
            prog_id = upsert_program(conn, uni_id, inst_id, p)
            upsert_stats(conn, prog_id, p)
            replace_exams(conn, prog_id, p)
            count += 1
    return count


def start_run(conn, parser: str, source_url: str | None) -> int:
    cur = conn.execute("INSERT INTO parse_runs (parser, source_url) VALUES (?, ?)", (parser, source_url))
    conn.commit()
    return cur.lastrowid


def finish_run(conn, run_id: int, status: str, count: int = 0, error: str | None = None) -> None:
    conn.execute(
        "UPDATE parse_runs SET finished_at = datetime('now'), status = ?, programs_count = ?, error = ? WHERE id = ?",
        (status, count, error, run_id),
    )
    conn.commit()


def _bool(v):
    return None if v is None else int(bool(v))
