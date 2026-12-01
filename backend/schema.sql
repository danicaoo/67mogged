-- Схема базы данных ТвойУнивер (SQLite)
PRAGMA foreign_keys = ON;

-- Университеты
CREATE TABLE IF NOT EXISTS universities (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    slug         TEXT    NOT NULL UNIQUE,          -- короткий идентификатор: 'mirea'
    name         TEXT    NOT NULL,                 -- полное название
    short_name   TEXT,                             -- 'РТУ МИРЭА'
    city         TEXT    NOT NULL,
    type         TEXT    NOT NULL DEFAULT 'Государственный',
    website      TEXT,
    admission_site TEXT,
    description  TEXT,
    has_dormitory INTEGER,                          -- 1/0/NULL
    has_military  INTEGER,                          -- военный учебный центр
    created_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- Институты / факультеты / филиалы внутри вуза
CREATE TABLE IF NOT EXISTS institutes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    name          TEXT    NOT NULL,
    city          TEXT,                             -- для филиалов отличается от города вуза
    is_branch     INTEGER NOT NULL DEFAULT 0,
    UNIQUE (university_id, name)
);

-- Образовательные программы (направление + профиль + форма обучения)
CREATE TABLE IF NOT EXISTS programs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    university_id INTEGER NOT NULL REFERENCES universities(id) ON DELETE CASCADE,
    institute_id  INTEGER REFERENCES institutes(id) ON DELETE SET NULL,
    code          TEXT    NOT NULL,                 -- шифр: 09.03.01
    direction     TEXT    NOT NULL,                 -- направление подготовки
    name          TEXT    NOT NULL,                 -- образовательная программа (профиль)
    level         TEXT    NOT NULL,                 -- Бакалавриат / Специалитет / Магистратура
    form          TEXT    NOT NULL DEFAULT 'Очная', -- Очная / Очно-заочная / Заочная
    city          TEXT,
    duration_years REAL,
    price_per_year INTEGER,                         -- руб./год, если известно
    description   TEXT,
    source_url    TEXT,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (university_id, code, name, form, institute_id)
);
CREATE INDEX IF NOT EXISTS idx_programs_code ON programs(code);
CREATE INDEX IF NOT EXISTS idx_programs_level ON programs(level);

-- Итоги приёма по годам
CREATE TABLE IF NOT EXISTS admission_stats (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    program_id     INTEGER NOT NULL REFERENCES programs(id) ON DELETE CASCADE,
    year           INTEGER NOT NULL,
    budget_places  INTEGER,
    competition    REAL,                            -- конкурс, человек на место
    passing_score  INTEGER,                         -- проходной балл (без квот)
    avg_score      REAL,                            -- средний балл (без квот)
    paid_admitted  INTEGER,                         -- принято на платное
    paid_places    INTEGER,
    source_url     TEXT,
    parsed_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (program_id, year)
);

-- Вступительные испытания (ЕГЭ) для программы
CREATE TABLE IF NOT EXISTS exam_requirements (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    program_id  INTEGER NOT NULL REFERENCES programs(id) ON DELETE CASCADE,
    subject     TEXT    NOT NULL,                   -- 'Русский язык'
    min_score   INTEGER,
    choice_group INTEGER,                           -- NULL — обязательный; одинаковый номер — «один из»
    UNIQUE (program_id, subject)
);

-- Результаты ЕГЭ, которые пользователь вводит на странице «Мои ЕГЭ»
CREATE TABLE IF NOT EXISTS ege_results (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    public_id   TEXT    NOT NULL UNIQUE,            -- выдаётся клиенту вместо числового id
    russian     INTEGER NOT NULL,
    math_type   TEXT    NOT NULL CHECK (math_type IN ('profile', 'basic')),
    math_score  INTEGER NOT NULL,
    electives   TEXT    NOT NULL DEFAULT '{}',      -- JSON {"Физика": 80}
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- Журнал запусков парсеров
CREATE TABLE IF NOT EXISTS parse_runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    parser       TEXT    NOT NULL,
    source_url   TEXT,
    started_at   TEXT    NOT NULL DEFAULT (datetime('now')),
    finished_at  TEXT,
    status       TEXT    NOT NULL DEFAULT 'running', -- running / ok / error
    programs_count INTEGER DEFAULT 0,
    error        TEXT
);
