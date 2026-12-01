"""Общие классы для парсеров университетов.

Чтобы добавить новый вуз, создайте модуль в parsers/, унаследуйте BaseParser,
реализуйте university_info() и parse(), и зарегистрируйте класс в parsers/__init__.py.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"


@dataclass
class UniversityInfo:
    slug: str
    name: str
    city: str
    short_name: str | None = None
    type: str = "Государственный"
    website: str | None = None
    admission_site: str | None = None
    description: str | None = None
    has_dormitory: bool | None = None
    has_military: bool | None = None


@dataclass
class ExamRequirement:
    subject: str
    min_score: int | None = None
    choice_group: int | None = None


@dataclass
class ParsedProgram:
    code: str
    direction: str
    name: str
    level: str
    form: str = "Очная"
    institute: str | None = None
    city: str | None = None
    is_branch: bool = False
    year: int | None = None
    budget_places: int | None = None
    competition: float | None = None
    passing_score: int | None = None
    avg_score: float | None = None
    paid_admitted: int | None = None
    paid_places: int | None = None
    duration_years: float | None = None
    price_per_year: int | None = None
    exams: list[ExamRequirement] = field(default_factory=list)
    source_url: str | None = None


class BaseParser:
    slug: str = ""
    user_agent = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/130.0 Safari/537.36 TvoyUniverBot/1.0"
    )
    timeout = 30
    retries = 3
    delay = 1.0  # пауза между запросами, чтобы не нагружать сайт вуза

    def __init__(self, cache: bool = True):
        self.cache = cache
        self._session = None

    # --- что должен реализовать конкретный парсер ---
    def university_info(self) -> UniversityInfo:
        raise NotImplementedError

    def parse(self, **kwargs) -> list[ParsedProgram]:
        raise NotImplementedError

    # --- сеть ---
    @property
    def session(self):
        if self._session is None:
            import requests
            self._session = requests.Session()
            self._session.headers.update({"User-Agent": self.user_agent, "Accept-Language": "ru-RU,ru;q=0.9"})
        return self._session

    def fetch(self, url: str, cache_name: str | None = None) -> str:
        """Скачивает страницу с повторами. Сырой HTML сохраняется в data/raw/ для отладки."""
        last_exc = None
        for attempt in range(1, self.retries + 1):
            try:
                resp = self.session.get(url, timeout=self.timeout)
                resp.raise_for_status()
                resp.encoding = resp.encoding if resp.encoding and resp.encoding.lower() != "iso-8859-1" else "utf-8"
                html = resp.text
                if self.cache and cache_name:
                    RAW_DIR.mkdir(parents=True, exist_ok=True)
                    (RAW_DIR / cache_name).write_text(html, encoding="utf-8")
                time.sleep(self.delay)
                return html
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                log.warning("Не удалось скачать %s (попытка %s/%s): %s", url, attempt, self.retries, exc)
                time.sleep(self.delay * attempt)
        raise RuntimeError(f"Не удалось скачать {url}: {last_exc}")


# ---------- утилиты разбора ----------

CODE_RE = re.compile(r"\b(\d{2})\.(\d{2})\.(\d{2})\b")
LEVELS = {"03": "Бакалавриат", "05": "Специалитет", "04": "Магистратура", "06": "Аспирантура"}
DURATIONS = {"03": 4.0, "05": 5.0, "04": 2.0}


def clean(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def level_by_code(code: str) -> str:
    m = CODE_RE.search(code)
    return LEVELS.get(m.group(2), "Другое") if m else "Другое"


def duration_by_code(code: str) -> float | None:
    m = CODE_RE.search(code)
    return DURATIONS.get(m.group(2)) if m else None


def to_int(text: str | None) -> int | None:
    """'1 234' -> 1234, '—' -> None, '245 (по копиям)' -> 245."""
    t = clean(text).replace(" ", "")
    m = re.search(r"\d+", t)
    return int(m.group()) if m else None


def to_float(text: str | None) -> float | None:
    t = clean(text).replace(" ", "").replace(",", ".")
    m = re.search(r"\d+(?:\.\d+)?", t)
    return float(m.group()) if m else None
