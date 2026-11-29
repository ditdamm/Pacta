"""Acceso a la tabla pago (aportes hacia la Cuenta Maestra)."""

from decimal import Decimal
from typing import Optional

from app.repositories.supabase_client import obtener_cliente, primera_fila

TABLA = "pago"


def guardar_pago(id_meta: str, id_usuario: str, monto: int, hash_transaccion: str) -> dict:
    """Registra el aporte (monto en lamports) en estado 'procesando'. Un hash duplicado falla al insertar."""
    fila = {
        "id_meta": id_meta,
        "id_usuario": id_usuario,
        "monto": monto,
        "hash_transaccion": hash_transaccion,
    }
    return primera_fila(obtener_cliente().table(TABLA).insert(fila).execute())


def obtener_pago(id_pago: str) -> Optional[dict]:
    return primera_fila(obtener_cliente().table(TABLA).select("*").eq("id_pago", id_pago).limit(1).execute())


def obtener_pago_por_hash(hash_transaccion: str) -> Optional[dict]:
    respuesta = obtener_cliente().table(TABLA).select("*").eq("hash_transaccion", hash_transaccion).limit(1).execute()
    return primera_fila(respuesta)


def existe_hash(hash_transaccion: str) -> bool:
    return obtener_pago_por_hash(hash_transaccion) is not None


def acreditar_pago(
    id_pago: str,
    monto_verificado: int,
    precio_sol_aporte: Decimal,
    monto_usdc: int = 0,
) -> dict:
    """Marca el pago como completado con el monto verificado on-chain y suma meta.abonado.

    Devuelve la meta actualizada.
    """
    parametros = {
        "p_id_pago": id_pago,
        "p_monto": monto_verificado,
        "p_precio_sol_aporte": str(precio_sol_aporte),
        "p_monto_usdc": monto_usdc,
    }
    return primera_fila(obtener_cliente().rpc("acreditar_pago", parametros).execute())


def marcar_pago_error(id_pago: str, detalle: str) -> Optional[dict]:
    cambios = {"estado": "error", "detalle_error": detalle}
    respuesta = (
        obtener_cliente().table(TABLA).update(cambios).eq("id_pago", id_pago).eq("estado", "procesando").execute()
    )
    return primera_fila(respuesta)


def listar_pagos_meta(id_meta: str) -> list[dict]:
    return obtener_cliente().table(TABLA).select("*").eq("id_meta", id_meta).order("hora_fecha").execute().data


def total_aportado(id_meta: str, id_usuario: str) -> int:
    """SUM(pago.monto) de los pagos completados del usuario en la meta (Art. 1.4)."""
    respuesta = (
        obtener_cliente()
        .table(TABLA)
        .select("monto")
        .eq("id_meta", id_meta)
        .eq("id_usuario", id_usuario)
        .eq("estado", "completada")
        .execute()
    )
    return sum(int(fila["monto"]) for fila in respuesta.data)


def listar_pagos_procesando() -> list[dict]:
    return obtener_cliente().table(TABLA).select("*").eq("estado", "procesando").order("hora_fecha").execute().data
