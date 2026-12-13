"""Парсер РТУ МИРЭА.

Источник: официальная страница «Итоги приёма по программам бакалавриата и специалитета»
    https://priem.mirea.ru/first-degree/selection/<год>
На ней по каждому институту/филиалу и форме обучения есть таблица с колонками:
    Шифр | Направление подготовки/специальность | Образовательная программа |
    Места (бюджет) | Конкурс | Проходной балл (без учёта квот) | Средний балл | Принято на платное

Парсер не привязан к CSS-классам: колонки определяются по тексту заголовков,
а объединённые ячейки (rowspan/colspan) разворачиваются в обычную сетку.
Поэтому небольшие изменения вёрстки сайта его не ломают.
"""
from __future__ import annotations

import json
import logging
import re
from functools import cache
from pathlib import Path

from bs4 import BeautifulSoup, Tag

from .base import (
    CODE_RE, BaseParser, ExamRequirement, ParsedProgram, UniversityInfo,
    clean, duration_by_code, level_by_code, to_float, to_int,
)

log = logging.getLogger(__name__)

SELECTION_URL = "https://priem.mirea.ru/first-degree/selection/{year}"
SELECTION_URL_ALT = "https://priem.mirea.ru/index.php/first-degree/selection/{year}"

# ключ поля -> функция-признак по тексту заголовка (в нижнем регистре)
COLUMN_RULES = [
    ("code", lambda h: "шифр" in h or h.startswith("код")),
    ("direction", lambda h: "направлени" in h or "специальност" in h),
    ("name", lambda h: "образовательная программа" in h or "профил" in h),
    ("budget_places", lambda h: "мест" in h and "бюджет" in h),
    ("competition", lambda h: "конкурс" in h),
    ("passing_score", lambda h: "проходн" in h),
    ("avg_score", lambda h: "средн" in h),
    ("paid_admitted", lambda h: "платн" in h),
]

FORMS = [("очно-заочн", "Очно-заочная"), ("заочн", "Заочная"), ("очн", "Очная")]

# «Филиал в г. Ставрополе» -> «Ставрополь»
BRANCH_CITIES = {"ставропол": "Ставрополь", "фрязин": "Фрязино"}


@cache
def _exam_catalog():
    # Приказ РТУ МИРЭА № 72 от 20.01.2026, стр. 8–23, колонка для поступающих по ЕГЭ.
    # https://stavropol.mirea.ru/images/doki/Perechen-VI-_-na-Glavnyi_.pdf
    path = Path(__file__).with_name("mirea_exams_2026.json")
    catalog = {}
    for rule in json.loads(path.read_text(encoding="utf-8")):
        exams = [ExamRequirement(subject, minimum) for subject, minimum in rule["required"].items()]
        exams.extend(ExamRequirement(subject, minimum, 1) for subject, minimum in rule["one_of"].items())
        for code, city, name in rule["programs"]:
            catalog[code, city, name] = exams
    return catalog


def mirea_exams(code, city, name):
    # В итогах приёма к названию программы филиала приписан город.
    name = name.removesuffix(f" ({city})")
    return list(_exam_catalog().get((code, city, name), ()))


