"""Pruebas de integración de la API (Flask test client + SQLite temporal)."""
import os
import sqlite3
import tempfile
import unittest

from backend.app import create_app

NAMES = ["María", "Juan", "Pedro", "Carlos", "Ana", "Luisa"]


class Client:
    """Cliente con su propia 'cookie jar' que añade automáticamente el token CSRF."""

    def __init__(self, app):
        self.c = app.test_client()
        self.csrf = None

    def call(self, method, url, body=None, csrf=True, headers=None):
        h = dict(headers or {})
        if csrf and self.csrf:
            h["X-CSRF-Token"] = self.csrf
        kwargs = {"headers": h}
        if body is not None:
            kwargs["json"] = body
        resp = self.c.open(url, method=method, **kwargs)
        data = resp.get_json(silent=True)
        if isinstance(data, dict) and data.get("csrf"):
            self.csrf = data["csrf"]
        return resp.status_code, data

    def get(self, url, **kw):
        return self.call("GET", url, **kw)

    def post(self, url, body=None, **kw):
        return self.call("POST", url, body if body is not None else {}, **kw)

    def put(self, url, body=None, **kw):
        return self.call("PUT", url, body if body is not None else {}, **kw)

    def delete(self, url, **kw):
        return self.call("DELETE", url, **kw)


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.app = create_app({"DATABASE": self.db_path, "TESTING": True})
        self.admin = Client(self.app)

    def tearDown(self):
        for ext in ("", "-wal", "-shm"):
            try:
                os.remove(self.db_path + ext)
            except OSError:
                pass

    # ---------------------------------------------------------- ayudantes
    def signup(self, client=None, username="organizador", password="clave-segura-1"):
        client = client or self.admin
        status, data = client.post("/api/admin/signup", {"username": username, "password": password}, csrf=False)
        self.assertEqual(status, 201, data)
        return data

    def create_event(self, names=NAMES, client=None, **extra):
        client = client or self.admin
        body = {"name": "Angelito Familiar", "budget": 1000, "currency": "RD$", "description": "Regalo útil", "participants": names}
        body.update(extra)
        status, data = client.post("/api/admin/events", body)
        self.assertEqual(status, 201, data)
        return data["id"]

    def detail(self, event_id, client=None):
        status, data = (client or self.admin).get(f"/api/admin/events/{event_id}")
        self.assertEqual(status, 200, data)
        return data

    def draw(self, event_id):
        status, data = self.admin.post(f"/api/admin/events/{event_id}/draw", {"confirm": True})
        self.assertEqual(status, 200, data)
        return data

    def ids(self, event_id):
        return {p["name"]: p["id"] for p in self.detail(event_id)["participants"]}

    def codes(self, event_id):
        return {p["name"]: p["code"] for p in self.detail(event_id)["participants"]}

    def drawn_event(self, names=NAMES):
        self.signup()
        event_id = self.create_event(names)
        self.draw(event_id)
        token = self.detail(event_id)["event"]["share_token"]
        return event_id, token

    def register(self, client, token, pid, code, pin="1234"):
        return client.post(f"/api/e/{token}/register", {"participant_id": pid, "code": code, "pin": pin}, csrf=False)

    def db(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def db_assignments(self):
        conn = self.db()
        try:
            return {r["giver_id"]: r["receiver_id"] for r in conn.execute("SELECT giver_id, receiver_id FROM assignments")}
        finally:
            conn.close()


class AdminFlowTests(ApiTestCase):
    def test_signup_login_logout_and_protection(self):
        status, _ = self.admin.get("/api/admin/events")
        self.assertEqual(status, 401)
        data = self.signup()
        self.assertEqual(len(data["recovery_key"]), 19)
        status, _ = self.admin.get("/api/admin/events")
        self.assertEqual(status, 200)
        status, _ = self.admin.post("/api/admin/logout")
        self.assertEqual(status, 200)
        status, _ = self.admin.get("/api/admin/events")
        self.assertEqual(status, 401)
        # duplicados y contraseña corta
        status, _ = Client(self.app).post("/api/admin/signup", {"username": "ORGANIZADOR", "password": "otra-clave-1"}, csrf=False)
        self.assertEqual(status, 409)
        status, _ = Client(self.app).post("/api/admin/signup", {"username": "otro", "password": "123"}, csrf=False)
        self.assertEqual(status, 400)

    def test_passwords_are_hashed(self):
        self.signup()
        conn = self.db()
        row = conn.execute("SELECT password_hash, recovery_hash FROM admins").fetchone()
        conn.close()
        self.assertNotIn("clave-segura-1", row["password_hash"])
        self.assertTrue(row["password_hash"].startswith(("scrypt:", "pbkdf2:")))

    def test_event_creation_and_validation(self):
        self.signup()
        status, data = self.admin.post("/api/admin/events", {"name": "", "participants": []})
        self.assertEqual(status, 400)
        status, data = self.admin.post("/api/admin/events", {"name": "X", "budget": "abc"})
        self.assertEqual(status, 400)
        status, data = self.admin.post("/api/admin/events", {"name": "X", "participants": ["Ana", "ana"]})
        self.assertEqual(status, 409)
        status, data = self.admin.post("/api/admin/events", {"name": "X", "participants": ["Ángel", "ÁNGEL"]})
        self.assertEqual(status, 409)
        event_id = self.create_event()
        d = self.detail(event_id)
        self.assertEqual(d["event"]["currency"], "RD$")
        self.assertEqual(len(d["participants"]), 6)
        self.assertIsNone(d["event"]["share_token"])  # el enlace aparece tras el sorteo

    def test_default_currency(self):
        self.signup()
        status, data = self.admin.post("/api/admin/events", {"name": "Sin moneda"})
        self.assertEqual(status, 201)
        self.assertEqual(self.detail(data["id"])["event"]["currency"], "RD$")

    def test_edit_participants_groups_exclusions_before_draw(self):
        self.signup()
        event_id = self.create_event()
        ids = self.ids(event_id)
        base = f"/api/admin/events/{event_id}"
        status, _ = self.admin.post(f"{base}/participants", {"name": "Rosa"})
        self.assertEqual(status, 201)
        status, _ = self.admin.post(f"{base}/participants", {"name": "rosa"})
        self.assertEqual(status, 409)
        ids = self.ids(event_id)
        status, _ = self.admin.put(f"{base}/participants/{ids['Rosa']}", {"name": "Rosa Elena"})
        self.assertEqual(status, 200)
        status, _ = self.admin.delete(f"{base}/participants/{ids['Rosa']}")
        self.assertEqual(status, 200)
        status, g1 = self.admin.post(f"{base}/groups", {"name": "Familia 1"})
        self.assertEqual(status, 201)
        for n in ("María", "Juan", "Pedro"):
            status, _ = self.admin.put(f"{base}/participants/{ids[n]}", {"group_id": g1["id"]})
            self.assertEqual(status, 200)
        status, _ = self.admin.post(f"{base}/groups", {"name": "familia 1"})
        self.assertEqual(status, 409)
        status, _ = self.admin.post(f"{base}/exclusions", {"giver_id": ids["Ana"], "receiver_id": ids["Carlos"], "both": True})
        self.assertEqual(status, 201)
        status, _ = self.admin.post(f"{base}/exclusions", {"giver_id": ids["Ana"], "receiver_id": ids["Ana"]})
        self.assertEqual(status, 400)
        d = self.detail(event_id)
        self.assertEqual(len(d["exclusions"]), 2)
        self.assertEqual(len(d["groups"]), 1)

    def test_impossible_draw_is_reported_and_can_be_fixed(self):
        self.signup()
        event_id = self.create_event(["A", "B", "C", "D", "E"])
        ids = self.ids(event_id)
        base = f"/api/admin/events/{event_id}"
        _, group = self.admin.post(f"{base}/groups", {"name": "Grande"})
        for n in ("A", "B", "C"):
            self.admin.put(f"{base}/participants/{ids[n]}", {"group_id": group["id"]})
        status, report = self.admin.post(f"{base}/draw/check")
        self.assertEqual(status, 200)
        self.assertFalse(report["feasible"])
        self.assertTrue(report["issues"])
        status, data = self.admin.post(f"{base}/draw", {"confirm": True})
        self.assertEqual(status, 422)
        self.assertTrue(data["issues"])
        self.assertEqual(self.detail(event_id)["event"]["status"], "draft")
        self.assertEqual(self.db_assignments(), {})
        # El admin corrige: quita a C del grupo.
        self.admin.put(f"{base}/participants/{ids['C']}", {"group_id": None})
        status, report = self.admin.post(f"{base}/draw/check")
        self.assertTrue(report["feasible"])
        self.draw(event_id)

    def test_draw_needs_minimum_participants_and_confirmation(self):
        self.signup()
        event_id = self.create_event(["A", "B"])
        status, _ = self.admin.post(f"/api/admin/events/{event_id}/draw", {"confirm": True})
        self.assertEqual(status, 422)
        status, _ = self.admin.post(f"/api/admin/events/{event_id}/draw", {})
        self.assertEqual(status, 400)

    def test_draw_is_valid_persisted_and_locks_configuration(self):
        event_id, token = self.drawn_event()
        assignments = self.db_assignments()
        ids = set(self.ids(event_id).values())
        self.assertEqual(set(assignments), ids)
        self.assertEqual(set(assignments.values()), ids)
        self.assertTrue(all(g != r for g, r in assignments.items()))
        d = self.detail(event_id)
        self.assertEqual(d["event"]["status"], "active")
        self.assertEqual(d["stats"]["pending_codes"], 6)
        base = f"/api/admin/events/{event_id}"
        # No se puede volver a sortear ni cambiar la configuración.
        self.assertEqual(self.admin.post(f"{base}/draw", {"confirm": True})[0], 409)
        self.assertEqual(self.admin.post(f"{base}/participants", {"name": "Nuevo"})[0], 409)
        pid = next(iter(ids))
        self.assertEqual(self.admin.delete(f"{base}/participants/{pid}")[0], 409)
        self.assertEqual(self.admin.post(f"{base}/groups", {"name": "G"})[0], 409)
        self.assertEqual(self.admin.post(f"{base}/exclusions", {"giver_id": 1, "receiver_id": 2})[0], 409)
        self.assertEqual(self.assignments_unchanged(assignments), True)

    def assignments_unchanged(self, before):
        return self.db_assignments() == before

    def test_admin_cannot_see_assignments(self):
        event_id, token = self.drawn_event()
        assignments = self.db_assignments()
        paths = [f"/api/admin/events/{event_id}", "/api/admin/events", f"/api/admin/events/{event_id}/assignments",
                 f"/api/admin/events/{event_id}/results", "/api/admin/assignments"]
        for path in paths:
            resp = self.admin.c.get(path)
            text = resp.get_data(as_text=True)
            self.assertNotIn("receiver", text.replace("receiver_id", "").replace('"receiver_id"', ""), path)
        d = self.detail(event_id)
        self.assertNotIn("assignment", str(d).lower())
        self.assertTrue(assignments)

    def test_database_blocks_assignment_changes_when_active(self):
        event_id, _ = self.drawn_event()
        conn = self.db()
        with self.assertRaises(sqlite3.DatabaseError):
            conn.execute("UPDATE assignments SET receiver_id = giver_id + 0 WHERE id = 1")
        with self.assertRaises(sqlite3.DatabaseError):
            conn.execute("DELETE FROM assignments WHERE id = 1")
        conn.close()

    def test_other_admin_cannot_touch_event(self):
        self.signup()
        event_id = self.create_event()
        other = Client(self.app)
        self.signup(other, username="intruso", password="otra-clave-9")
        base = f"/api/admin/events/{event_id}"
        for method, url, body in [
            ("GET", base, None), ("PUT", base, {"name": "x"}), ("DELETE", base, None),
            ("POST", f"{base}/participants", {"name": "Hack"}), ("POST", f"{base}/draw", {"confirm": True}),
            ("POST", f"{base}/draw/check", {}), ("POST", f"{base}/status", {"status": "closed"}),
        ]:
            status, _ = other.call(method, url, body)
            self.assertEqual(status, 404, (method, url))
        self.assertEqual(len(other.get("/api/admin/events")[1]["events"]), 0)

    def test_status_management_and_delete_rules(self):
        event_id, token = self.drawn_event()
        base = f"/api/admin/events/{event_id}"
        self.assertEqual(self.admin.delete(base)[0], 409)  # activo: primero cerrar
        self.assertEqual(self.admin.post(f"{base}/status", {"status": "closed"})[0], 200)
        status, data = Client(self.app).get(f"/api/e/{token}")
        self.assertEqual(data["status"], "closed")
        self.assertEqual(self.admin.post(f"{base}/status", {"status": "active"})[0], 200)
        self.assertEqual(self.admin.post(f"{base}/status", {"status": "bogus"})[0], 400)
        self.admin.post(f"{base}/status", {"status": "closed"})
        self.assertEqual(self.admin.delete(base)[0], 200)  # cierra y borra en cascada
        self.assertEqual(self.db_assignments(), {})

    def test_status_requires_draw(self):
        self.signup()
        event_id = self.create_event()
        self.assertEqual(self.admin.post(f"/api/admin/events/{event_id}/status", {"status": "active"})[0], 409)

    def test_admin_recovery_and_password_change(self):
        data = self.signup()
        key = data["recovery_key"]
        anon = Client(self.app)
        status, _ = anon.post("/api/admin/recover", {"username": "organizador", "recovery_key": "AAAA-AAAA-AAAA-AAAA", "new_password": "nueva-clave-1"}, csrf=False)
        self.assertEqual(status, 401)
        status, res = anon.post("/api/admin/recover", {"username": "organizador", "recovery_key": key.lower(), "new_password": "nueva-clave-1"}, csrf=False)
        self.assertEqual(status, 200, res)
        self.assertNotEqual(res["recovery_key"], key)
        # sesión antigua invalidada, clave vieja no sirve
        self.assertEqual(self.admin.get("/api/admin/events")[0], 401)
        self.assertEqual(Client(self.app).post("/api/admin/login", {"username": "organizador", "password": "clave-segura-1"}, csrf=False)[0], 401)
        self.assertEqual(Client(self.app).post("/api/admin/login", {"username": "organizador", "password": "nueva-clave-1"}, csrf=False)[0], 200)
        # la clave de recuperación es de un solo uso
        self.assertEqual(Client(self.app).post("/api/admin/recover", {"username": "organizador", "recovery_key": key, "new_password": "otra-clave-22"}, csrf=False)[0], 401)
        status, _ = anon.post("/api/admin/password", {"current_password": "nueva-clave-1", "new_password": "tercera-clave-3"})
        self.assertEqual(status, 200)

    def test_admin_login_rate_limit(self):
        self.signup()
        anon = Client(self.app)
        for _ in range(5):
            status, _ = anon.post("/api/admin/login", {"username": "organizador", "password": "mala"}, csrf=False)
            self.assertEqual(status, 401)
        status, data = anon.post("/api/admin/login", {"username": "organizador", "password": "clave-segura-1"}, csrf=False)
        self.assertEqual(status, 429)
        self.assertIn("retry_after", data)

    def test_csrf_and_origin_protection(self):
        self.signup()
        status, data = self.admin.post("/api/admin/events", {"name": "X"}, csrf=False)
        self.assertEqual(status, 403)
        status, data = self.admin.post("/api/admin/events", {"name": "X"}, headers={"Origin": "http://evil.example"})
        self.assertEqual(status, 403)
        resp = self.admin.c.post("/api/admin/login", data="username=a&password=b", content_type="application/x-www-form-urlencoded")
        self.assertEqual(resp.status_code, 400)

    def test_signup_can_be_disabled(self):
        app = create_app({"DATABASE": self.db_path, "ALLOW_ADMIN_SIGNUP": False})
        status, _ = Client(app).post("/api/admin/signup", {"username": "alguien", "password": "clave-segura-1"}, csrf=False)
        self.assertEqual(status, 403)


class ParticipantFlowTests(ApiTestCase):
    def test_public_event_info_hides_names_before_draw(self):
        self.signup()
        event_id = self.create_event()
        token = None
        conn = self.db()
        token = conn.execute("SELECT share_token FROM events").fetchone()[0]
        conn.close()
        status, data = Client(self.app).get(f"/api/e/{token}")
        self.assertEqual(status, 200)
        self.assertEqual(data["participants"], [])
        self.assertEqual(data["status"], "draft")
        self.assertEqual(Client(self.app).get("/api/e/token-inventado")[0], 404)
        # no se puede registrar antes del sorteo
        status, _ = Client(self.app).post(f"/api/e/{token}/register", {"participant_id": 1, "code": "AAAA-AAAA", "pin": "1234"}, csrf=False)
        self.assertEqual(status, 409)

    def test_share_token_is_hard_to_guess(self):
        event_id, token = self.drawn_event()
        self.assertGreaterEqual(len(token), 20)

    def test_full_participant_journey(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        assignments = self.db_assignments()
        inv = {v: k for k, v in ids.items()}

        status, info = Client(self.app).get(f"/api/e/{token}")
        self.assertEqual(status, 200)
        self.assertEqual(info["name"], "Angelito Familiar")
        self.assertEqual(len(info["participants"]), 6)
        self.assertFalse(any(p["registered"] for p in info["participants"]))

        maria = Client(self.app)
        # código incorrecto / de otra persona
        status, _ = self.register(maria, token, ids["María"], "ZZZZ-ZZZZ")
        self.assertEqual(status, 401)
        status, _ = self.register(maria, token, ids["María"], codes["Juan"])
        self.assertEqual(status, 401)
        # PIN corto
        status, _ = self.register(maria, token, ids["María"], codes["María"], pin="12")
        self.assertEqual(status, 400)
        # registro correcto (acepta minúsculas y sin guion)
        status, data = self.register(maria, token, ids["María"], codes["María"].lower().replace("-", ""), pin="4321")
        self.assertEqual(status, 201, data)
        self.assertFalse(data["participant"]["revealed"])
        self.assertFalse(data["participant"]["has_preferences"])
        # no puede ver la asignación sin pasar por la ruleta
        status, data = maria.get("/api/me/assignment")
        self.assertEqual(status, 409)
        self.assertTrue(data["needs_reveal"])
        # preferencias
        status, data = maria.put("/api/me/preferences", {"likes": "Libros", "colors": "Rojo", "hobbies": "Pintar", "notes": "Talla M"})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["has_preferences"])
        # ruleta: solo nombres de los demás, sin asignación
        status, data = maria.get("/api/me/roulette")
        self.assertEqual(status, 200)
        self.assertEqual(sorted(data["names"]), sorted(n for n in NAMES if n != "María"))
        self.assertNotIn("recipient", data)
        # revelar = asignación ya guardada
        status, data = maria.post("/api/me/reveal")
        self.assertEqual(status, 200)
        expected = inv[assignments[ids["María"]]]
        self.assertEqual(data["recipient"]["name"], expected)
        self.assertIsNone(data["preferences"])  # el destinatario aún no registró gustos
        self.assertEqual(self.db_assignments(), assignments)  # el sorteo no cambió
        # el código ya no se puede reutilizar
        other = Client(self.app)
        status, _ = self.register(other, token, ids["María"], codes["María"], pin="9999")
        self.assertEqual(status, 409)
        # login posterior
        status, _ = maria.post("/api/me/logout")
        self.assertEqual(status, 200)
        self.assertEqual(maria.get("/api/me")[0], 401)
        again = Client(self.app)
        status, _ = again.post(f"/api/e/{token}/login", {"participant_id": ids["María"], "pin": "0000"}, csrf=False)
        self.assertEqual(status, 401)
        status, data = again.post(f"/api/e/{token}/login", {"participant_id": ids["María"], "pin": "4321"}, csrf=False)
        self.assertEqual(status, 200)
        self.assertTrue(data["participant"]["revealed"])
        status, data = again.get("/api/me/assignment")
        self.assertEqual(data["recipient"]["name"], expected)
        self.assertEqual(self.db_assignments(), assignments)

    def test_recipient_preferences_and_update_flag(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        assignments = self.db_assignments()
        inv = {v: k for k, v in ids.items()}
        giver_name = "María"
        receiver_name = inv[assignments[ids[giver_name]]]
        giver, receiver = Client(self.app), Client(self.app)
        self.register(giver, token, ids[giver_name], codes[giver_name])
        self.register(receiver, token, ids[receiver_name], codes[receiver_name], pin="5555")
        receiver.put("/api/me/preferences", {"likes": "Perfume", "avoids": "Ropa", "foods": "Dulces"})
        status, data = giver.post("/api/me/reveal")
        self.assertEqual(data["preferences"]["likes"], "Perfume")
        self.assertEqual(data["preferences"]["avoids"], "Ropa")
        self.assertFalse(data["preferences_changed_since_last_visit"])
        giver.post("/api/me/assignment/seen")
        status, data = giver.get("/api/me/assignment")
        self.assertFalse(data["preferences_changed_since_last_visit"])
        # guardar lo mismo no cuenta como actualización
        receiver.put("/api/me/preferences", {"likes": "Perfume", "avoids": "Ropa", "foods": "Dulces"})
        self.assertFalse(giver.get("/api/me/assignment")[1]["preferences_changed_since_last_visit"])
        # un cambio real sí
        receiver.put("/api/me/preferences", {"likes": "Perfume y libros", "avoids": "Ropa", "foods": "Dulces"})
        status, data = giver.get("/api/me/assignment")
        self.assertTrue(data["preferences_changed_since_last_visit"])
        self.assertEqual(data["preferences"]["likes"], "Perfume y libros")
        giver.post("/api/me/assignment/seen")
        self.assertFalse(giver.get("/api/me/assignment")[1]["preferences_changed_since_last_visit"])
        # edición de las propias preferencias persiste
        status, data = receiver.get("/api/me/preferences")
        self.assertEqual(data["preferences"]["likes"], "Perfume y libros")

    def test_participants_cannot_read_other_people_data(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        a, b = Client(self.app), Client(self.app)
        self.register(a, token, ids["María"], codes["María"], "1111")
        self.register(b, token, ids["Juan"], codes["Juan"], "2222")
        b.put("/api/me/preferences", {"likes": "secreto de Juan"})
        # intentos de manipular parámetros: se ignoran, solo cuenta la sesión
        status, data = a.put("/api/me/preferences", {"participant_id": ids["Juan"], "likes": "hack"})
        self.assertEqual(status, 200)
        self.assertEqual(b.get("/api/me/preferences")[1]["preferences"]["likes"], "secreto de Juan")
        status, data = a.post("/api/me/reveal", {"participant_id": ids["Juan"]})
        assignments = self.db_assignments()
        inv = {v: k for k, v in ids.items()}
        self.assertEqual(data["recipient"]["name"], inv[assignments[ids["María"]]])
        for path in ("/api/me/assignment/../../admin/events", f"/api/me/{ids['Juan']}/assignment", f"/api/participants/{ids['Juan']}"):
            self.assertIn(a.get(path)[0], (404, 401))
        # un participante no entra a rutas de administrador
        self.assertEqual(a.get("/api/admin/events")[0], 401)
        self.assertEqual(a.get(f"/api/admin/events/{event_id}")[0], 401)
        # sin sesión no hay nada
        anon = Client(self.app)
        for path in ("/api/me", "/api/me/assignment", "/api/me/preferences", "/api/me/roulette"):
            self.assertEqual(anon.get(path)[0], 401, path)
        self.assertEqual(anon.post("/api/me/reveal")[0], 401)

    def test_participant_cookie_does_not_work_for_other_event(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        a = Client(self.app)
        self.register(a, token, ids["María"], codes["María"], "1111")
        # el login con un id de OTRO evento se rechaza
        status, _ = a.post(f"/api/e/{token}/login", {"participant_id": 99999, "pin": "1111"}, csrf=False)
        self.assertEqual(status, 404)

    def test_pin_is_hashed_and_rate_limited(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        self.register(Client(self.app), token, ids["Ana"], codes["Ana"], "pin-secreto")
        conn = self.db()
        stored = conn.execute("SELECT pin_hash FROM participants WHERE id = ?", (ids["Ana"],)).fetchone()[0]
        plain_codes = conn.execute("SELECT COUNT(*) FROM invite_codes WHERE code_plain IS NOT NULL AND participant_id = ?", (ids["Ana"],)).fetchone()[0]
        conn.close()
        self.assertNotIn("pin-secreto", stored)
        self.assertEqual(plain_codes, 0)  # el código usado deja de guardarse en claro
        client = Client(self.app)
        for _ in range(5):
            self.assertEqual(client.post(f"/api/e/{token}/login", {"participant_id": ids["Ana"], "pin": "mal-pin"}, csrf=False)[0], 401)
        status, data = client.post(f"/api/e/{token}/login", {"participant_id": ids["Ana"], "pin": "pin-secreto"}, csrf=False)
        self.assertEqual(status, 429)  # bloqueado incluso con el PIN correcto

    def test_invite_code_brute_force_is_limited(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        client = Client(self.app)
        for _ in range(5):
            self.assertEqual(self.register(client, token, ids["Luisa"], "AAAA-BBBB")[0], 401)
        self.assertEqual(self.register(client, token, ids["Luisa"], codes["Luisa"])[0], 429)

    def test_duplicate_registration_prevented(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        self.assertEqual(self.register(Client(self.app), token, ids["Pedro"], codes["Pedro"])[0], 201)
        self.assertEqual(self.register(Client(self.app), token, ids["Pedro"], codes["Pedro"])[0], 409)
        d = self.detail(event_id)
        self.assertEqual(d["stats"]["registered"], 1)
        self.assertEqual(d["stats"]["pending_codes"], 5)

    def test_admin_dashboard_tracks_registration_and_preferences(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        c = Client(self.app)
        self.register(c, token, ids["Carlos"], codes["Carlos"])
        d = self.detail(event_id)
        carlos = next(p for p in d["participants"] if p["name"] == "Carlos")
        self.assertTrue(carlos["registered"])
        self.assertFalse(carlos["has_preferences"])
        self.assertIsNone(carlos["code"])
        c.put("/api/me/preferences", {"likes": "Café"})
        d = self.detail(event_id)
        self.assertEqual(d["stats"]["preferences_done"], 1)
        # el panel no expone el contenido de las preferencias
        self.assertNotIn("Café", str(d))

    def test_reset_access_flow(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        c = Client(self.app)
        self.register(c, token, ids["Juan"], codes["Juan"], "viejo-pin")
        c.put("/api/me/preferences", {"likes": "Guitarra"})
        base = f"/api/admin/events/{event_id}/participants/{ids['Juan']}/reset-access"
        status, data = self.admin.post(base)
        self.assertEqual(status, 200)
        self.assertEqual(data["purpose"], "reset")
        new_code = data["code"]
        # la sesión anterior y el PIN viejo dejan de servir
        self.assertEqual(c.get("/api/me")[0], 401)
        anon = Client(self.app)
        status, _ = anon.post(f"/api/e/{token}/login", {"participant_id": ids["Juan"], "pin": "viejo-pin"}, csrf=False)
        self.assertEqual(status, 403)
        # el código de recuperación no sirve para "primera vez" y viceversa
        self.assertEqual(self.register(anon, token, ids["Juan"], new_code)[0], 409)
        self.assertEqual(anon.post(f"/api/e/{token}/recover", {"participant_id": ids["Juan"], "code": "ABCD-EFGH", "pin": "nuevo-pin"}, csrf=False)[0], 401)
        status, data = anon.post(f"/api/e/{token}/recover", {"participant_id": ids["Juan"], "code": new_code, "pin": "nuevo-pin"}, csrf=False)
        self.assertEqual(status, 200, data)
        # conserva sus preferencias y asignación
        self.assertEqual(anon.get("/api/me/preferences")[1]["preferences"]["likes"], "Guitarra")
        self.assertEqual(anon.post(f"/api/e/{token}/recover", {"participant_id": ids["Juan"], "code": new_code, "pin": "otro-pin"}, csrf=False)[0], 401)
        self.assertEqual(Client(self.app).post(f"/api/e/{token}/login", {"participant_id": ids["Juan"], "pin": "nuevo-pin"}, csrf=False)[0], 200)
        # reiniciar a alguien que no se ha registrado: nuevo código de registro
        status, data = self.admin.post(f"/api/admin/events/{event_id}/participants/{ids['Ana']}/reset-access")
        self.assertEqual(data["purpose"], "register")
        self.assertNotEqual(data["code"], codes["Ana"])
        self.assertEqual(self.register(Client(self.app), token, ids["Ana"], codes["Ana"])[0], 401)
        self.assertEqual(self.register(Client(self.app), token, ids["Ana"], data["code"])[0], 201)

    def test_closed_event_blocks_participants(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        c = Client(self.app)
        self.register(c, token, ids["Juan"], codes["Juan"])
        self.admin.post(f"/api/admin/events/{event_id}/status", {"status": "closed"})
        self.assertEqual(c.post("/api/me/reveal")[0], 403)
        self.assertEqual(c.put("/api/me/preferences", {"likes": "x"})[0], 403)
        self.assertEqual(Client(self.app).post(f"/api/e/{token}/login", {"participant_id": ids["Juan"], "pin": "1234"}, csrf=False)[0], 403)
        self.admin.post(f"/api/admin/events/{event_id}/status", {"status": "active"})
        self.assertEqual(c.post("/api/me/reveal")[0], 200)

    def test_preferences_validation(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        c = Client(self.app)
        self.register(c, token, ids["Juan"], codes["Juan"])
        self.assertEqual(c.put("/api/me/preferences", {"likes": "x" * 5000})[0], 400)
        self.assertEqual(c.put("/api/me/preferences", {"likes": ["lista"]})[0], 400)
        status, data = c.put("/api/me/preferences", {"likes": "<script>alert(1)</script>"})
        self.assertEqual(status, 200)  # se guarda como texto; el frontend lo escapa
        self.assertEqual(c.get("/api/me/preferences")[1]["preferences"]["likes"], "<script>alert(1)</script>")

    def test_everything_persists_across_restart(self):
        event_id, token = self.drawn_event()
        ids = self.ids(event_id)
        codes = self.codes(event_id)
        c = Client(self.app)
        self.register(c, token, ids["Juan"], codes["Juan"], "persistente")
        c.put("/api/me/preferences", {"likes": "Té"})
        reveal = c.post("/api/me/reveal")[1]["recipient"]["name"]
        assignments = self.db_assignments()
        # "reinicio" del servidor: nueva aplicación sobre el mismo archivo
        app2 = create_app({"DATABASE": self.db_path})
        c2 = Client(app2)
        status, data = c2.post(f"/api/e/{token}/login", {"participant_id": ids["Juan"], "pin": "persistente"}, csrf=False)
        self.assertEqual(status, 200)
        self.assertEqual(c2.get("/api/me/assignment")[1]["recipient"]["name"], reveal)
        self.assertEqual(c2.get("/api/me/preferences")[1]["preferences"]["likes"], "Té")
        self.assertEqual(self.db_assignments(), assignments)
        # la sesión previa (cookie) sigue siendo válida tras el reinicio
        self.assertEqual(c.get("/api/me")[0], 200)


class StaticTests(ApiTestCase):
    def test_frontend_is_served_with_security_headers(self):
        client = self.app.test_client()
        for path in ("/", "/admin", "/admin.html", "/e/loquesea", "/ruleta.html", "/css/styles.css", "/js/api.js"):
            with client.get(path) as resp:
                self.assertEqual(resp.status_code, 200, path)
                self.assertIn("default-src 'self'", resp.headers["Content-Security-Policy"])
                self.assertEqual(resp.headers["Referrer-Policy"], "no-referrer")
        for path in ("/nope.html", "/../backend/config.py", "/api/nada", "/database/angelito.db"):
            with client.get(path) as resp:
                self.assertEqual(resp.status_code, 404, path)


class MySQLCompatibilityTests(unittest.TestCase):
    def test_mysql_schema_and_placeholder_translation(self):
        from backend.database import MYSQL_TABLES, MYSQL_TRIGGERS, MySQLDB

        self.assertEqual(len(MYSQL_TABLES), 10)
        self.assertEqual(set(MYSQL_TRIGGERS), {"assignments_no_update", "assignments_no_delete"})
        for ddl in MYSQL_TABLES:
            self.assertNotIn("AUTOINCREMENT", ddl)
            self.assertNotIn("COLLATE NOCASE", ddl)
            self.assertIn("ENGINE=InnoDB", ddl)
            self.assertIn("utf8mb4_unicode_ci", ddl)

        # Verificar que MySQLDB traduce '?' -> '%s' y escapa '%' literales.
        executed = []

        class FakeCursor:
            def execute(self, sql, params=None):
                executed.append((sql, params))

            def close(self):
                pass

        class FakeConn:
            def cursor(self):
                return FakeCursor()

            def close(self):
                pass

        wrapper = MySQLDB.__new__(MySQLDB)
        wrapper._conn = FakeConn()
        wrapper._cursors = []
        wrapper.execute("SELECT * FROM admins WHERE username = ? AND display_name <> '100%'", ("ana",))
        self.assertEqual(executed[0], ("SELECT * FROM admins WHERE username = %s AND display_name <> '100%%'", ("ana",)))
        wrapper.execute("SELECT 1")
        self.assertEqual(executed[1], ("SELECT 1", None))
        wrapper.close()


if __name__ == "__main__":
    unittest.main()
