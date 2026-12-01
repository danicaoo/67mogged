"""Командная строка для бэкенда.

    python manage.py init-db                         создать таблицы
    python manage.py parse mirea                     скачать и разобрать итоги приёма МИРЭА за 2025 год
    python manage.py parse mirea --year 2024 --year 2025
    python manage.py parse mirea --file page.html --year 2025   разобрать сохранённую страницу без интернета
    python manage.py parse mirea --dry-run           только показать, что найдено, без записи в БД
    python manage.py stats                           сколько данных в базе
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import db
from parsers import PARSERS

log = logging.getLogger("manage")


def run_parser(slug: str, years: list[int] | None = None, file: str | None = None,
               db_path: str | None = None, dry_run: bool = False) -> int:
    parser_cls = PARSERS[slug]  # KeyError, если такого парсера нет
    parser = parser_cls()
    source = file or f"{slug}:{years or 'default'}"

    if dry_run:
        programs = _collect(parser, years, file)
        for p in programs:
            print(f"{p.code}  {p.level:<12} {p.form:<12} {p.passing_score or '—':>4}  "
                  f"{(p.institute or '')[:35]:<35}  {p.name}")
        print(f"\nВсего программ: {len(programs)}")
        return len(programs)

    conn = db.connect(db_path)
    db.init_db(conn)
    run_id = db.start_run(conn, slug, source)
    try:
        programs = _collect(parser, years, file)
        if not programs:
            raise RuntimeError("Парсер не нашёл ни одной программы — возможно, изменилась вёрстка страницы")
        count = db.save_parsed(conn, parser.university_info(), programs)
        db.finish_run(conn, run_id, "ok", count)
        log.info("Сохранено программ: %s", count)
        return count
    except Exception as exc:
        db.finish_run(conn, run_id, "error", error=str(exc))
        raise
    finally:
        conn.close()


def _collect(parser, years, file):
    if file:
        html = Path(file).read_text(encoding="utf-8")
        year = years[0] if years else None
        return parser.parse(html=html, year=year, source_url=None)
    return parser.parse(years=years)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser(description="ТвойУнивер: управление БД и парсерами")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db", help="создать таблицы")
    p = sub.add_parser("parse", help="запустить парсер вуза")
    p.add_argument("slug", choices=sorted(PARSERS))
    p.add_argument("--year", type=int, action="append", help="год итогов приёма (можно несколько)")
    p.add_argument("--file", help="разобрать сохранённый HTML вместо скачивания")
    p.add_argument("--dry-run", action="store_true", help="не записывать в БД")
    sub.add_parser("stats", help="статистика по базе")
    args = ap.parse_args(argv)

    if args.cmd == "init-db":
        with db.connect() as conn:
            db.init_db(conn)
        print(f"База создана: {db.get_db_path()}")
    elif args.cmd == "parse":
        try:
            n = run_parser(args.slug, years=args.year, file=args.file, dry_run=args.dry_run)
        except Exception as exc:  # noqa: BLE001
            log.error("%s", exc)
            return 1
        if not args.dry_run:
            print(f"Готово: {n} программ в базе {db.get_db_path()}")
    elif args.cmd == "stats":
        with db.connect() as conn:
            db.init_db(conn)
            for table in ("universities", "institutes", "programs", "admission_stats", "ege_results"):
                print(f"{table:<16} {conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]}")
            last = conn.execute("SELECT * FROM parse_runs ORDER BY id DESC LIMIT 1").fetchone()
            if last:
                print(f"\nПоследний запуск: {last['parser']} {last['started_at']} — {last['status']}"
                      f" ({last['programs_count']} программ){' — ' + last['error'] if last['error'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