class MireaParser(BaseParser):
    slug = "mirea"

    def university_info(self) -> UniversityInfo:
        return UniversityInfo(
            slug=self.slug,
            name="МИРЭА — Российский технологический университет",
            short_name="РТУ МИРЭА",
            city="Москва",
            type="Государственный",
            website="https://www.mirea.ru",
            admission_site="https://priem.mirea.ru",
            description="Технологический университет: IT, кибербезопасность, радиоэлектроника, "
                        "химические технологии, искусственный интеллект, экономика и управление.",
            has_dormitory=True,
            has_military=True,
        )

    # ---------- точка входа ----------
    def parse(self, years: list[int] | None = None, html: str | None = None,
              source_url: str | None = None, year: int | None = None) -> list[ParsedProgram]:
        """Либо скачивает страницы за указанные годы, либо разбирает переданный html."""
        if html is not None:
            return self.parse_selection_html(html, year=year, source_url=source_url)

        result: list[ParsedProgram] = []
        for y in years or [2025]:
            url = SELECTION_URL.format(year=y)
            try:
                page = self.fetch(url, cache_name=f"mirea_selection_{y}.html")
            except RuntimeError:
                url = SELECTION_URL_ALT.format(year=y)
                page = self.fetch(url, cache_name=f"mirea_selection_{y}.html")
            programs = self.parse_selection_html(page, year=y, source_url=url)
            log.info("МИРЭА %s: найдено %s программ", y, len(programs))
            result.extend(programs)
        return result

    # ---------- разбор страницы итогов приёма ----------
    def parse_selection_html(self, html: str, year: int | None = None,
                             source_url: str | None = None) -> list[ParsedProgram]:
        soup = BeautifulSoup(html, "lxml" if _has_lxml() else "html.parser")
        if year is None:
            year = _year_from_title(soup)

        programs: list[ParsedProgram] = []
        seen: set[tuple] = set()
        for table in soup.find_all("table"):
            grid = expand_table(table)
            if not grid:
                continue
            for p in self._parse_grid(grid, table, year, source_url):
                key = (p.code, p.name, p.form, p.institute)
                if key in seen:
                    continue
                seen.add(key)
                programs.append(p)
        return programs

    def _parse_grid(self, grid, table: Tag, year, source_url):
        institute = _context_institute(table)
        form = _context_form(table)
        columns: dict[str, int] | None = None
        width = max(len(r) for r in grid)

        for row in grid:
            texts = [clean(c) for c in row]
            nonempty = {t for t in texts if t}
            lowered = " | ".join(texts).lower()

            # строка заголовков колонок
            if "шифр" in lowered or ("направлени" in lowered and "проходн" in lowered):
                columns = _map_columns(texts)
                # заголовок вида «Шифр / Институт информационных технологий»
                for t in texts:
                    if "/" in t:
                        tail = clean(t.split("/", 1)[1])
                        if _looks_like_section(tail):
                            institute = tail
                continue

            # строка-разделитель: одна объединённая ячейка на всю ширину
            if len(nonempty) == 1 and not CODE_RE.search(lowered):
                text = next(iter(nonempty))
                if _looks_like_form(text):
                    form = _form_name(text)
                elif _looks_like_section(text):
                    institute = text
                continue

            if columns is None:
                continue
            code_cell = texts[columns["code"]] if "code" in columns and columns["code"] < len(texts) else lowered
            m = CODE_RE.search(code_cell) or CODE_RE.search(lowered)
            if not m:
                continue
            code = m.group(0)

            def cell(key):
                i = columns.get(key)
                return texts[i] if i is not None and i < len(texts) else ""

            direction = cell("direction") or CODE_RE.sub("", code_cell).strip(" -–—")
            direction = CODE_RE.sub("", direction).strip(" -–—")
            name = cell("name") or direction
            city, is_branch = _branch_city(institute)

            programs_row = ParsedProgram(
                code=code,
                direction=direction,
                name=name,
                level=level_by_code(code),
                form=form,
                institute=institute,
                city=city,
                is_branch=is_branch,
                year=year,
                budget_places=to_int(cell("budget_places")),
                competition=to_float(cell("competition")),
                passing_score=to_int(cell("passing_score")),
                avg_score=to_float(cell("avg_score")),
                paid_admitted=to_int(cell("paid_admitted")),
                duration_years=duration_by_code(code),
                exams=mirea_exams(code, city, name),
                source_url=source_url,
            )
            if width and programs_row.direction:
                yield programs_row


# ---------- вспомогательные функции ----------

