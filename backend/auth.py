"""Autenticación: hashes, sesiones en servidor, CSRF y límite de intentos."""
import hashlib
import hmac
import re
import secrets
import time
from functools import wraps

from flask import current_app, g, request
from werkzeug.security import check_password_hash, generate_password_hash

from .database import get_db
from .utils import ApiError

ADMIN_COOKIE = "angelito_admin"
PARTICIPANT_COOKIE = "angelito_part"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Alfabeto sin caracteres confusos (sin 0/O, 1/I/L).
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


# ---------------------------------------------------------------- contraseñas
def hash_secret(secret: str) -> str:
    """Hash con sal (scrypt/pbkdf2 de Werkzeug). Nunca se guarda texto plano."""
    return generate_password_hash(secret)


_DUMMY_HASH = generate_password_hash("angelito-dummy-secret")


def verify_secret(stored_hash, secret: str) -> bool:
    """Compara en tiempo constante; si no hay hash se gasta el mismo tiempo igualmente."""
    if not stored_hash:
        check_password_hash(_DUMMY_HASH, secret or "")
        return False
    try:
        return check_password_hash(stored_hash, secret or "")
    except (ValueError, TypeError):
        return False


def validate_password(password, label: str = "La contraseña", min_len: int = 8) -> str:
    if not isinstance(password, str):
        raise ApiError(400, f"{label} no es válida.")
    if len(password) < min_len:
        raise ApiError(400, f"{label} debe tener al menos {min_len} caracteres.")
    if len(password) > 128:
        raise ApiError(400, f"{label} es demasiado larga.")
    return password


def validate_pin(pin) -> str:
    return validate_password(pin, "El PIN o contraseña", min_len=4)


# ---------------------------------------------------- códigos de invitación
def generate_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def normalize_code(code) -> str:
    if not isinstance(code, str):
        return ""
    return re.sub(r"[^A-Z0-9]", "", code.upper())


def hash_code(code: str) -> str:
    return hashlib.sha256(normalize_code(code).encode()).hexdigest()


def generate_recovery_key() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(16))
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


# -------------------------------------------------------------------- sesiones
def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(kind: str, subject_id: int) -> tuple:
    """Crea una sesión y devuelve (token, csrf, max_age_segundos)."""
    cfg = current_app.config
    max_age = cfg["ADMIN_SESSION_HOURS"] * 3600 if kind == "admin" else cfg["PARTICIPANT_SESSION_DAYS"] * 86400
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    now = int(time.time())
    db = get_db()
    db.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
    db.execute(
        "INSERT INTO sessions (token_hash, kind, subject_id, csrf_token, created_at, expires_at) VALUES (?,?,?,?,?,?)",
        (_token_hash(token), kind, subject_id, csrf, now, now + max_age),
    )
    return token, csrf, max_age


def set_session_cookie(response, kind: str, token: str, max_age: int):
    response.set_cookie(
        ADMIN_COOKIE if kind == "admin" else PARTICIPANT_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        samesite="Lax",
        secure=current_app.config["COOKIE_SECURE"],
        path="/",
    )
    return response


def clear_session_cookie(response, kind: str):
    response.delete_cookie(ADMIN_COOKIE if kind == "admin" else PARTICIPANT_COOKIE, path="/")
    return response


def load_session(kind: str):
    """Devuelve la fila de sesión válida de este tipo o None."""
    token = request.cookies.get(ADMIN_COOKIE if kind == "admin" else PARTICIPANT_COOKIE)
    if not token or len(token) > 200:
        return None
    row = get_db().execute(
        "SELECT * FROM sessions WHERE token_hash = ? AND kind = ?", (_token_hash(token), kind)
    ).fetchone()
    if row is None:
        return None
    if row["expires_at"] < int(time.time()):
        get_db().execute("DELETE FROM sessions WHERE token_hash = ?", (row["token_hash"],))
        return None
    return row


