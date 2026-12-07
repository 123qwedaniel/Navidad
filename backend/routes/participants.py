"""Rutas de los participantes.

Principio de seguridad: el participante nunca envía el identificador de a quién
le toca ni de cuyas preferencias quiere leer. Todo se deduce de su sesión en
el servidor (``g.participant``), por lo que no se puede consultar información
de otros manipulando las solicitudes.
"""
import hmac

from flask import Blueprint, g, jsonify

from .. import models
from ..auth import (
    clear_failures,
    clear_session_cookie,
    create_session,
    destroy_current_session,
    destroy_subject_sessions,
    enforce_rate_limit,
    hash_code,
    hash_secret,
    normalize_code,
    participant_required,
    register_failure,
    set_session_cookie,
    validate_pin,
    verify_secret,
)
from ..database import get_db, transaction
from ..utils import ApiError, clean_int, get_json, now_iso

bp = Blueprint("participants", __name__, url_prefix="/api")


def _event_open(status: str):
    """El evento debe tener el sorteo hecho y no estar cerrado."""
    if status == "draft":
        raise ApiError(409, "El sorteo todavía no se ha realizado. Vuelve cuando el organizador te avise.")
    if status == "closed":
        raise ApiError(403, "Este evento está cerrado por el organizador.")


def _me_payload(p) -> dict:
    return {
        "id": p["id"],
        "name": p["name"],
        "revealed": p["revealed_at"] is not None,
        "has_preferences": models.has_meaningful_preferences(models.get_preferences(p["id"])),
    }


def _event_payload(p) -> dict:
    return {
        "name": p["event_name"],
        "description": p["event_description"],
        "budget": p["event_budget"],
        "currency": p["event_currency"],
        "status": p["event_status"],
        "token": p["event_token"],
    }


def _start_session(participant_id: int, extra=None):
    token, csrf, max_age = create_session("participant", participant_id)
    row = get_db().execute(
        """SELECT p.*, e.name AS event_name, e.description AS event_description, e.budget AS event_budget,
                  e.currency AS event_currency, e.status AS event_status, e.share_token AS event_token
           FROM participants p JOIN events e ON e.id = p.event_id WHERE p.id = ?""",
        (participant_id,),
    ).fetchone()
    body = {"ok": True, "csrf": csrf, "participant": _me_payload(row), "event": _event_payload(row)}
    if extra:
        body.update(extra)
    return set_session_cookie(jsonify(body), "participant", token, max_age)


# ------------------------------------------------------ información pública
@bp.get("/e/<token>")
def public_event(token):
    event = models.get_event_by_token(token)
    data = models.event_public(event)
    data["participants"] = []
    if event["status"] != "draft":
        rows = get_db().execute(
            "SELECT id, name, registered_at, pin_hash FROM participants WHERE event_id = ? ORDER BY name",
            (event["id"],),
        ).fetchall()
        data["participants"] = [
            {"id": r["id"], "name": r["name"], "registered": r["registered_at"] is not None} for r in rows
        ]
    return jsonify(data)


def _find_participant(event, data):
    pid = clean_int(data.get("participant_id"), "El participante")
    row = get_db().execute("SELECT * FROM participants WHERE id = ? AND event_id = ?", (pid, event["id"])).fetchone()
    if row is None:
        raise ApiError(404, "Participante no encontrado.")
    return row


def _consume_code(participant, code_value, purpose, rate_key):
    """Valida y consume (un solo uso) el código de invitación."""
    code = normalize_code(code_value)
    db = get_db()
    row = db.execute(
        "SELECT * FROM invite_codes WHERE participant_id = ? AND used_at IS NULL", (participant["id"],)
    ).fetchone()
    valid = (
        row is not None
        and row["purpose"] == purpose
        and len(code) == 8
        and hmac.compare_digest(row["code_hash"], hash_code(code))
    )
    if not valid:
        register_failure(rate_key)  # fuera de transacción: el fallo debe persistir
        raise ApiError(401, "El código no es válido para este nombre o ya fue utilizado.")
    return row


