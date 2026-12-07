"""Acceso a datos y serialización de las entidades."""
from typing import Dict, List, Optional

from .auth import generate_code, hash_code
from .database import get_db
from .utils import ApiError, clean_text, now_iso

PREF_FIELDS = {
    "likes": ("Regalos que me gustaría recibir", 600),
    "avoids": ("Regalos que prefiero evitar", 600),
    "colors": ("Colores favoritos", 200),
    "hobbies": ("Pasatiempos", 400),
    "interests": ("Intereses personales", 400),
    "foods": ("Comidas y gustos", 400),
    "notes": ("Sugerencias adicionales", 1000),
}


# ----------------------------------------------------------------- eventos
def get_owned_event(event_id: int, admin_id: int, *, for_update: bool = False):
    db = get_db()
    lock = " FOR UPDATE" if for_update and db.engine == "mysql" else ""
    row = db.execute(
        f"SELECT * FROM events WHERE id = ? AND admin_id = ?{lock}", (event_id, admin_id)
    ).fetchone()
    if row is None:
        # Misma respuesta si no existe o es de otro administrador (no revelar existencia).
        raise ApiError(404, "Evento no encontrado.")
    return row


def get_event_by_token(token: str):
    if not token or len(token) > 100:
        raise ApiError(404, "Este enlace no es válido.")
    row = get_db().execute("SELECT * FROM events WHERE share_token = ?", (token,)).fetchone()
    if row is None:
        raise ApiError(404, "Este enlace no es válido.")
    return row


def event_public(event) -> dict:
    return {
        "name": event["name"],
        "description": event["description"],
        "budget": event["budget"],
        "currency": event["currency"],
        "status": event["status"],
    }


def event_admin(event) -> dict:
    data = event_public(event)
    data.update(
        id=event["id"],
        drawn_at=event["drawn_at"],
        created_at=event["created_at"],
        # El enlace solo existe "oficialmente" una vez realizado el sorteo.
        share_token=event["share_token"] if event["status"] != "draft" else None,
    )
    return data


# ------------------------------------------------------------ participantes
def get_event_participant(event_id: int, participant_id: int):
    row = get_db().execute(
        "SELECT * FROM participants WHERE id = ? AND event_id = ?", (participant_id, event_id)
    ).fetchone()
    if row is None:
        raise ApiError(404, "Participante no encontrado.")
    return row


def participants_for_draw(event_id: int) -> List[dict]:
    rows = get_db().execute(
        "SELECT id, name, group_id FROM participants WHERE event_id = ? ORDER BY id", (event_id,)
    ).fetchall()
    return [dict(r) for r in rows]


def exclusion_pairs(event_id: int) -> List[tuple]:
    rows = get_db().execute(
        "SELECT giver_id, receiver_id FROM exclusions WHERE event_id = ?", (event_id,)
    ).fetchall()
    return [(r["giver_id"], r["receiver_id"]) for r in rows]


def has_meaningful_preferences(row) -> bool:
    return row is not None and any((row[f] or "").strip() for f in PREF_FIELDS)


def participants_admin_view(event_id: int) -> List[dict]:
    """Estado de cada participante para el administrador (sin asignaciones)."""
    rows = get_db().execute(
        """SELECT p.id, p.name, p.group_id, p.registered_at, p.pin_hash,
                  c.purpose AS code_purpose, c.code_plain AS code,
                  pr.likes, pr.avoids, pr.colors, pr.hobbies, pr.interests, pr.foods, pr.notes
           FROM participants p
           LEFT JOIN invite_codes c ON c.participant_id = p.id AND c.used_at IS NULL
           LEFT JOIN preferences pr ON pr.participant_id = p.id
           WHERE p.event_id = ? ORDER BY p.name""",
        (event_id,),
    ).fetchall()
    result = []
    for r in rows:
        result.append(
            {
                "id": r["id"],
                "name": r["name"],
                "group_id": r["group_id"],
                "registered": r["registered_at"] is not None,
                "access_reset": r["registered_at"] is not None and r["pin_hash"] is None,
                "has_preferences": has_meaningful_preferences(r),
                "code": r["code"],
                "code_purpose": r["code_purpose"],
            }
        )
    return result


def create_invite_code(participant_id: int, purpose: str) -> str:
    """Genera un código nuevo y descarta el anterior no utilizado. Devuelve el código."""
    db = get_db()
    db.execute("DELETE FROM invite_codes WHERE participant_id = ? AND used_at IS NULL", (participant_id,))
    while True:
        code = generate_code()
        exists = db.execute("SELECT 1 FROM invite_codes WHERE code_hash = ?", (hash_code(code),)).fetchone()
        if not exists:
            break
    db.execute(
        "INSERT INTO invite_codes (participant_id, purpose, code_hash, code_plain, created_at) VALUES (?,?,?,?,?)",
        (participant_id, purpose, hash_code(code), code, now_iso()),
    )
    return code


# ------------------------------------------------------------ preferencias
def clean_preferences(data: dict) -> Dict[str, str]:
    cleaned = {}
    for field, (label, max_len) in PREF_FIELDS.items():
        cleaned[field] = clean_text(data.get(field, ""), label, max_len=max_len, multiline=True)
    return cleaned


def get_preferences(participant_id: int) -> Optional[dict]:
    row = get_db().execute("SELECT * FROM preferences WHERE participant_id = ?", (participant_id,)).fetchone()
    if row is None:
        return None
    data = {f: row[f] for f in PREF_FIELDS}
    data["updated_at"] = row["updated_at"]
    return data


def save_preferences(participant_id: int, prefs: Dict[str, str]) -> dict:
    """Guarda las preferencias; solo cambia `updated_at` si el contenido cambió."""
    db = get_db()
    current = get_preferences(participant_id)
    if current is not None and all(current[f] == prefs[f] for f in PREF_FIELDS):
        return current
    stamp = now_iso()
    columns = list(PREF_FIELDS)
    vals = [prefs[c] for c in columns]
    if db.engine == "mysql":
        db.execute(
            f"""INSERT INTO preferences (participant_id, {', '.join(columns)}, updated_at)
                VALUES (?, {', '.join('?' for _ in columns)}, ?)
                ON DUPLICATE KEY UPDATE
                {', '.join(f'{c}=?' for c in columns)}, updated_at=?""",
            (participant_id, *vals, stamp, *vals, stamp),
        )
    else:
        db.execute(
            f"""INSERT INTO preferences (participant_id, {', '.join(columns)}, updated_at)
                VALUES (?, {', '.join('?' for _ in columns)}, ?)
                ON CONFLICT(participant_id) DO UPDATE SET
                {', '.join(f'{c}=excluded.{c}' for c in columns)}, updated_at=excluded.updated_at""",
            (participant_id, *vals, stamp),
        )
    prefs = dict(prefs)
    prefs["updated_at"] = stamp
    return prefs
