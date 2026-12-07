"""Conexión y esquema de la base de datos SQLite."""
import os
import sqlite3
from contextlib import contextmanager

from flask import current_app, g

SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    recovery_hash TEXT NOT NULL,           -- hash de la clave de recuperación del administrador
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id    INTEGER NOT NULL REFERENCES admins(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    budget      REAL,
    currency    TEXT NOT NULL DEFAULT 'RD$',
    share_token TEXT NOT NULL UNIQUE,      -- parte secreta del enlace para compartir
    status      TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'active', 'closed')),
    drawn_at    TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_admin ON events(admin_id);

CREATE TABLE IF NOT EXISTS family_groups (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    name     TEXT NOT NULL COLLATE NOCASE,
    UNIQUE (event_id, name)
);

CREATE TABLE IF NOT EXISTS participants (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id           INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    name               TEXT NOT NULL COLLATE NOCASE,
    group_id           INTEGER REFERENCES family_groups(id) ON DELETE SET NULL,
    pin_hash           TEXT,               -- NULL hasta que se registre (o si se restableció el acceso)
    registered_at      TEXT,
    revealed_at        TEXT,               -- primera vez que giró la ruleta
    last_seen_prefs_at TEXT,               -- última versión de las preferencias del destinatario vista
    created_at         TEXT NOT NULL,
    UNIQUE (event_id, name)
);
CREATE INDEX IF NOT EXISTS idx_participants_event ON participants(event_id);

-- Exclusiones individuales: "giver" NO puede regalarle a "receiver".
CREATE TABLE IF NOT EXISTS exclusions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    giver_id    INTEGER NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
    receiver_id INTEGER NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
    CHECK (giver_id <> receiver_id),
    UNIQUE (giver_id, receiver_id)
);

-- Códigos de invitación individuales (registro) y de restablecimiento de acceso.
CREATE TABLE IF NOT EXISTS invite_codes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    participant_id INTEGER NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
    purpose        TEXT NOT NULL CHECK (purpose IN ('register', 'reset')),
    code_hash      TEXT NOT NULL UNIQUE,
    code_plain     TEXT,                   -- visible para el administrador solo mientras no se use
    created_at     TEXT NOT NULL,
    used_at        TEXT
);
-- Solo un código vigente por participante.
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_code
    ON invite_codes(participant_id) WHERE used_at IS NULL;

-- Resultado del sorteo.
CREATE TABLE IF NOT EXISTS assignments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    giver_id    INTEGER NOT NULL UNIQUE REFERENCES participants(id) ON DELETE CASCADE,
    receiver_id INTEGER NOT NULL UNIQUE REFERENCES participants(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL,
    CHECK (giver_id <> receiver_id)
);

-- Las asignaciones son inalterables mientras el evento esté activo.
CREATE TRIGGER IF NOT EXISTS assignments_no_update
BEFORE UPDATE ON assignments
BEGIN
    SELECT RAISE(ABORT, 'Las asignaciones del sorteo son inalterables');
END;

CREATE TRIGGER IF NOT EXISTS assignments_no_delete
BEFORE DELETE ON assignments
WHEN EXISTS (SELECT 1 FROM events WHERE id = OLD.event_id AND status = 'active')
BEGIN
    SELECT RAISE(ABORT, 'Las asignaciones del sorteo son inalterables');
END;

CREATE TABLE IF NOT EXISTS preferences (
    participant_id INTEGER PRIMARY KEY REFERENCES participants(id) ON DELETE CASCADE,
    likes          TEXT NOT NULL DEFAULT '',
    avoids         TEXT NOT NULL DEFAULT '',
    colors         TEXT NOT NULL DEFAULT '',
    hobbies        TEXT NOT NULL DEFAULT '',
    interests      TEXT NOT NULL DEFAULT '',
    foods          TEXT NOT NULL DEFAULT '',
    notes          TEXT NOT NULL DEFAULT '',
    updated_at     TEXT NOT NULL
);

-- Sesiones en servidor (el navegador solo guarda un identificador aleatorio).
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('admin', 'participant')),
    subject_id INTEGER NOT NULL,
    csrf_token TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_subject ON sessions(kind, subject_id);

-- Intentos fallidos (límite de intentos de inicio de sesión / códigos).
CREATE TABLE IF NOT EXISTS login_attempts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    key        TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_key ON login_attempts(key, created_at);
"""


def _connect(path: str) -> sqlite3.Connection:
    # isolation_level=None -> modo autocommit; las transacciones se manejan con transaction().
    conn = sqlite3.connect(path, isolation_level=None, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = _connect(current_app.config["DATABASE"])
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def transaction():
    """Transacción atómica (BEGIN IMMEDIATE evita sorteos/registros concurrentes)."""
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    else:
        db.execute("COMMIT")


def init_db(path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = _connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
    finally:
        conn.close()