@bp.post("/e/<token>/register")
def register(token):
    """Primera entrada: nombre + código individual + creación del PIN."""
    event = models.get_event_by_token(token)
    data = get_json()
    _event_open(event["status"])
    participant = _find_participant(event, data)
    pin = validate_pin(data.get("pin"))
    rate_key = f"code:{participant['id']}"
    enforce_rate_limit(rate_key)
    if participant["registered_at"]:
        raise ApiError(409, "Este nombre ya está registrado. Inicia sesión con tu PIN o usa «Olvidé mi PIN».")
    _consume_code(participant, data.get("code"), "register", rate_key)
    with transaction() as db:
        lock = " FOR UPDATE" if db.engine == "mysql" else ""
        fresh = db.execute(f"SELECT * FROM participants WHERE id = ?{lock}", (participant["id"],)).fetchone()
        if fresh["registered_at"]:
            raise ApiError(409, "Este nombre ya está registrado.")
        used = db.execute(
            "UPDATE invite_codes SET used_at = ?, code_plain = NULL WHERE participant_id = ? AND used_at IS NULL AND purpose = 'register'",
            (now_iso(), participant["id"]),
        )
        if used.rowcount != 1:
            raise ApiError(401, "El código no es válido para este nombre o ya fue utilizado.")
        db.execute(
            "UPDATE participants SET pin_hash = ?, registered_at = ? WHERE id = ?",
            (hash_secret(pin), now_iso(), participant["id"]),
        )
    clear_failures(rate_key)
    return _start_session(participant["id"]), 201


@bp.post("/e/<token>/recover")
def recover(token):
    """Recuperación: nombre + código de restablecimiento del organizador + PIN nuevo."""
    event = models.get_event_by_token(token)
    data = get_json()
    _event_open(event["status"])
    participant = _find_participant(event, data)
    pin = validate_pin(data.get("pin"))
    rate_key = f"code:{participant['id']}"
    enforce_rate_limit(rate_key)
    if not participant["registered_at"]:
        raise ApiError(409, "Este nombre aún no se ha registrado. Usa la opción «Primera vez».")
    _consume_code(participant, data.get("code"), "reset", rate_key)
    with transaction() as db:
        if db.engine == "mysql":
            db.execute("SELECT id FROM participants WHERE id = ? FOR UPDATE", (participant["id"],)).fetchone()
        used = db.execute(
            "UPDATE invite_codes SET used_at = ?, code_plain = NULL WHERE participant_id = ? AND used_at IS NULL AND purpose = 'reset'",
            (now_iso(), participant["id"]),
        )
        if used.rowcount != 1:
            raise ApiError(401, "El código no es válido para este nombre o ya fue utilizado.")
        db.execute("UPDATE participants SET pin_hash = ? WHERE id = ?", (hash_secret(pin), participant["id"]))
        destroy_subject_sessions("participant", participant["id"])
    clear_failures(rate_key)
    return _start_session(participant["id"])


@bp.post("/e/<token>/login")
def login(token):
    event = models.get_event_by_token(token)
    data = get_json()
    _event_open(event["status"])
    participant = _find_participant(event, data)
    pin = data.get("pin") if isinstance(data.get("pin"), str) else ""
    rate_key = f"pin:{participant['id']}"
    enforce_rate_limit(rate_key)
    if participant["registered_at"] and participant["pin_hash"] is None:
        raise ApiError(403, "Tu acceso fue restablecido. Usa «Olvidé mi PIN» con el código nuevo que te dio el organizador.")
    if not participant["registered_at"]:
        verify_secret(None, pin)
        raise ApiError(409, "Este nombre aún no se ha registrado. Usa la opción «Primera vez».")
    if not verify_secret(participant["pin_hash"], pin):
        register_failure(rate_key)
        raise ApiError(401, "PIN incorrecto.")
    clear_failures(rate_key)
    return _start_session(participant["id"])


# ------------------------------------------------------------- sesión propia
@bp.post("/me/logout")
@participant_required
def logout():
    destroy_current_session("participant")
    return clear_session_cookie(jsonify({"ok": True}), "participant")


@bp.get("/me")
@participant_required
def me():
    p = g.participant
    return jsonify({"participant": _me_payload(p), "event": _event_payload(p), "csrf": g.session["csrf_token"]})