def destroy_current_session(kind: str) -> None:
    token = request.cookies.get(ADMIN_COOKIE if kind == "admin" else PARTICIPANT_COOKIE)
    if token:
        get_db().execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def destroy_subject_sessions(kind: str, subject_id: int) -> None:
    get_db().execute("DELETE FROM sessions WHERE kind = ? AND subject_id = ?", (kind, subject_id))


def _check_csrf(session) -> None:
    if request.method in UNSAFE_METHODS:
        sent = request.headers.get("X-CSRF-Token", "")
        if not hmac.compare_digest(sent, session["csrf_token"]):
            raise ApiError(403, "Token de seguridad inválido. Recarga la página e inténtalo de nuevo.")


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        session = load_session("admin")
        if session is None:
            raise ApiError(401, "Debes iniciar sesión como administrador.")
        admin = get_db().execute("SELECT * FROM admins WHERE id = ?", (session["subject_id"],)).fetchone()
        if admin is None:
            raise ApiError(401, "Debes iniciar sesión como administrador.")
        _check_csrf(session)
        g.admin = admin
        g.session = session
        return view(*args, **kwargs)

    return wrapper


def participant_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        session = load_session("participant")
        if session is None:
            raise ApiError(401, "Debes iniciar sesión para continuar.")
        row = get_db().execute(
            """SELECT p.*, e.name AS event_name, e.description AS event_description, e.budget AS event_budget,
                      e.currency AS event_currency, e.status AS event_status, e.share_token AS event_token
               FROM participants p JOIN events e ON e.id = p.event_id WHERE p.id = ?""",
            (session["subject_id"],),
        ).fetchone()
        if row is None or row["registered_at"] is None or row["pin_hash"] is None:
            raise ApiError(401, "Tu sesión ya no es válida. Inicia sesión de nuevo.")
        _check_csrf(session)
        g.participant = row
        g.session = session
        return view(*args, **kwargs)

    return wrapper


# ------------------------------------------------- límite de intentos fallidos
def client_ip() -> str:
    if current_app.config["TRUST_PROXY"]:
        forwarded = request.headers.get("X-Forwarded-For", "")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return (request.remote_addr or "unknown")[:64]


def _failures(key: str, window: int) -> list:
    since = int(time.time()) - window
    rows = get_db().execute(
        "SELECT created_at FROM login_attempts WHERE attempt_key = ? AND created_at > ? ORDER BY created_at",
        (key, since),
    ).fetchall()
    return [r["created_at"] for r in rows]


def enforce_rate_limit(identity_key: str) -> None:
    """Lanza 429 si la identidad o la IP superaron los intentos fallidos permitidos."""
    cfg = current_app.config
    window = cfg["ATTEMPT_WINDOW_SECONDS"]
    for key, limit in ((identity_key, cfg["MAX_FAILED_ATTEMPTS"]), ("ip:" + client_ip(), cfg["MAX_FAILED_ATTEMPTS_IP"])):
        times = _failures(key, window)
        if len(times) >= limit:
            retry = max(1, times[-limit] + window - int(time.time()))
            minutes = (retry + 59) // 60
            raise ApiError(
                429,
                f"Demasiados intentos fallidos. Inténtalo de nuevo en {minutes} minuto{'s' if minutes != 1 else ''}.",
                retry_after=retry,
            )


def register_failure(identity_key: str) -> None:
    db = get_db()
    now = int(time.time())
    db.execute("INSERT INTO login_attempts (attempt_key, created_at) VALUES (?, ?)", (identity_key, now))
    db.execute("INSERT INTO login_attempts (attempt_key, created_at) VALUES (?, ?)", ("ip:" + client_ip(), now))
    db.execute(
        "DELETE FROM login_attempts WHERE created_at < ?",
        (now - 2 * current_app.config["ATTEMPT_WINDOW_SECONDS"],),
    )


def clear_failures(identity_key: str) -> None:
    get_db().execute("DELETE FROM login_attempts WHERE attempt_key = ?", (identity_key,))
