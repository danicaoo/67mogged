from .base import BaseParser, ExamRequirement, ParsedProgram, UniversityInfo
from .mirea import MireaParser

# Реестр парсеров: slug -> класс. Новые вузы добавляются сюда.
PARSERS: dict[str, type[BaseParser]] = {
    MireaParser.slug: MireaParser,
}

__all__ = ["PARSERS", "BaseParser", "ParsedProgram", "UniversityInfo", "ExamRequirement", "MireaParser"]
