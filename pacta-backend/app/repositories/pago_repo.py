"""Operaciones de persistencia para pagos."""
from __future__ import annotations

from decimal import Decimal

from app.repositories._supabase import (
    exigir_texto,
    fila_unica,
    filas,
    get_supabase_client,
    monto_texto,
    validar_moneda,
)


_ESTADOS_PAGO = {"completada", "error", "procesando"}


def crear_pago(datos_pago: dict) -> dict:
    if not isinstance(datos_pago, dict):
        raise TypeError("datos_pago debe ser un diccionario.")
    payload = dict(datos_pago)
    for field in ("id_meta", "id_usuario", "hash_transaccion"):
        payload[field] = exigir_texto(payload.get(field), field)
    payload["monto"] = monto_texto(payload.get("monto"))
    payload["moneda"] = validar_moneda(payload.get("moneda"))
    payload["estado"] = exigir_texto(payload.get("estado", "procesando"), "estado")
    if payload["estado"] not in _ESTADOS_PAGO:
        raise ValueError("estado de pago no permitido.")

    response = get_supabase_client().rpc(
        "pacta_crear_pago",
        {"p_datos_pago": payload},
    ).execute()
    return fila_unica(response, "crear el pago")


def obtener_por_hash(hash_tx: str) -> dict | None:
    transaction_hash = exigir_texto(hash_tx, "hash_tx")
    response = (
        get_supabase_client()
        .table("pago")
        .select("*")
        .eq("hash_transaccion", transaction_hash)
        .limit(1)
        .execute()
    )
    records = filas(response, "buscar el pago por hash")
    return records[0] if records else None


def obtener_total_aportado_usuario(id_meta: str, id_usuario: str) -> float:
    meta_id = exigir_texto(id_meta, "id_meta")
    user_id = exigir_texto(id_usuario, "id_usuario")
    response = (
        get_supabase_client()
        .table("pago")
        .select("monto")
        .eq("id_meta", meta_id)
        .eq("id_usuario", user_id)
        .eq("estado", "completada")
        .execute()
    )
    total = sum(
        (Decimal(str(row["monto"])) for row in filas(response, "sumar los pagos completados")),
        Decimal("0"),
    )
    return float(total)
