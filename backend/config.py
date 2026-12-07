"""Configuración de la aplicación (se puede ajustar con variables de entorno)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


class Config:
    # Rutas
    FRONTEND_DIR = str(BASE_DIR / "frontend")
    DATABASE = os.environ.get("ANGELITO_DB", str(BASE_DIR / "database" / "angelito.db"))

    # Servidor
    HOST = os.environ.get("ANGELITO_HOST", "127.0.0.1")
    PORT = int(os.environ.get("ANGELITO_PORT", "5000"))
    DEBUG = _flag("ANGELITO_DEBUG", False)

    # Seguridad
    # Poner en 1 cuando se sirva por HTTPS (marca las cookies como "Secure").
    COOKIE_SECURE = _flag("ANGELITO_HTTPS", False)
    # Permite que cualquiera cree una cuenta de administrador. Desactívalo en
    # producción una vez creada tu cuenta (ANGELITO_ALLOW_ADMIN_SIGNUP=0).
    ALLOW_ADMIN_SIGNUP = _flag("ANGELITO_ALLOW_ADMIN_SIGNUP", True)
    # Solo activar detrás de un proxy inverso de confianza (usa X-Forwarded-For).
    TRUST_PROXY = _flag("ANGELITO_TRUST_PROXY", False)

    ADMIN_SESSION_HOURS = 8
    PARTICIPANT_SESSION_DAYS = 30

    # Protección contra fuerza bruta
    MAX_FAILED_ATTEMPTS = 5          # intentos fallidos por identidad (usuario / participante)
    MAX_FAILED_ATTEMPTS_IP = 30      # intentos fallidos por dirección IP
    ATTEMPT_WINDOW_SECONDS = 15 * 60

    MIN_PARTICIPANTS = 3
    MAX_PARTICIPANTS = 200
    MAX_EVENTS_PER_ADMIN = 50
    MAX_CONTENT_LENGTH = 256 * 1024