def expand_table(table: Tag) -> list[list[str]]:
    """Превращает HTML-таблицу в сетку строк, повторяя значения объединённых ячеек."""
    grid: list[list[str]] = []
    pending: dict[int, tuple[str, int]] = {}  # колонка -> (текст, сколько строк ещё занимает)
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:
            continue  # вложенные таблицы разбираются отдельно
        row: list[str] = []
        col = 0
        cells = tr.find_all(["td", "th"], recursive=False)

        def flush_pending():
            nonlocal col
            while col in pending:
                text, left = pending[col]
                row.append(text)
                if left <= 1:
                    del pending[col]
                else:
                    pending[col] = (text, left - 1)
                col += 1

        for td in cells:
            flush_pending()
            text = clean(td.get_text(" "))
            colspan = _span(td.get("colspan"))
            rowspan = _span(td.get("rowspan"))
            for _ in range(colspan):
                row.append(text)
                if rowspan > 1:
                    pending[col] = (text, rowspan - 1)
                col += 1
        flush_pending()
        # объединённые ячейки правее последней ячейки строки
        for c in sorted(k for k in pending if k >= col):
            while len(row) < c:
                row.append("")
            text, left = pending[c]
            row.append(text)
            if left <= 1:
                del pending[c]
            else:
                pending[c] = (text, left - 1)
        if row:
            grid.append(row)
    return grid


def _span(v) -> int:
    try:
        return max(1, int(v))
    except (TypeError, ValueError):
        return 1


def _map_columns(headers: list[str]) -> dict[str, int]:
    cols: dict[str, int] = {}
    for i, h in enumerate(headers):
        h = h.lower().split("/")[0].strip()
        for key, rule in COLUMN_RULES:
            if key not in cols and rule(h):
                cols[key] = i
                break
    return cols


def _looks_like_section(text: str) -> bool:
    t = text.lower()
    return any(w in t for w in ("институт", "филиал", "колледж", "факультет", "кафедра"))


def _looks_like_form(text: str) -> bool:
    return "форма обучения" in text.lower() or text.lower() in ("очная", "очно-заочная", "заочная")


def _form_name(text: str) -> str:
    t = text.lower()
    for key, name in FORMS:
        if key in t:
            return name
    return "Очная"


def _context_form(table: Tag) -> str:
    """Ищет ближайший предшествующий текст «… форма обучения» (заголовок или вкладка)."""
    pane = table.find_parent(attrs={"id": True})
    while pane is not None:
        tab = pane.find_previous(attrs={"href": f"#{pane['id']}"}) if pane.get("id") else None
        if tab and _looks_like_form(clean(tab.get_text())):
            return _form_name(tab.get_text())
        pane = pane.find_parent(attrs={"id": True})
    for s in table.find_all_previous(string=re.compile(r"форма\s+обучения", re.I), limit=1):
        return _form_name(s)
    return "Очная"


def _context_institute(table: Tag) -> str | None:
    caption = table.find("caption")
    if caption and _looks_like_section(clean(caption.get_text())):
        return clean(caption.get_text())
    for el in table.find_all_previous(["h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "button", "a"], limit=40):
        if el.name == "a" and not (el.get("href") or "").startswith("#"):
            continue  # пропускаем ссылки меню сайта, берём только вкладки на странице
        if el.find_parent(["nav", "header", "footer"]):
            continue
        text = clean(el.get_text())
        if 3 < len(text) < 150 and _looks_like_section(text):
            return text
    return None


def _branch_city(institute: str | None) -> tuple[str, bool]:
    if institute and "филиал" in institute.lower():
        low = institute.lower()
        for stem, city in BRANCH_CITIES.items():
            if stem in low:
                return city, True
        m = re.search(r"г\.\s*([А-ЯЁ][\w-]+)", institute)
        return (m.group(1) if m else institute), True
    return "Москва", False


def _year_from_title(soup) -> int | None:
    title = clean((soup.find("h1") or soup.find("title") or soup).get_text(" "))[:300]
    m = re.search(r"\b(20\d{2})\b", title)
    return int(m.group(1)) if m else None


def _has_lxml() -> bool:
    try:
        import lxml  # noqa: F401
        return True
    except ImportError:
        return False
