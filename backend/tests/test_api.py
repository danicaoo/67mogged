from pathlib import Path

import pytest

import db
from app import create_app
from parsers.mirea import MireaParser
from parsers.base import ExamRequirement

FIXTURE = Path(__file__).parent / "fixtures" / "mirea_selection_sample.html"


@pytest.fixture()
def client(tmp_path):
    db_path = tmp_path / "test.db"
    app = create_app(str(db_path))
    parser = MireaParser()
    with db.connect(db_path) as conn:
        programs = parser.parse(html=FIXTURE.read_text(encoding="utf-8"))
        # У вымышленных программ из образца нет записей в официальном справочнике.
        for program in programs:
            if program.code in {"09.03.01", "11.03.02", "38.03.05"}:
                program.exams = [
                    ExamRequirement("Русский язык", 40),
                    ExamRequirement("Математика", 40),
                    ExamRequirement("Информатика и ИКТ", 46, 1),
                    ExamRequirement("Физика", 41, 1),
                ]
        db.save_parsed(conn, parser.university_info(), programs)
    return app.test_client()


def test_universities(client):
    data = client.get("/api/universities?city=Москва").get_json()
    assert len(data) == 1
    assert data[0]["short_name"] == "РТУ МИРЭА"
    assert data[0]["programs_count"] == 6
    assert client.get("/api/universities?city=Казань").get_json() == []


def test_university_detail(client):
    data = client.get("/api/universities/mirea").get_json()
    names = [i["name"] for i in data["institutes"]]
    assert "Филиал в г. Ставрополе" in names
    assert client.get("/api/universities/nope").status_code == 404


def test_programs_filters(client):
    assert len(client.get("/api/universities/mirea/programs").get_json()) == 6
    spec = client.get("/api/programs?level=Специалитет").get_json()
    assert [p["code"] for p in spec] == ["10.05.01"]
    found = client.get("/api/programs?q=безопасность").get_json()
    assert found and found[0]["passing_score"] == 285
    pid = found[0]["id"]
    detail = client.get(f"/api/programs/{pid}").get_json()
    assert detail["history"][0]["year"] == 2025


@pytest.mark.parametrize("endpoint,variants,identifier", [
    ("/api/programs", ("безопасность", "Безопасность", "БЕЗОПАСНОСТЬ"), "id"),
    ("/api/universities/mirea/programs", ("безопасность", "Безопасность", "БЕЗОПАСНОСТЬ"), "id"),
    ("/api/universities", ("мирэа", "Мирэа", "МИРЭА"), "slug"),
])
def test_cyrillic_search_ignores_case(client, endpoint, variants, identifier):
    results = []
    for query in variants:
        response = client.get(endpoint, query_string={"q": query})
        assert response.status_code == 200
        results.append([item[identifier] for item in response.get_json()])
    assert results[0]
    assert results[0] == results[1] == results[2]


def test_reparse_is_idempotent(client, tmp_path):
    parser = MireaParser()
    with db.connect(tmp_path / "test.db") as conn:
        db.save_parsed(conn, parser.university_info(), parser.parse(html=FIXTURE.read_text(encoding="utf-8")))
        assert conn.execute("SELECT COUNT(*) FROM programs").fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM admission_stats").fetchone()[0] == 5 + 1  # у одной программы баллов нет, но строка есть


def test_ege_save_and_recommend(client):
    body = {"russian": 80, "math_type": "profile", "math_score": 78, "electives": {"Информатика и ИКТ": 90}}
    resp = client.post("/api/ege-results", json=body)
    assert resp.status_code == 201
    rid = resp.get_json()["id"]
    assert client.get(f"/api/ege-results/{rid}").get_json()["electives"] == {"Информатика и ИКТ": 90}

    rec = client.post("/api/recommendations", json={"id": rid}).get_json()
    assert rec["total"] == 248
    assert rec["counted"]["elective"] == "Информатика и ИКТ"
    # проходит: 210 (Бизнес-информатика) и 190 (Сети связи); почти: 255 (не хватает 7)
    passed = {d["code"]: d for d in rec["directions"]}
    assert set(passed) == {"38.03.05", "11.03.02"}
    assert passed["11.03.02"]["best_margin"] == 58
    assert [d["code"] for d in rec["reach"]] == ["09.03.01"]
    reach = rec["reach"][0]["programs"]
    assert [p["passing_score"] for p in reach] == [255] and reach[0]["margin"] == -7

    scored = client.post("/api/recommendations?city=Москва", json={"id": rid, "achievements": 7}).get_json()
    assert scored["total"] == 255
    assert "09.03.01" in {d["code"] for d in scored["directions"]}
    assert client.post("/api/recommendations", json={"id": rid, "achievements": 11}).status_code == 400


