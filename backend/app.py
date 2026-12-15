"""REST API ТвойУнивер на Flask.

Запуск:  python app.py            (http://127.0.0.1:5000)
Фронтенд из родительской папки отдаётся с того же адреса, так что
страницы открываются как http://127.0.0.1:5000/universities.html
"""
from __future__ import annotations

import json
import os
import secrets
from collections import defaultdict
from pathlib import Path

from flask import Flask, abort, g, jsonify, request, send_from_directory

import db
import ai_chat

FRONTEND_DIR = Path(__file__).resolve().parent.parent
LEVELS = ("Бакалавриат", "Специалитет", "Магистратура")
FORMS = ("Очная", "Очно-заочная", "Заочная")
ELECTIVES = {
    "Физика", "Химия", "Биология", "География", "История", "Обществознание", "Литература",
    "Информатика и ИКТ", "Английский язык", "Немецкий язык", "Французский язык",
    "Испанский язык", "Китайский язык",
}

# Последние итоги приёма для каждой программы
LATEST_STATS_SQL = """
    LEFT JOIN admission_stats s ON s.program_id = p.id
     AND s.year = (SELECT MAX(year) FROM admission_stats WHERE program_id = p.id)
"""
PROGRAM_COLUMNS = """
    p.id, p.code, p.direction, p.name, p.level, p.form, p.city,
    p.duration_years, p.price_per_year,
    u.slug AS university_slug, u.short_name AS university, i.name AS institute,
    s.year, s.budget_places, s.competition, s.passing_score, s.avg_score, s.paid_admitted
"""


