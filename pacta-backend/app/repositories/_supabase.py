"""Utilidades compartidas para los repositorios de Supabase."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Any

from app.config import Config


@lru_cache(maxsize=1)
def get_supabase_client() -> Any:
    if not Config.SUPABASE_URL or not Config.SUPABASE_KEY:
        raise RuntimeError("SUPABASE_URL y SUPABASE_KEY deben estar configurados.")

    from supabase import create_client

    return create_client(Config.SUPABASE_URL, Config.SUPABASE_KEY)


def filas(response: Any, operacion: str) -> list[dict[str, Any]]:
    data = response.data
    if data is None:
        return []
    if isinstance(data, dict):
        return [data]
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise RuntimeError(f"Respuesta inválida de Supabase al {operacion}.")
    return data


def fila_unica(response: Any, operacion: str) -> dict[str, Any]:
    records = filas(response, operacion)
    if len(records) != 1:
        raise RuntimeError(
            f"Se esperaba un registro al {operacion}; Supabase devolvió {len(records)}."
        )
    return records[0]


def validar_moneda(moneda: str | None) -> str:
    if moneda is None:
        return "SOL"
    if not isinstance(moneda, str):
        raise ValueError("La moneda debe ser SOL o USDC.")
    normalized = moneda.strip().upper()
    if normalized not in {"SOL", "USDC"}:
        raise ValueError("La moneda debe ser SOL o USDC.")
    return normalized


def validar_monto(monto: Any, nombre: str = "monto") -> Decimal:
    try:
        amount = Decimal(str(monto))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{nombre} debe ser un número válido.") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError(f"{nombre} debe ser mayor que cero.")
    return amount


def monto_texto(monto: Any, nombre: str = "monto") -> str:
    return format(validar_monto(monto, nombre), "f")


def exigir_texto(valor: Any, nombre: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"{nombre} es obligatorio.")
    return valor.strip()


def fecha_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
