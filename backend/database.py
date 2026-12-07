"""Conexión y esquema de la base de datos (soporta SQLite en local y MySQL en servidor)."""
import logging
import os
import sqlite3
from contextlib import contextmanager

from flask import current_app, g

log = logging.getLogger(__name__)

# ------------------------------------------------------------- Esquema SQLite
SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    recovery_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id    INTEGER NOT NULL REFERENCES admins(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    budget      REAL,
    currency    TEXT NOT NULL DEFAULT 'RD$',
    share_token TEXT NOT NULL UNIQUE,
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
    pin_hash           TEXT,
    registered_at      TEXT,
    revealed_at        TEXT,
    last_seen_prefs_at TEXT,
    created_at         TEXT NOT NULL,
    UNIQUE (event_id, name)
);
CREATE INDEX IF NOT EXISTS idx_participants_event ON participants(event_id);

CREATE TABLE IF NOT EXISTS exclusions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    giver_id    INTEGER NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
    receiver_id INTEGER NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
    CHECK (giver_id <> receiver_id),
    UNIQUE (giver_id, receiver_id)
);

CREATE TABLE IF NOT EXISTS invite_codes (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    participant_id INTEGER NOT NULL REFERENCES participants(id) ON DELETE CASCADE,
    purpose        TEXT NOT NULL CHECK (purpose IN ('register', 'reset')),
    code_hash      TEXT NOT NULL UNIQUE,
    code_plain     TEXT,
    created_at     TEXT NOT NULL,
    used_at        TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_code
    ON invite_codes(participant_id) WHERE used_at IS NULL;

CREATE TABLE IF NOT EXISTS assignments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    giver_id    INTEGER NOT NULL UNIQUE REFERENCES participants(id) ON DELETE CASCADE,
    receiver_id INTEGER NOT NULL UNIQUE REFERENCES participants(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL,
    CHECK (giver_id <> receiver_id)
);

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

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('admin', 'participant')),
    subject_id INTEGER NOT NULL,
    csrf_token TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_subject ON sessions(kind, subject_id);

CREATE TABLE IF NOT EXISTS login_attempts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    attempt_key TEXT NOT NULL,
    created_at  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_key ON login_attempts(attempt_key, created_at);