def create_app(db_path: str | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.config["DB_PATH"] = db_path or str(db.get_db_path())
    app.json.ensure_ascii = False  # кириллица без \uXXXX

    with db.connect(app.config["DB_PATH"]) as conn:
        db.init_db(conn)

    def get_conn():
        if "conn" not in g:
            g.conn = db.connect(app.config["DB_PATH"])
        return g.conn

    @app.teardown_appcontext
    def close_conn(_exc):
        conn = g.pop("conn", None)
        if conn is not None:
            conn.close()

    @app.after_request
    def cors(resp):
        # Разрешаем запросы к API со страниц, открытых с другого адреса (например, Live Server)
        if request.path.startswith("/api/"):
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Admin-Token"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, OPTIONS"
        return resp

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def json_error(err):
        if request.path.startswith("/api/"):
            return jsonify(error=err.description), err.code
        return err

    # ---------- служебное ----------
    @app.get("/api/health")
    def health():
        get_conn().execute("SELECT 1")
        return jsonify(status="ok")

    # ---------- университеты ----------
    @app.get("/api/universities")
    def universities():
        q, city, utype = request.args.get("q"), request.args.get("city"), request.args.get("type")
        sql = """SELECT u.id, u.slug, u.name, u.short_name, u.city, u.type, u.website,
                        u.admission_site, u.description, u.has_dormitory, u.has_military,
                        (SELECT COUNT(*) FROM programs WHERE university_id = u.id) AS programs_count,
                        (SELECT MIN(s.passing_score) FROM admission_stats s JOIN programs p ON p.id = s.program_id
                          WHERE p.university_id = u.id AND s.passing_score > 0
                            AND s.year = (SELECT MAX(year) FROM admission_stats)) AS min_passing_score
                 FROM universities u WHERE 1 = 1"""
        params: list = []
        if q:
            sql += " AND (casefold(u.name) LIKE ? OR casefold(u.short_name) LIKE ? OR casefold(u.slug) LIKE ?)"
            params += [f"%{q.casefold()}%"] * 3
        if city and city != "Все города":
            sql += " AND u.city = ?"
            params.append(city)
        if utype and utype != "Все типы":
            sql += " AND u.type = ?"
            params.append(utype)
        rows = get_conn().execute(sql + " ORDER BY u.name", params).fetchall()
        return jsonify([dict(r) for r in rows])

    @app.get("/api/universities/<slug>")
    def university(slug):
        conn = get_conn()
        row = conn.execute("SELECT * FROM universities WHERE slug = ?", (slug,)).fetchone()
        if not row:
            abort(404, description="Университет не найден")
        data = dict(row)
        data["institutes"] = [dict(r) for r in conn.execute(
            """SELECT i.id, i.name, i.city, i.is_branch, COUNT(p.id) AS programs_count
               FROM institutes i LEFT JOIN programs p ON p.institute_id = i.id
               WHERE i.university_id = ? GROUP BY i.id ORDER BY i.is_branch, i.name""", (row["id"],))]
        data["levels"] = [r[0] for r in conn.execute(
            "SELECT DISTINCT level FROM programs WHERE university_id = ?", (row["id"],))]
        return jsonify(data)

    @app.get("/api/universities/<slug>/programs")
    def university_programs(slug):
        if not get_conn().execute("SELECT 1 FROM universities WHERE slug = ?", (slug,)).fetchone():
            abort(404, description="Университет не найден")
        return programs(university_slug=slug)

    # ---------- программы ----------
    @app.get("/api/programs")
    def programs(university_slug: str | None = None):
        a = request.args
        sql = f"""SELECT {PROGRAM_COLUMNS}
                  FROM programs p JOIN universities u ON u.id = p.university_id
                  LEFT JOIN institutes i ON i.id = p.institute_id
                  {LATEST_STATS_SQL} WHERE 1 = 1"""
        params: list = []
        slug = university_slug or a.get("university")
        if slug:
            sql += " AND u.slug = ?"; params.append(slug)
        if a.get("q"):
            sql += " AND (casefold(p.name) LIKE ? OR casefold(p.direction) LIKE ? OR casefold(p.code) LIKE ?)"
            params += [f"%{a['q'].casefold()}%"] * 3
        if a.get("code"):
            sql += " AND p.code = ?"; params.append(a["code"])
        for key, col in (("level", "p.level"), ("form", "p.form"), ("city", "p.city")):
            if a.get(key):
                sql += f" AND {col} = ?"; params.append(a[key])
        if a.get("institute_id"):
            sql += " AND p.institute_id = ?"; params.append(_int_arg("institute_id"))
        if a.get("max_passing"):
            sql += " AND s.passing_score <= ?"; params.append(_int_arg("max_passing"))
        order = {"passing": "s.passing_score DESC", "name": "p.direction, p.name",
                 "code": "p.code, p.name"}.get(a.get("sort", "code"), "p.code, p.name")
        limit = min(_int_arg("limit", 200), 1000)
        offset = _int_arg("offset", 0)
        rows = get_conn().execute(f"{sql} ORDER BY {order} LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
        return jsonify([dict(r) for r in rows])

    @app.get("/api/programs/<int:program_id>")
    def program(program_id):
        conn = get_conn()
        row = conn.execute(
            f"""SELECT {PROGRAM_COLUMNS}, p.description, p.source_url
                FROM programs p JOIN universities u ON u.id = p.university_id
                LEFT JOIN institutes i ON i.id = p.institute_id
                {LATEST_STATS_SQL} WHERE p.id = ?""", (program_id,)).fetchone()
        if not row:
            abort(404, description="Программа не найдена")
        data = dict(row)
        data["history"] = [dict(r) for r in conn.execute(
            """SELECT year, budget_places, competition, passing_score, avg_score, paid_admitted
               FROM admission_stats WHERE program_id = ? ORDER BY year""", (program_id,))]
        data["exams"] = [dict(r) for r in conn.execute(
            "SELECT subject, min_score, choice_group FROM exam_requirements WHERE program_id = ?", (program_id,))]
        return jsonify(data)

    @app.get("/api/directions")
    def directions():
        """Укрупнённый справочник направлений (код + название) — для страницы «Специальности»."""
        rows = get_conn().execute(
            """SELECT p.code, p.direction, p.level, COUNT(*) AS programs_count,
                      COUNT(DISTINCT p.university_id) AS universities_count
               FROM programs p GROUP BY p.code, p.direction, p.level ORDER BY p.code""").fetchall()
        return jsonify([dict(r) for r in rows])

    # ---------- результаты ЕГЭ ----------
    @app.post("/api/ege-results")
    def save_ege():
        data = _validate_ege(request.get_json(silent=True) or {})
        public_id = secrets.token_urlsafe(12)
        conn = get_conn()
        with conn:
            conn.execute(
                "INSERT INTO ege_results (public_id, russian, math_type, math_score, electives) VALUES (?, ?, ?, ?, ?)",
                (public_id, data["russian"], data["math_type"], data["math_score"],
                 json.dumps(data["electives"], ensure_ascii=False)))
        return jsonify(id=public_id, **data), 201

    @app.route("/api/ege-results/<public_id>", methods=["GET", "PUT"])
    def ege_result(public_id):
        conn = get_conn()
        row = conn.execute("SELECT * FROM ege_results WHERE public_id = ?", (public_id,)).fetchone()
        if not row:
            abort(404, description="Результаты не найдены")
        if request.method == "PUT":
            data = _validate_ege(request.get_json(silent=True) or {})
            with conn:
                conn.execute(
                    """UPDATE ege_results SET russian = ?, math_type = ?, math_score = ?, electives = ?,
                           updated_at = datetime('now') WHERE public_id = ?""",
                    (data["russian"], data["math_type"], data["math_score"],
                     json.dumps(data["electives"], ensure_ascii=False), public_id))
            return jsonify(id=public_id, **data)
        return jsonify(id=public_id, russian=row["russian"], math_type=row["math_type"],
                       math_score=row["math_score"], electives=json.loads(row["electives"]),
                       created_at=row["created_at"], updated_at=row["updated_at"])

    @app.post("/api/recommendations")
    def recommendations():
        """Для каждой программы учитываем только допустимый комплект экзаменов."""
        body = request.get_json(silent=True) or {}
        if body.get("id"):
            row = get_conn().execute("SELECT * FROM ege_results WHERE public_id = ?", (body["id"],)).fetchone()
            if not row:
                abort(404, description="Результаты не найдены")
            data = dict(russian=row["russian"], math_type=row["math_type"],
                        math_score=row["math_score"], electives=json.loads(row["electives"]))
        else:
            data = _validate_ege(body)
        scores = {"Русский язык": data["russian"], **data["electives"]}
        if data["math_type"] == "profile":
            scores["Математика"] = data["math_score"]
        achievements = _score(body.get("achievements", 0), 0, 10, "Индивидуальные достижения")
        reach_gap = max(0, _int_arg("reach", 15))
        a = request.args
        sql = f"""SELECT {PROGRAM_COLUMNS}
                  FROM programs p JOIN universities u ON u.id = p.university_id
                  LEFT JOIN institutes i ON i.id = p.institute_id
                  {LATEST_STATS_SQL}
                  WHERE s.passing_score > 0 AND s.budget_places > 0
                    AND p.level IN ('Бакалавриат', 'Специалитет')"""
        params: list = []
        for key, col in (("city", "p.city"), ("form", "p.form"), ("university", "u.slug")):
            if a.get(key):
                sql += f" AND {col} = ?"; params.append(a[key])
        conn = get_conn()
        rows = conn.execute(sql + " ORDER BY s.passing_score DESC", params).fetchall()
        requirements = defaultdict(list)
        for exam in conn.execute("SELECT program_id, subject, min_score, choice_group FROM exam_requirements"):
            requirements[exam["program_id"]].append(exam)

        passing, reach = [], []
        eligible = 0
        for r in rows:
            counted = _match_exams(requirements[r["id"]], scores)
            if not counted:
                continue
            eligible += 1
            total = sum(counted.values()) + achievements
            margin = total - r["passing_score"]
            if margin < -reach_gap:
                continue
            item = dict(r)
            item.update(total=total, margin=margin, counted=counted, achievements=achievements)
            (passing if margin >= 0 else reach).append(item)

        matches = passing + reach
        totals = {p["total"] for p in matches}
        result = dict(
            total=next(iter(totals)) if len(totals) == 1 else None,
            counted=_common_scores(matches),
            directions=_group_by_direction(passing),
            reach=_group_by_direction(reach),
            programs=passing,
            note="Учитываем предметы и минимальные баллы каждой программы. "
                 "Из допустимых экзаменов на выбор берём лучший результат.")
        if not matches:
            if not rows:
                result["message"] = "В базе нет данных о бюджетном приёме по выбранным фильтрам."
            elif eligible:
                result["message"] = f"Предметы подходят, но до проходных баллов не хватает больше {reach_gap} баллов."
            else:
                result["message"] = "Нет программ с подтверждёнными требованиями, которым соответствуют твои предметы и баллы."
                if data["math_type"] == "basic":
                    result["message"] += " Базовая математика не заменяет профильную."
        return jsonify(result)

    # ---------- ИИ-помощник ----------
    @app.post("/api/chat")
    def chat():
        if request.content_length and request.content_length > 65536:
            return jsonify(error="Слишком большой запрос"), 413
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(error="Ожидается JSON-объект"), 400
        question = body.get("message")
        if not isinstance(question, str) or not question.strip() or len(question) > 2000:
            return jsonify(error="Введи вопрос длиной от 1 до 2000 символов"), 400
        try:
            history = ai_chat.clean_history(body.get("history", []))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        data = body.get("ege")
        achievements = 0
        city = ""
        if data is not None:
            if not isinstance(data, dict):
                return jsonify(error="Некорректные данные ЕГЭ"), 400
            achievements = _score(data.get("achievements", 0), 0, 10, "Индивидуальные достижения")
            city = data.get("city", "")
            if not isinstance(city, str) or len(city) > 100:
                return jsonify(error="Некорректный город"), 400
            data = _validate_ege(data)
        try:
            reply, allowed = ai_chat.answer(get_conn(), question.strip(), history,
                data=data, match_exams=_match_exams, achievements=achievements, city=city)
        except ai_chat.ModelError as exc:
            return jsonify(error=str(exc)), 503
        return jsonify(reply=reply, allowed=allowed)

    # ---------- запуск парсера через API ----------
    @app.post("/api/admin/parse/<slug>")
    def admin_parse(slug):
        token = os.environ.get("ADMIN_TOKEN")
        if not token or request.headers.get("X-Admin-Token") != token:
            abort(403, description="Нужен заголовок X-Admin-Token (переменная окружения ADMIN_TOKEN)")
        from manage import run_parser
        years = [int(y) for y in request.args.getlist("year")] or None
        try:
            count = run_parser(slug, years=years, db_path=app.config["DB_PATH"])
        except KeyError:
            abort(404, description=f"Парсер '{slug}' не найден")
        return jsonify(parser=slug, programs=count)

    # ---------- статические файлы фронтенда ----------
    @app.get("/")
    def index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @app.get("/<path:filename>")
    def frontend(filename):
        if filename.startswith(("backend/", "api/", ".")):
            abort(404)
        return send_from_directory(FRONTEND_DIR, filename)

    return app


def _match_exams(requirements, scores: dict) -> dict | None:
    """NULL — обязательный экзамен, номер группы — один из её предметов."""
    if not requirements:
        return None
    counted = {}
    choices = defaultdict(dict)
    for exam in requirements:
        subject = exam["subject"]
        group = exam["choice_group"]
        score = scores.get(subject)
        valid = score is not None and score >= (exam["min_score"] or 0)
        if group is None:
            if not valid:
                return None
            counted[subject] = score
        else:
            options = choices[group]
            if valid:
                options[subject] = score
    for options in choices.values():
        if not options:
            return None
        best = max(options, key=options.get)
        counted[best] = options[best]
    return counted


def _common_scores(matches: list[dict]) -> dict | None:
    """Старый формат общей суммы применим только к единой тройке с математикой."""
    if not matches:
        return None
    scores = matches[0]["counted"]
    if any(p["counted"] != scores for p in matches):
        return None
    if len(scores) != 3 or not {"Русский язык", "Математика"} <= scores.keys():
        return None
    elective, = scores.keys() - {"Русский язык", "Математика"}
    return dict(russian=scores["Русский язык"], math=scores["Математика"],
                elective=elective, elective_score=scores[elective])


def _group_by_direction(programs: list[dict]) -> list[dict]:
    """Группирует программы по направлению (шифр + название); лучшие шансы — первыми."""
    groups: dict[tuple, dict] = {}
    for p in programs:
        key = (p["code"], p["direction"])
        g = groups.setdefault(key, dict(code=p["code"], direction=p["direction"], level=p["level"],
                                        programs=[], budget_places=0))
        g["programs"].append(p)
        g["budget_places"] += p["budget_places"] or 0
    result = []
    for g in groups.values():
        g["programs"].sort(key=lambda p: -p["margin"])
        g["best_margin"] = g["programs"][0]["margin"]
        g["min_passing_score"] = min(p["passing_score"] for p in g["programs"])
        result.append(g)
    result.sort(key=lambda g: (-g["best_margin"] if g["best_margin"] < 0 else 0, -g["min_passing_score"]))
    return result


# ---------- валидация ----------

def _int_arg(name: str, default: int | None = None) -> int:
    value = request.args.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        abort(400, description=f"Параметр {name} должен быть числом")


def _score(value, lo: int, hi: int, label: str) -> int:
    try:
        v = int(value)
    except (TypeError, ValueError):
        abort(400, description=f"{label}: нужно число")
    if not lo <= v <= hi:
        abort(400, description=f"{label}: допустимо от {lo} до {hi}")
    return v


def _validate_ege(body: dict) -> dict:
    math_type = body.get("math_type", "profile")
    if math_type not in ("profile", "basic"):
        abort(400, description="math_type: 'profile' или 'basic'")
    russian = _score(body.get("russian"), 0, 100, "Русский язык")
    math_score = _score(body.get("math_score"), 2, 5, "Базовая математика") if math_type == "basic" \
        else _score(body.get("math_score"), 0, 100, "Профильная математика")
    electives_raw = body.get("electives") or {}
    if not isinstance(electives_raw, dict):
        abort(400, description="electives: объект {предмет: баллы}")
    if len(electives_raw) > 2:
        abort(400, description="Можно указать не больше двух предметов по выбору")
    electives = {}
    for subject, score in electives_raw.items():
        if subject not in ELECTIVES:
            abort(400, description=f"Неизвестный предмет: {subject}")
        electives[subject] = _score(score, 0, 100, subject)
    return dict(russian=russian, math_type=math_type, math_score=math_score, electives=electives)


if __name__ == "__main__":
    create_app().run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)),
                     debug=os.environ.get("FLASK_DEBUG") == "1")
