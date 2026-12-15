"""Проверка NFR-01 на временной базе: python backend/benchmark_api.py."""
from contextlib import closing
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import db
from app import create_app
from parsers.base import ExamRequirement, ParsedProgram, UniversityInfo


PROGRAM_COUNT = 1000
REPEATS = 50
LIMIT_MS = 200
SCORES = {"russian": 90, "math_score": 80, "electives": {"Информатика и ИКТ": 92}}


def sample_programs():
    exams = [
        ExamRequirement("Русский язык", 40),
        ExamRequirement("Математика", 40),
        ExamRequirement("Информатика и ИКТ", 46, 1),
        ExamRequirement("Физика", 41, 1),
    ]
    for index in range(PROGRAM_COUNT):
        group = index % 10
        yield ParsedProgram(
            code=f"09.03.{group + 1:02d}",
            direction=f"Тестовое направление {group + 1}",
            name=f"Тестовая программа {index + 1:04d}",
            level="Бакалавриат", city="Москва", institute=f"Институт {group + 1}",
            year=2025, budget_places=20, passing_score=180 + index % 121, exams=exams,
        )


def measure(client, method, path, expected, **kwargs):
    times = []
    for _ in range(REPEATS):
        start = perf_counter_ns()
        response = client.open(path, method=method, **kwargs)
        response.get_data()
        times.append((perf_counter_ns() - start) / 1_000_000)
        if response.status_code != 200 or not expected(response.get_json()):
            raise RuntimeError(f"Ошибка ответа {method} {path}: HTTP {response.status_code}")
    p95 = sorted(times)[ceil(0.95 * REPEATS) - 1]
    print(f"{method} {path:<42} {median(times):7.2f} {p95:7.2f} {max(times):7.2f}")
    return max(times)


def main():
    with TemporaryDirectory() as folder:
        path = Path(folder) / "benchmark.db"
        university = UniversityInfo("demo", "Тестовый университет", "Москва", "ТУ")
        with closing(db.connect(path)) as conn:
            db.init_db(conn)
            db.save_parsed(conn, university, sample_programs())
            count = conn.execute("SELECT COUNT(*) FROM programs").fetchone()[0]
            if count != PROGRAM_COUNT:
                raise RuntimeError(f"В базе {count} программ вместо {PROGRAM_COUNT}")

        client = create_app(str(path)).test_client()
        passing = sum(p.passing_score <= 262 for p in sample_programs())
        print(f"SQLite: {count} программ. Flask test_client: {REPEATS} запросов на сценарий.")
        print(f"{'Метод и маршрут':<47} p50, мс p95, мс max, мс")
        cases = [
            ("/api/universities", lambda data: data[0]["programs_count"] == count),
            ("/api/universities/demo", lambda data: len(data["institutes"]) == 10),
            ("/api/universities/demo/programs?limit=1000", lambda data: len(data) == count),
            ("/api/directions", lambda data: len(data) == 10),
            ("/api/programs/1", lambda data: len(data["exams"]) == 4),
            ("/api/programs?limit=1000", lambda data: len(data) == count),
            ("/api/programs?q=ПРОГРАММА&limit=1000", lambda data: len(data) == count),
        ]
        maxima = [measure(client, "GET", route, check) for route, check in cases]
        maxima.append(measure(client, "POST", "/api/recommendations",
                              lambda data: data["total"] == 262 and len(data["programs"]) == passing,
                              json=SCORES))
        if max(maxima) > LIMIT_MS:
            raise SystemExit(f"NFR-01: превышен порог {LIMIT_MS} мс")
        print(f"NFR-01: все {REPEATS * len(maxima)} ответов в пределах {LIMIT_MS} мс.")


if __name__ == "__main__":
    main()
