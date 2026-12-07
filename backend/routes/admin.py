"""Rutas del panel de administración.

IMPORTANTE: ninguna ruta de este módulo devuelve las asignaciones del sorteo.
El administrador solo puede ver el estado de registro/preferencias.
"""
import re

from flask import Blueprint, current_app, g, jsonify

from .. import lottery, models
from ..auth import (
    admin_required,
    clear_failures,
    clear_session_cookie,
    create_session,
    destroy_current_session,
    destroy_subject_sessions,
    enforce_rate_limit,
    generate_recovery_key,
    hash_secret,
    normalize_code,
    register_failure,
    set_session_cookie,
    validate_password,
    verify_secret,
)
from ..database import get_db, transaction
from ..utils import (
    ApiError,
    clean_budget,
    clean_currency,
    clean_int,
    clean_person_name,
    clean_text,
    get_json,
    new_token,
    now_iso,
)

bp = Blueprint("admin", __name__, url_prefix="/api/admin")

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


def _session_response(admin, kind_data=None, status=200):
    token, csrf, max_age = create_session("admin", admin["id"])
    body = {"ok": True, "csrf": csrf, "admin": {"id": admin["id"], "username": admin["username"], "display_name": admin["display_name"]}}
    if kind_data:
        body.update(kind_data)
    resp = jsonify(body)
    resp.status_code = status
    return set_session_cookie(resp, "admin", token, max_age)


def _check_username(value) -> str:
    username = clean_text(value, "El usuario", max_len=32, min_len=1)
    if not USERNAME_RE.match(username):
        raise ApiError(400, "El usuario debe tener entre 3 y 32 caracteres (letras, números, punto, guion o guion bajo).")
    return username


