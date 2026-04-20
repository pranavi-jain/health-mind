-- HealthMind SQLite Schema
-- Auto-initialized on first run

CREATE TABLE IF NOT EXISTS workouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    exercise_name TEXT NOT NULL,
    set_number INTEGER,
    weight_kg REAL,
    reps INTEGER,
    duration_mins REAL,
    notes TEXT,
    UNIQUE(date, exercise_name, set_number)
);

CREATE TABLE IF NOT EXISTS health_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    metric_type TEXT NOT NULL,
    value REAL,
    unit TEXT,
    UNIQUE(date, source, metric_type)
);

CREATE TABLE IF NOT EXISTS user_profile (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    age INTEGER,
    gender TEXT,
    weight_kg REAL,
    height_cm REAL,
    city TEXT,
    country TEXT,
    goals TEXT,
    preferences TEXT,
    known_allergies TEXT,
    local_market_access TEXT,
    climate_zone TEXT,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS chat_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_date TEXT NOT NULL DEFAULT (date('now')),
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_workouts_date ON workouts(date);
CREATE INDEX IF NOT EXISTS idx_metrics_date ON health_metrics(date);
CREATE INDEX IF NOT EXISTS idx_metrics_type ON health_metrics(metric_type);
CREATE TABLE IF NOT EXISTS biomarkers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    test_date TEXT NOT NULL,
    marker_name TEXT NOT NULL,
    value REAL,
    unit TEXT,
    reference_low REAL,
    reference_high REAL,
    status TEXT,
    source_file TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(test_date, marker_name)
);

CREATE INDEX IF NOT EXISTS idx_biomarkers_date ON biomarkers(test_date);
CREATE INDEX IF NOT EXISTS idx_chat_created ON chat_history(created_at);