@bp.get("/me/preferences")
@participant_required
def get_my_preferences():
    prefs = models.get_preferences(g.participant["id"])
    return jsonify({"preferences": prefs, "labels": {k: v[0] for k, v in models.PREF_FIELDS.items()}})


@bp.put("/me/preferences")
@participant_required
def put_my_preferences():
    _event_open(g.participant["event_status"])
    prefs = models.clean_preferences(get_json())
    saved = models.save_preferences(g.participant["id"], prefs)
    return jsonify({"ok": True, "preferences": saved, "has_preferences": models.has_meaningful_preferences(saved)})


# ------------------------------------------------- ruleta y resultado
def _recipient_for(participant_id: int):
    return get_db().execute(
        """SELECT r.id, r.name FROM assignments a JOIN participants r ON r.id = a.receiver_id
           WHERE a.giver_id = ?""",
        (participant_id,),
    ).fetchone()


@bp.get("/me/roulette")
@participant_required
def roulette_names():
    """Nombres para dibujar la ruleta. No incluye ninguna asignación."""
    _event_open(g.participant["event_status"])
    rows = get_db().execute(
        "SELECT name FROM participants WHERE event_id = ? AND id <> ? ORDER BY name",
        (g.participant["event_id"], g.participant["id"]),
    ).fetchall()
    return jsonify({"names": [r["name"] for r in rows], "revealed": g.participant["revealed_at"] is not None})


def _recipient_payload(recipient, viewer, mark_seen: bool) -> dict:
    prefs = models.get_preferences(recipient["id"])
    has_prefs = models.has_meaningful_preferences(prefs)
    stamp = prefs["updated_at"] if prefs else None
    seen = viewer["last_seen_prefs_at"]
    updated = bool(stamp) and seen is not None and seen != stamp and has_prefs
    if mark_seen:
        get_db().execute("UPDATE participants SET last_seen_prefs_at = ? WHERE id = ?", (stamp or "", viewer["id"]))
    return {
        "recipient": {"name": recipient["name"]},
        "preferences": {k: prefs[k] for k in models.PREF_FIELDS} if has_prefs else None,
        "preferences_updated_at": stamp if has_prefs else None,
        "preferences_changed_since_last_visit": updated,
        "labels": {k: v[0] for k, v in models.PREF_FIELDS.items()},
    }


@bp.post("/me/reveal")
@participant_required
def reveal():
    """Revela la asignación YA guardada. No realiza ningún sorteo ni modifica asignaciones."""
    _event_open(g.participant["event_status"])
    p = g.participant
    recipient = _recipient_for(p["id"])
    if recipient is None:
        raise ApiError(409, "El sorteo no tiene una asignación para ti. Contacta al organizador.")
    db = get_db()
    first_time = p["revealed_at"] is None
    if first_time:
        db.execute("UPDATE participants SET revealed_at = ? WHERE id = ?", (now_iso(), p["id"]))
    payload = _recipient_payload(recipient, p, mark_seen=first_time)
    return jsonify(payload)


@bp.get("/me/assignment")
@participant_required
def assignment():
    """A quién le regalo y sus preferencias (solo después de haber girado la ruleta)."""
    _event_open(g.participant["event_status"])
    p = g.participant
    if p["revealed_at"] is None:
        raise ApiError(409, "Primero descubre a quién te tocó en la ruleta.", needs_reveal=True)
    recipient = _recipient_for(p["id"])
    if recipient is None:
        raise ApiError(409, "El sorteo no tiene una asignación para ti. Contacta al organizador.")
    return jsonify(_recipient_payload(recipient, p, mark_seen=False))


@bp.post("/me/assignment/seen")
@participant_required
def assignment_seen():
    """Marca como vistas las preferencias actuales del destinatario."""
    p = g.participant
    recipient = _recipient_for(p["id"])
    if recipient is None or p["revealed_at"] is None:
        raise ApiError(409, "No hay nada que marcar.")
    prefs = models.get_preferences(recipient["id"])
    get_db().execute(
        "UPDATE participants SET last_seen_prefs_at = ? WHERE id = ?", (prefs["updated_at"] if prefs else "", p["id"])
    )
    return jsonify({"ok": True})