# ------------------------------------------------------------ cuenta
@bp.post("/signup")
def signup():
    if not current_app.config["ALLOW_ADMIN_SIGNUP"]:
        raise ApiError(403, "El registro de nuevos administradores está desactivado.")
    data = get_json()
    username = _check_username(data.get("username"))
    display = clean_text(data.get("display_name") or username, "El nombre", max_len=60, min_len=1)
    password = validate_password(data.get("password"))
    recovery_key = generate_recovery_key()
    with transaction() as db:
        if db.execute("SELECT 1 FROM admins WHERE username = ?", (username,)).fetchone():
            raise ApiError(409, "Ese usuario ya existe. Elige otro.")
        cur = db.execute(
            "INSERT INTO admins (username, display_name, password_hash, recovery_hash, created_at) VALUES (?,?,?,?,?)",
            (username, display, hash_secret(password), hash_secret(normalize_code(recovery_key)), now_iso()),
        )
        admin = db.execute("SELECT * FROM admins WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _session_response(admin, {"recovery_key": recovery_key}, 201)


@bp.post("/login")
def login():
    data = get_json()
    username = clean_text(data.get("username"), "El usuario", max_len=64, min_len=1)
    password = data.get("password") if isinstance(data.get("password"), str) else ""
    key = "admin:" + username.lower()
    enforce_rate_limit(key)
    admin = get_db().execute("SELECT * FROM admins WHERE username = ?", (username,)).fetchone()
    if not verify_secret(admin["password_hash"] if admin else None, password):
        register_failure(key)
        raise ApiError(401, "Usuario o contraseña incorrectos.")
    clear_failures(key)
    return _session_response(admin)


@bp.post("/logout")
@admin_required
def logout():
    destroy_current_session("admin")
    return clear_session_cookie(jsonify({"ok": True}), "admin")


@bp.get("/me")
@admin_required
def me():
    a = g.admin
    return jsonify({"admin": {"id": a["id"], "username": a["username"], "display_name": a["display_name"]}, "csrf": g.session["csrf_token"]})


@bp.post("/recover")
def recover():
    """Restablece la contraseña del administrador con su clave de recuperación."""
    data = get_json()
    username = clean_text(data.get("username"), "El usuario", max_len=64, min_len=1)
    key_value = normalize_code(data.get("recovery_key"))
    new_password = validate_password(data.get("new_password"), "La nueva contraseña")
    key = "adminrec:" + username.lower()
    enforce_rate_limit(key)
    admin = get_db().execute("SELECT * FROM admins WHERE username = ?", (username,)).fetchone()
    if not key_value or not verify_secret(admin["recovery_hash"] if admin else None, key_value):
        register_failure(key)
        raise ApiError(401, "Usuario o clave de recuperación incorrectos.")
    clear_failures(key)
    new_recovery = generate_recovery_key()
    with transaction() as db:
        db.execute(
            "UPDATE admins SET password_hash = ?, recovery_hash = ? WHERE id = ?",
            (hash_secret(new_password), hash_secret(normalize_code(new_recovery)), admin["id"]),
        )
        destroy_subject_sessions("admin", admin["id"])
    return _session_response(admin, {"recovery_key": new_recovery})


@bp.post("/password")
@admin_required
def change_password():
    data = get_json()
    current = data.get("current_password") if isinstance(data.get("current_password"), str) else ""
    new_password = validate_password(data.get("new_password"), "La nueva contraseña")
    key = "admin:" + g.admin["username"].lower()
    enforce_rate_limit(key)
    if not verify_secret(g.admin["password_hash"], current):
        register_failure(key)
        raise ApiError(401, "La contraseña actual no es correcta.")
    with transaction() as db:
        db.execute("UPDATE admins SET password_hash = ? WHERE id = ?", (hash_secret(new_password), g.admin["id"]))
        db.execute(
            "DELETE FROM sessions WHERE kind = 'admin' AND subject_id = ? AND token_hash <> ?",
            (g.admin["id"], g.session["token_hash"]),
        )
    return jsonify({"ok": True})


# ------------------------------------------------------------ eventos
def _event_fields(data: dict) -> dict:
    return {
        "name": clean_text(data.get("name"), "El nombre del evento", max_len=80, min_len=1),
        "description": clean_text(data.get("description"), "La descripción", max_len=1000, multiline=True),
        "budget": clean_budget(data.get("budget")),
        "currency": clean_currency(data.get("currency")),
    }


def _unique_names(names, existing=()) -> list:
    """Limpia una lista de nombres y rechaza duplicados (sin distinguir mayúsculas/acentos de caja)."""
    seen = {n.casefold() for n in existing}
    cleaned = []
    for raw in names:
        name = clean_person_name(raw)
        if name.casefold() in seen:
            raise ApiError(409, f"El nombre «{name}» está repetido. Usa un apellido o inicial para distinguirlos.")
        seen.add(name.casefold())
        cleaned.append(name)
    return cleaned


def _require_draft(event):
    if event["status"] != "draft":
        raise ApiError(409, "El sorteo ya se realizó: esta configuración ya no se puede modificar.")


@bp.get("/events")
@admin_required
def list_events():
    rows = get_db().execute(
        """SELECT e.*, (SELECT COUNT(*) FROM participants p WHERE p.event_id = e.id) AS total,
                  (SELECT COUNT(*) FROM participants p WHERE p.event_id = e.id AND p.registered_at IS NOT NULL) AS registered
           FROM events e WHERE e.admin_id = ? ORDER BY e.created_at DESC""",
        (g.admin["id"],),
    ).fetchall()
    events = []
    for r in rows:
        item = models.event_admin(r)
        item.update(total=r["total"], registered=r["registered"])
        events.append(item)
    return jsonify({"events": events})


@bp.post("/events")
@admin_required
def create_event():
    data = get_json()
    fields = _event_fields(data)
    names = data.get("participants") or []
    if not isinstance(names, list):
        raise ApiError(400, "La lista de participantes no es válida.")
    if len(names) > current_app.config["MAX_PARTICIPANTS"]:
        raise ApiError(400, f"Máximo {current_app.config['MAX_PARTICIPANTS']} participantes.")
    names = _unique_names(names)
    with transaction() as db:
        count = db.execute("SELECT COUNT(*) AS cnt FROM events WHERE admin_id = ?", (g.admin["id"],)).fetchone()["cnt"]
        if count >= current_app.config["MAX_EVENTS_PER_ADMIN"]:
            raise ApiError(409, "Alcanzaste el máximo de eventos permitidos.")
        stamp = now_iso()
        cur = db.execute(
            """INSERT INTO events (admin_id, name, description, budget, currency, share_token, status, created_at, updated_at)
               VALUES (?,?,?,?,?,?, 'draft', ?, ?)""",
            (g.admin["id"], fields["name"], fields["description"], fields["budget"], fields["currency"], new_token(), stamp, stamp),
        )
        event_id = cur.lastrowid
        for name in names:
            db.execute("INSERT INTO participants (event_id, name, created_at) VALUES (?,?,?)", (event_id, name, stamp))
    return jsonify({"ok": True, "id": event_id}), 201


def _event_detail(event) -> dict:
    db = get_db()
    participants = models.participants_admin_view(event["id"])
    groups = [
        {"id": r["id"], "name": r["name"]}
        for r in db.execute("SELECT id, name FROM family_groups WHERE event_id = ? ORDER BY id", (event["id"],))
    ]
    exclusions = [
        {"id": r["id"], "giver_id": r["giver_id"], "receiver_id": r["receiver_id"]}
        for r in db.execute("SELECT id, giver_id, receiver_id FROM exclusions WHERE event_id = ? ORDER BY id", (event["id"],))
    ]
    stats = {
        "total": len(participants),
        "registered": sum(1 for p in participants if p["registered"]),
        "preferences_done": sum(1 for p in participants if p["has_preferences"]),
        "pending_codes": sum(1 for p in participants if p["code"]),
    }
    return {
        "event": models.event_admin(event),
        "participants": participants,
        "groups": groups,
        "exclusions": exclusions,
        "stats": stats,
        "limits": {"min_participants": current_app.config["MIN_PARTICIPANTS"]},
    }


@bp.get("/events/<int:event_id>")
@admin_required
def event_detail(event_id):
    return jsonify(_event_detail(models.get_owned_event(event_id, g.admin["id"])))


@bp.put("/events/<int:event_id>")
@admin_required
def update_event(event_id):
    event = models.get_owned_event(event_id, g.admin["id"])
    fields = _event_fields(get_json())
    get_db().execute(
        "UPDATE events SET name=?, description=?, budget=?, currency=?, updated_at=? WHERE id=?",
        (fields["name"], fields["description"], fields["budget"], fields["currency"], now_iso(), event["id"]),
    )
    return jsonify({"ok": True})


@bp.delete("/events/<int:event_id>")
@admin_required
def delete_event(event_id):
    event = models.get_owned_event(event_id, g.admin["id"])
    if event["status"] == "active":
        raise ApiError(409, "Cierra el evento antes de eliminarlo.")
    with transaction() as db:
        db.execute("DELETE FROM events WHERE id = ?", (event["id"],))
    return jsonify({"ok": True})


@bp.post("/events/<int:event_id>/status")
@admin_required
def set_status(event_id):
    event = models.get_owned_event(event_id, g.admin["id"])
    status = get_json().get("status")
    if status not in ("active", "closed"):
        raise ApiError(400, "Estado no válido.")
    if event["status"] == "draft":
        raise ApiError(409, "Primero debes realizar el sorteo.")
    get_db().execute("UPDATE events SET status = ?, updated_at = ? WHERE id = ?", (status, now_iso(), event["id"]))
    return jsonify({"ok": True, "status": status})


# ------------------------------------------------------- participantes
@bp.post("/events/<int:event_id>/participants")
@admin_required
def add_participants(event_id):
    data = get_json()
    names = data.get("names")
    if names is None:
        names = [data.get("name")]
    if not isinstance(names, list) or not names:
        raise ApiError(400, "Indica al menos un nombre.")
    with transaction() as db:
        event = models.get_owned_event(event_id, g.admin["id"], for_update=True)
        _require_draft(event)
        existing = [r["name"] for r in db.execute("SELECT name FROM participants WHERE event_id = ?", (event_id,))]
        if len(existing) + len(names) > current_app.config["MAX_PARTICIPANTS"]:
            raise ApiError(400, f"Máximo {current_app.config['MAX_PARTICIPANTS']} participantes.")
        cleaned = _unique_names(names, existing)
        stamp = now_iso()
        for name in cleaned:
            db.execute("INSERT INTO participants (event_id, name, created_at) VALUES (?,?,?)", (event_id, name, stamp))
    return jsonify({"ok": True, "added": len(cleaned)}), 201


@bp.put("/events/<int:event_id>/participants/<int:pid>")
@admin_required
def update_participant(event_id, pid):
    data = get_json()
    with transaction() as db:
        event = models.get_owned_event(event_id, g.admin["id"], for_update=True)
        participant = models.get_event_participant(event_id, pid)
        if "name" in data:
            others = [r["name"] for r in db.execute("SELECT name FROM participants WHERE event_id = ? AND id <> ?", (event_id, pid))]
            name = _unique_names([data["name"]], others)[0]
            db.execute("UPDATE participants SET name = ? WHERE id = ?", (name, pid))
        if "group_id" in data:
            _require_draft(event)
            group_id = data["group_id"]
            if group_id is not None:
                group_id = clean_int(group_id, "El grupo")
                if not db.execute("SELECT 1 FROM family_groups WHERE id = ? AND event_id = ?", (group_id, event_id)).fetchone():
                    raise ApiError(404, "Grupo no encontrado.")
            db.execute("UPDATE participants SET group_id = ? WHERE id = ?", (group_id, participant["id"]))
    return jsonify({"ok": True})


@bp.delete("/events/<int:event_id>/participants/<int:pid>")
@admin_required
def delete_participant(event_id, pid):
    with transaction() as db:
        event = models.get_owned_event(event_id, g.admin["id"], for_update=True)
        _require_draft(event)
        models.get_event_participant(event_id, pid)
        db.execute("DELETE FROM participants WHERE id = ?", (pid,))
    return jsonify({"ok": True})


@bp.post("/events/<int:event_id>/participants/<int:pid>/reset-access")
@admin_required
def reset_access(event_id, pid):
    """Genera un código nuevo: para registrarse (si nunca entró) o para elegir un PIN nuevo."""
    with transaction() as db:
        event = models.get_owned_event(event_id, g.admin["id"], for_update=True)
        if event["status"] == "draft":
            raise ApiError(409, "Los códigos se generan al realizar el sorteo.")
        participant = models.get_event_participant(event_id, pid)
        if participant["registered_at"]:
            db.execute("UPDATE participants SET pin_hash = NULL WHERE id = ?", (pid,))
            destroy_subject_sessions("participant", pid)
            code = models.create_invite_code(pid, "reset")
            purpose = "reset"
        else:
            code = models.create_invite_code(pid, "register")
            purpose = "register"
    return jsonify({"ok": True, "code": code, "purpose": purpose})


# ------------------------------------------------- grupos y exclusiones
@bp.post("/events/<int:event_id>/groups")
@admin_required
def create_group(event_id):
    name = clean_text(get_json().get("name"), "El nombre del grupo", max_len=60, min_len=1)
    with transaction() as db:
        _require_draft(models.get_owned_event(event_id, g.admin["id"]))
        names = [r["name"].casefold() for r in db.execute("SELECT name FROM family_groups WHERE event_id = ?", (event_id,))]
        if name.casefold() in names:
            raise ApiError(409, "Ya existe un grupo con ese nombre.")
        cur = db.execute("INSERT INTO family_groups (event_id, name) VALUES (?,?)", (event_id, name))
    return jsonify({"ok": True, "id": cur.lastrowid}), 201


def _get_group(event_id, group_id):
    row = get_db().execute("SELECT * FROM family_groups WHERE id = ? AND event_id = ?", (group_id, event_id)).fetchone()
    if row is None:
        raise ApiError(404, "Grupo no encontrado.")
    return row


@bp.put("/events/<int:event_id>/groups/<int:group_id>")
@admin_required
def rename_group(event_id, group_id):
    name = clean_text(get_json().get("name"), "El nombre del grupo", max_len=60, min_len=1)
    with transaction() as db:
        _require_draft(models.get_owned_event(event_id, g.admin["id"]))
        _get_group(event_id, group_id)
        others = [r["name"].casefold() for r in db.execute("SELECT name FROM family_groups WHERE event_id = ? AND id <> ?", (event_id, group_id))]
        if name.casefold() in others:
            raise ApiError(409, "Ya existe un grupo con ese nombre.")
        db.execute("UPDATE family_groups SET name = ? WHERE id = ?", (name, group_id))
    return jsonify({"ok": True})


@bp.delete("/events/<int:event_id>/groups/<int:group_id>")
@admin_required
def delete_group(event_id, group_id):
    with transaction() as db:
        _require_draft(models.get_owned_event(event_id, g.admin["id"]))
        _get_group(event_id, group_id)
        db.execute("DELETE FROM family_groups WHERE id = ?", (group_id,))
    return jsonify({"ok": True})


@bp.post("/events/<int:event_id>/exclusions")
@admin_required
def add_exclusion(event_id):
    data = get_json()
    giver = clean_int(data.get("giver_id"), "La persona que regala")
    receiver = clean_int(data.get("receiver_id"), "La persona que recibe")
    both = bool(data.get("both"))
    if giver == receiver:
        raise ApiError(400, "Elige dos personas distintas.")
    with transaction() as db:
        _require_draft(models.get_owned_event(event_id, g.admin["id"]))
        models.get_event_participant(event_id, giver)
        models.get_event_participant(event_id, receiver)
        pairs = [(giver, receiver)] + ([(receiver, giver)] if both else [])
        for a, b in pairs:
            db.execute(
                f"{'INSERT IGNORE' if db.engine == 'mysql' else 'INSERT OR IGNORE'} INTO exclusions (event_id, giver_id, receiver_id) VALUES (?,?,?)", (event_id, a, b)
            )
    return jsonify({"ok": True}), 201


@bp.delete("/events/<int:event_id>/exclusions/<int:exclusion_id>")
@admin_required
def delete_exclusion(event_id, exclusion_id):
    with transaction() as db:
        _require_draft(models.get_owned_event(event_id, g.admin["id"]))
        db.execute("DELETE FROM exclusions WHERE id = ? AND event_id = ?", (exclusion_id, event_id))
    return jsonify({"ok": True})


# ------------------------------------------------------------- sorteo
@bp.post("/events/<int:event_id>/draw/check")
@admin_required
def check_draw(event_id):
    """Comprueba si el sorteo es posible SIN guardar nada ni calcular asignaciones."""
    event = models.get_owned_event(event_id, g.admin["id"])
    _require_draft(event)
    report = lottery.analyze(models.participants_for_draw(event_id), models.exclusion_pairs(event_id))
    min_p = current_app.config["MIN_PARTICIPANTS"]
    return jsonify({"feasible": report["feasible"], "issues": report["issues"], "min_participants": min_p})


@bp.post("/events/<int:event_id>/draw")
@admin_required
def run_draw(event_id):
    data = get_json()
    if data.get("confirm") is not True:
        raise ApiError(400, "Debes confirmar el sorteo.")
    with transaction() as db:
        event = models.get_owned_event(event_id, g.admin["id"], for_update=True)
        _require_draft(event)  # dentro de la transacción: evita sorteos dobles
        participants = models.participants_for_draw(event_id)
        if len(participants) < current_app.config["MIN_PARTICIPANTS"]:
            raise ApiError(422, f"Se necesitan al menos {current_app.config['MIN_PARTICIPANTS']} participantes.", issues=[])
        try:
            assignment = lottery.draw(participants, models.exclusion_pairs(event_id))
        except lottery.DrawError as exc:
            raise ApiError(422, exc.message, issues=exc.issues)
        stamp = now_iso()
        for giver_id, receiver_id in assignment.items():
            db.execute(
                "INSERT INTO assignments (event_id, giver_id, receiver_id, created_at) VALUES (?,?,?,?)",
                (event_id, giver_id, receiver_id, stamp),
            )
        for p in participants:
            models.create_invite_code(p["id"], "register")
        db.execute("UPDATE events SET status = 'active', drawn_at = ?, updated_at = ? WHERE id = ?", (stamp, stamp, event_id))
    # Nota: la respuesta NO incluye ninguna asignación.
    return jsonify({"ok": True, "participants": len(participants)})