"""

# -------------------------------------------------------------- Esquema MySQL
MYSQL_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS admins (
        id            INT AUTO_INCREMENT PRIMARY KEY,
        username      VARCHAR(64) NOT NULL UNIQUE,
        display_name  VARCHAR(100) NOT NULL,
        password_hash VARCHAR(255) NOT NULL,
        recovery_hash VARCHAR(255) NOT NULL,
        created_at    VARCHAR(40) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS events (
        id          INT AUTO_INCREMENT PRIMARY KEY,
        admin_id    INT NOT NULL,
        name        VARCHAR(120) NOT NULL,
        description TEXT NOT NULL,
        budget      DOUBLE,
        currency    VARCHAR(16) NOT NULL DEFAULT 'RD$',
        share_token VARCHAR(100) NOT NULL UNIQUE,
        status      VARCHAR(16) NOT NULL DEFAULT 'draft',
        drawn_at    VARCHAR(40),
        created_at  VARCHAR(40) NOT NULL,
        updated_at  VARCHAR(40) NOT NULL,
        INDEX idx_events_admin (admin_id),
        CHECK (status IN ('draft', 'active', 'closed')),
        CONSTRAINT fk_events_admin FOREIGN KEY (admin_id) REFERENCES admins(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS family_groups (
        id       INT AUTO_INCREMENT PRIMARY KEY,
        event_id INT NOT NULL,
        name     VARCHAR(80) NOT NULL,
        UNIQUE KEY uq_group_name (event_id, name),
        CONSTRAINT fk_groups_event FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS participants (
        id                 INT AUTO_INCREMENT PRIMARY KEY,
        event_id           INT NOT NULL,
        name               VARCHAR(80) NOT NULL,
        group_id           INT,
        pin_hash           VARCHAR(255),
        registered_at      VARCHAR(40),
        revealed_at        VARCHAR(40),
        last_seen_prefs_at VARCHAR(40),
        created_at         VARCHAR(40) NOT NULL,
        UNIQUE KEY uq_participant_name (event_id, name),
        INDEX idx_participants_event (event_id),
        CONSTRAINT fk_participants_event FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
        CONSTRAINT fk_participants_group FOREIGN KEY (group_id) REFERENCES family_groups(id) ON DELETE SET NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS exclusions (
        id          INT AUTO_INCREMENT PRIMARY KEY,
        event_id    INT NOT NULL,
        giver_id    INT NOT NULL,
        receiver_id INT NOT NULL,
        UNIQUE KEY uq_exclusion (giver_id, receiver_id),
        INDEX idx_exclusions_event (event_id),
        CONSTRAINT fk_exclusions_event FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
        CONSTRAINT fk_exclusions_giver FOREIGN KEY (giver_id) REFERENCES participants(id) ON DELETE CASCADE,
        CONSTRAINT fk_exclusions_receiver FOREIGN KEY (receiver_id) REFERENCES participants(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS invite_codes (
        id             INT AUTO_INCREMENT PRIMARY KEY,
        participant_id INT NOT NULL,
        purpose        VARCHAR(16) NOT NULL,
        code_hash      VARCHAR(64) NOT NULL UNIQUE,
        code_plain     VARCHAR(16),
        created_at     VARCHAR(40) NOT NULL,
        used_at        VARCHAR(40),
        INDEX idx_codes_participant (participant_id, used_at),
        CHECK (purpose IN ('register', 'reset')),
        CONSTRAINT fk_codes_participant FOREIGN KEY (participant_id) REFERENCES participants(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS assignments (
        id          INT AUTO_INCREMENT PRIMARY KEY,
        event_id    INT NOT NULL,
        giver_id    INT NOT NULL UNIQUE,
        receiver_id INT NOT NULL UNIQUE,
        created_at  VARCHAR(40) NOT NULL,
        INDEX idx_assignments_event (event_id),
        CONSTRAINT fk_assignments_event FOREIGN KEY (event_id) REFERENCES events(id) ON DELETE CASCADE,
        CONSTRAINT fk_assignments_giver FOREIGN KEY (giver_id) REFERENCES participants(id) ON DELETE CASCADE,
        CONSTRAINT fk_assignments_receiver FOREIGN KEY (receiver_id) REFERENCES participants(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS preferences (
        participant_id INT PRIMARY KEY,
        likes          TEXT NOT NULL,
        avoids         TEXT NOT NULL,
        colors         TEXT NOT NULL,
        hobbies        TEXT NOT NULL,
        interests      TEXT NOT NULL,
        foods          TEXT NOT NULL,
        notes          TEXT NOT NULL,
        updated_at     VARCHAR(40) NOT NULL,
        CONSTRAINT fk_prefs_participant FOREIGN KEY (participant_id) REFERENCES participants(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        token_hash VARCHAR(64) PRIMARY KEY,
        kind       VARCHAR(16) NOT NULL,
        subject_id INT NOT NULL,
        csrf_token VARCHAR(64) NOT NULL,
        created_at BIGINT NOT NULL,
        expires_at BIGINT NOT NULL,
        CHECK (kind IN ('admin', 'participant')),
        INDEX idx_sessions_subject (kind, subject_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS login_attempts (
        id          INT AUTO_INCREMENT PRIMARY KEY,
        attempt_key VARCHAR(128) NOT NULL,
        created_at  BIGINT NOT NULL,
        INDEX idx_attempts_key (attempt_key, created_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
]

MYSQL_TRIGGERS = {
    "assignments_no_update": """
        CREATE TRIGGER assignments_no_update
        BEFORE UPDATE ON assignments
        FOR EACH ROW
        BEGIN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Las asignaciones del sorteo son inalterables';
        END
    """,
    "assignments_no_delete": """
        CREATE TRIGGER assignments_no_delete
        BEFORE DELETE ON assignments
        FOR EACH ROW
        BEGIN
            IF EXISTS (SELECT 1 FROM events WHERE id = OLD.event_id AND status = 'active') THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Las asignaciones del sorteo son inalterables';
            END IF;
        END
    """,
}


# ----------------------------------------------------------- Adaptadores DB
class SQLiteDB:
    engine = "sqlite"

    def __init__(self, path: str):
        # isolation_level=None -> autocommit; las transacciones se manejan con transaction().
        self._conn = sqlite3.connect(path, isolation_level=None, timeout=15)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA busy_timeout = 15000")

    def execute(self, sql: str, params=()):
        return self._conn.execute(sql, params)

    def begin(self) -> None:
        self._conn.execute("BEGIN IMMEDIATE")

    def commit(self) -> None:
        self._conn.execute("COMMIT")

    def rollback(self) -> None:
        self._conn.execute("ROLLBACK")

    def close(self) -> None:
        self._conn.close()


class MySQLDB:
    engine = "mysql"

    def __init__(self, cfg: dict):
        import pymysql
        from pymysql.cursors import DictCursor

        self._conn = pymysql.connect(
            host=cfg["MYSQL_HOST"],
            port=int(cfg["MYSQL_PORT"]),
            user=cfg["MYSQL_USER"],
            password=cfg["MYSQL_PASSWORD"],
            database=cfg["MYSQL_DATABASE"],
            charset="utf8mb4",
            cursorclass=DictCursor,
            autocommit=True,
            connect_timeout=10,
        )
        self._cursors = []

    def execute(self, sql: str, params=()):
        cur = self._conn.cursor()
        self._cursors.append(cur)
        if params:
            sql = sql.replace("%", "%%").replace("?", "%s")
            cur.execute(sql, params)
        else:
            cur.execute(sql)
        return cur

    def begin(self) -> None:
        self._conn.begin()

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        for cur in self._cursors:
            try:
                cur.close()
            except Exception:
                pass
        self._cursors.clear()
        self._conn.close()


def _open_connection(cfg):
    if isinstance(cfg, str):
        return SQLiteDB(cfg)
    engine = (cfg.get("DB_ENGINE") or "sqlite").strip().lower()
    if engine == "mysql":
        return MySQLDB(cfg)
    return SQLiteDB(cfg["DATABASE"])


def get_db():
    if "db" not in g:
        g.db = _open_connection(current_app.config)
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def transaction():
    """Transacción atómica (evita sorteos y registros concurrentes)."""
    db = get_db()
    db.begin()
    try:
        yield db
    except BaseException:
        db.rollback()
        raise
    else:
        db.commit()


def _init_mysql(cfg: dict) -> None:
    import pymysql

    db = MySQLDB(cfg)
    try:
        for ddl in MYSQL_TABLES:
            db.execute(ddl)
        for name, ddl in MYSQL_TRIGGERS.items():
            exists = db.execute(
                "SELECT 1 FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE() AND TRIGGER_NAME = ?",
                (name,),
            ).fetchone()
            if exists:
                continue
            try:
                db.execute(ddl)
            except pymysql.err.OperationalError as exc:
                # 1359: trigger ya creado por otro worker en paralelo.
                # 1419/1142: binlog activo sin log_bin_trust_function_creators=1 o sin privilegio TRIGGER.
                if exc.args and exc.args[0] in (1359, 1419, 1142):
                    log.warning("No se pudo crear el trigger MySQL %s (%s); la app continúa operando.", name, exc)
                else:
                    raise
    finally:
        db.close()


def init_db(cfg) -> None:
    """Crea tablas, índices y triggers si no existen (SQLite o MySQL)."""
    if not isinstance(cfg, str) and (cfg.get("DB_ENGINE") or "sqlite").strip().lower() == "mysql":
        _init_mysql(cfg)
        return

    path = cfg if isinstance(cfg, str) else cfg["DATABASE"]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    db = SQLiteDB(path)
    try:
        db._conn.execute("PRAGMA journal_mode = WAL")
        db._conn.executescript(SQLITE_SCHEMA)
    finally:
        db.close()