def test_ege_validation(client):
    bad = client.post("/api/ege-results", json={"russian": 120, "math_score": 50})
    assert bad.status_code == 400 and "Русский" in bad.get_json()["error"]
    three = {"russian": 70, "math_score": 70, "electives": {"Физика": 1, "Химия": 2, "История": 3}}
    assert client.post("/api/ege-results", json=three).status_code == 400
    basic = client.post("/api/recommendations", json={"russian": 70, "math_type": "basic", "math_score": 5})
    assert basic.get_json()["programs"] == []


@pytest.mark.parametrize("changes", [
    {"electives": {"История": 100}},
    {"electives": {}},
    {"electives": {"Информатика и ИКТ": 45, "Физика": 40}},
    {"russian": 39},
    {"math_score": 39},
    {"math_type": "basic", "math_score": 5},
])
def test_wrong_or_insufficient_exams_exclude_even_reach(client, changes):
    body = {"russian": 100, "math_score": 100, "electives": {"Физика": 100}, "achievements": 10}
    rec = client.post("/api/recommendations?reach=300", json={**body, **changes}).get_json()
    assert rec["programs"] == rec["directions"] == rec["reach"] == []


def test_only_best_allowed_exam_counts(client):
    body = {"russian": 80, "math_score": 80, "electives": {"История": 100, "Физика": 41}}
    rec = client.post("/api/recommendations", json=body).get_json()
    assert rec["total"] == 201
    assert [p["code"] for p in rec["programs"]] == ["11.03.02"]
    assert rec["reach"][0]["best_margin"] == -9
    body["electives"] = {"Информатика и ИКТ": 65, "Физика": 80}
    rec = client.post("/api/recommendations", json=body).get_json()
    assert rec["total"] == 240
    assert rec["counted"]["elective"] == "Физика"


def test_program_specific_scores_and_unknown_requirements(client):
    with db.connect(client.application.config["DB_PATH"]) as conn:
        conn.execute("DELETE FROM exam_requirements WHERE program_id IN (SELECT id FROM programs WHERE code='11.03.02')")
        conn.execute("""UPDATE exam_requirements SET subject='История'
                        WHERE subject='Физика' AND program_id IN (SELECT id FROM programs WHERE code='38.03.05')""")
    body = {"russian": 100, "math_score": 100, "electives": {"История": 99, "Физика": 70}}
    rec = client.post("/api/recommendations?reach=300", json=body).get_json()
    assert rec["total"] is None
    assert {p["code"]: p["total"] for p in rec["programs"]} == {"09.03.01": 270, "38.03.05": 299}
    assert all(p["code"] != "11.03.02" for d in rec["reach"] for p in d["programs"])


def test_backfill_and_basic_math_without_profile(client):
    with db.connect(client.application.config["DB_PATH"]) as conn:
        conn.execute("""UPDATE programs SET code='03.03.02', name='Медицинская физика'
                        WHERE code='38.03.05'""")
        conn.execute("DELETE FROM exam_requirements")
        db.init_db(conn)
        db.init_db(conn)
        assert conn.execute("SELECT COUNT(*) FROM exam_requirements").fetchone()[0] == 8
    body = {"russian": 80, "math_type": "basic", "math_score": 5,
            "electives": {"Информатика и ИКТ": 80, "Физика": 80}}
    rec = client.post("/api/recommendations", json=body).get_json()
    assert [p["code"] for p in rec["programs"]] == ["03.03.02"]
    assert rec["programs"][0]["total"] == 240
    assert "Математика" not in rec["programs"][0]["counted"]


def test_frontend_served(client):
    assert client.get("/api/health").get_json() == {"status": "ok"}
    assert client.get("/backend/app.py").status_code == 404
