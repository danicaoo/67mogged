from pathlib import Path

from parsers.mirea import MireaParser, expand_table
from bs4 import BeautifulSoup

FIXTURE = Path(__file__).parent / "fixtures" / "mirea_selection_sample.html"


def parse():
    return MireaParser().parse(html=FIXTURE.read_text(encoding="utf-8"))


def by_name(programs, name):
    return next(p for p in programs if p.name == name)


def test_finds_all_programs():
    programs = parse()
    assert len(programs) == 6
    assert {p.year for p in programs} == {2025}  # год берётся из заголовка страницы


def test_rowspan_is_expanded():
    p = by_name(parse(), "Вычислительные машины и сети")
    assert p.code == "09.03.01"
    assert p.direction == "Информатика и вычислительная техника"
    assert (p.budget_places, p.competition, p.passing_score, p.avg_score, p.paid_admitted) == (80, 9.1, 255, 265.2, 40)


def test_numbers_and_dashes():
    p = by_name(parse(), "Программное обеспечение вычислительной техники")
    assert (p.competition, p.avg_score) == (15.4, 281.5)
    fi = by_name(parse(), "Фундаментальная информатика")
    assert fi.budget_places == 1025
    assert fi.passing_score is None and fi.competition is None and fi.avg_score is None
    assert by_name(parse(), "Анализ безопасности компьютерных систем").passing_score == 285


def test_institute_level_form_city():
    programs = parse()
    iit = by_name(programs, "Программное обеспечение вычислительной техники")
    assert iit.institute == "Институт информационных технологий"
    assert (iit.level, iit.form, iit.city, iit.is_branch) == ("Бакалавриат", "Очная", "Москва", False)

    ikb = by_name(programs, "Анализ безопасности компьютерных систем")
    assert ikb.institute == "Институт кибербезопасности и цифровых технологий"
    assert ikb.level == "Специалитет" and ikb.duration_years == 5.0

    branch = by_name(programs, "Сети связи")
    assert branch.institute == "Филиал в г. Ставрополе"
    assert (branch.city, branch.is_branch, branch.form) == ("Ставрополь", True, "Очная")

    evening = by_name(programs, "Цифровая трансформация бизнеса")
    assert (evening.form, evening.institute) == ("Очно-заочная", "Институт технологий управления")


def test_expand_table_colspan():
    html = "<table><tr><td colspan=2>A</td><td rowspan=2>B</td></tr><tr><td>c</td><td>d</td></tr></table>"
    grid = expand_table(BeautifulSoup(html, "html.parser").table)
    assert grid == [["A", "A", "B"], ["c", "d", "B"]]
