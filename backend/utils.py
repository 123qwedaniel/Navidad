"""Utilidades comunes: errores de API, validaciones y helpers."""
import re
import secrets
import unicodedata
from datetime import datetime, timezone

from flask import request


class ApiError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def get_json() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "La solicitud debe enviarse como JSON válido.")
    return data


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(value, label: str, *, max_len: int, min_len: int = 0, multiline: bool = False) -> str:
    """Normaliza y valida un texto recibido del cliente."""
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ApiError(400, f"{label} no es válido.")
    value = unicodedata.normalize("NFC", value)
    value = _CONTROL.sub("", value).replace("\r\n", "\n").replace("\r", "\n")
    if not multiline:
        value = re.sub(r"\s+", " ", value)
    value = value.strip()
    if len(value) < min_len:
        if min_len == 1:
            raise ApiError(400, f"{label} es obligatorio.")
        raise ApiError(400, f"{label} debe tener al menos {min_len} caracteres.")
    if len(value) > max_len:
        raise ApiError(400, f"{label} no puede superar {max_len} caracteres.")
    return value


def clean_person_name(value) -> str:
    name = clean_text(value, "El nombre", max_len=60, min_len=1)
    return name


def clean_int(value, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, str) and value.isdigit():
            return int(value)
        raise ApiError(400, f"{label} no es válido.")
    return value


def clean_budget(value):
    if value in (None, ""):
        return None
    try:
        budget = float(value)
    except (TypeError, ValueError):
        raise ApiError(400, "El presupuesto debe ser un número.")
    if budget != budget or budget < 0 or budget > 1_000_000_000:
        raise ApiError(400, "El presupuesto no es válido.")
    return round(budget, 2)


def clean_currency(value) -> str:
    value = clean_text(value or "RD$", "La moneda", max_len=8, min_len=1)
    return value


def new_token(nbytes: int = 18) -> str:
    return secrets.token_urlsafe(nbytes)
