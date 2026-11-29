"""Operaciones de persistencia para extracciones, votos y depósitos."""
from __future__ import annotations

from app.repositories._supabase import (
    exigir_texto,
    fila_unica,
    get_supabase_client,
    monto_texto,
    validar_moneda,
)


_MOTIVOS_EXTRACCION = {
    "meta completa",
    "cancelacion",
    "retiro de un miembro",
}
_ESTADOS_VOTO = {"aprobado", "abstencion", "no voto", "negativo"}


def crear_extraccion(datos_extraccion: dict, ids_miembros: list) -> dict:
    if not isinstance(datos_extraccion, dict):
        raise TypeError("datos_extraccion debe ser un diccionario.")
    if not isinstance(ids_miembros, list) or not ids_miembros:
        raise ValueError("ids_miembros debe contener al menos un integrante activo.")
    member_ids = [exigir_texto(user_id, "id_usuario") for user_id in ids_miembros]
    if len(set(member_ids)) != len(member_ids):
        raise ValueError("ids_miembros no puede contener integrantes duplicados.")

    payload = dict(datos_extraccion)
    payload["id_meta"] = exigir_texto(payload.get("id_meta"), "id_meta")
    payload["motivo"] = exigir_texto(payload.get("motivo"), "motivo")
    if payload["motivo"] not in _MOTIVOS_EXTRACCION:
        raise ValueError("motivo de extracción no permitido.")
    payload["estado"] = exigir_texto(payload.get("estado"), "estado")
    payload["total"] = monto_texto(payload.get("total"), "total")

    response = get_supabase_client().rpc(
        "pacta_crear_extraccion",
        {
            "p_datos_extraccion": payload,
            "p_ids_miembros": member_ids,
        },
    ).execute()
    return fila_unica(response, "crear la extracción y sus votos iniciales")


def registrar_voto_cuorum(
    id_extraccion: str,
    id_usuario: str,
    estado: str,
    no_repudio: str,
) -> dict:
    extraction_id = exigir_texto(id_extraccion, "id_extraccion")
    user_id = exigir_texto(id_usuario, "id_usuario")
    vote_state = exigir_texto(estado, "estado")
    if vote_state not in _ESTADOS_VOTO:
        raise ValueError("estado de voto no permitido.")
    if vote_state == "aprobado":
        proof = exigir_texto(no_repudio, "no_repudio")
    else:
        if no_repudio is not None and not isinstance(no_repudio, str):
            raise TypeError("no_repudio debe ser texto o None.")
        proof = no_repudio.strip() if no_repudio is not None else ""

    response = get_supabase_client().rpc(
        "pacta_registrar_voto_cuorum",
        {
            "p_id_extraccion": extraction_id,
            "p_id_usuario": user_id,
            "p_estado": vote_state,
            "p_no_repudio": proof or None,
        },
    ).execute()
    return fila_unica(response, "registrar el voto")


def crear_deposito(datos_deposito: dict) -> dict:
    if not isinstance(datos_deposito, dict):
        raise TypeError("datos_deposito debe ser un diccionario.")
    payload = dict(datos_deposito)
    for field in ("id_extraccion", "id_usuario", "cuenta_destino", "estado"):
        payload[field] = exigir_texto(payload.get(field), field)
    payload["monto"] = monto_texto(payload.get("monto"))
    payload["moneda"] = validar_moneda(payload.get("moneda"))

    response = get_supabase_client().rpc(
        "pacta_crear_deposito",
        {"p_datos_deposito": payload},
    ).execute()
    return fila_unica(response, "crear el depósito")
