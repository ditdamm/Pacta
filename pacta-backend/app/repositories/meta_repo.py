"""Operaciones de persistencia para metas y sus integrantes."""
from __future__ import annotations

from app.repositories._supabase import (
    exigir_texto,
    fecha_utc_iso,
    fila_unica,
    filas,
    get_supabase_client,
    monto_texto,
    validar_moneda,
)


_ESTADOS_MIEMBRO = {"activo", "salio", "expulsado"}


def crear_meta(datos_meta: dict, id_creador: str) -> dict:
    if not isinstance(datos_meta, dict):
        raise TypeError("datos_meta debe ser un diccionario.")
    creator_id = exigir_texto(id_creador, "id_creador")
    payload = dict(datos_meta)
    for field in ("nombre_meta", "tipo", "fecha_inicio", "fecha_fin"):
        payload[field] = exigir_texto(payload.get(field), field)
    if payload["tipo"] not in {"personal", "grupal"}:
        raise ValueError("tipo debe ser 'personal' o 'grupal'.")
    payload["monto"] = monto_texto(payload.get("monto"))
    payload["moneda"] = validar_moneda(payload.get("moneda"))

    response = get_supabase_client().rpc(
        "pacta_crear_meta",
        {"p_datos_meta": payload, "p_id_creador": creator_id},
    ).execute()
    return fila_unica(response, "crear la meta y agregar a su creador")


def agregar_miembro(id_meta: str, id_usuario: str) -> dict:
    meta_id = exigir_texto(id_meta, "id_meta")
    user_id = exigir_texto(id_usuario, "id_usuario")
    response = (
        get_supabase_client()
        .table("meta_usuario")
        .insert(
            {
                "id_meta": meta_id,
                "id_usuario": user_id,
                "hora_fecha_ingreso": fecha_utc_iso(),
                "estado": "activo",
            }
        )
        .select("*")
        .execute()
    )
    return fila_unica(response, "agregar el miembro a la meta")


def obtener_meta(id_meta: str) -> dict | None:
    meta_id = exigir_texto(id_meta, "id_meta")
    response = (
        get_supabase_client()
        .table("meta")
        .select("*")
        .eq("id_meta", meta_id)
        .limit(1)
        .execute()
    )
    records = filas(response, "buscar la meta")
    return records[0] if records else None


def listar_metas_usuario(id_usuario: str) -> list:
    user_id = exigir_texto(id_usuario, "id_usuario")
    memberships = (
        get_supabase_client()
        .table("meta_usuario")
        .select("id_meta")
        .eq("id_usuario", user_id)
        .eq("estado", "activo")
        .execute()
    )
    meta_ids = list(
        dict.fromkeys(
            row["id_meta"]
            for row in filas(memberships, "listar las metas del usuario")
        )
    )
    if not meta_ids:
        return []
    response = (
        get_supabase_client()
        .table("meta")
        .select("*")
        .in_("id_meta", meta_ids)
        .execute()
    )
    return filas(response, "obtener las metas del usuario")


def obtener_miembros_activos(id_meta: str) -> list:
    meta_id = exigir_texto(id_meta, "id_meta")
    response = (
        get_supabase_client()
        .table("meta_usuario")
        .select("*")
        .eq("id_meta", meta_id)
        .eq("estado", "activo")
        .execute()
    )
    return filas(response, "obtener los miembros activos")


def sumar_abonado(id_meta: str, monto: float) -> dict:
    meta_id = exigir_texto(id_meta, "id_meta")
    response = get_supabase_client().rpc(
        "pacta_sumar_abonado",
        {"p_id_meta": meta_id, "p_monto": monto_texto(monto)},
    ).execute()
    return fila_unica(response, "actualizar el monto abonado")


def actualizar_estado_miembro(id_meta: str, id_usuario: str, estado: str) -> bool:
    meta_id = exigir_texto(id_meta, "id_meta")
    user_id = exigir_texto(id_usuario, "id_usuario")
    member_state = exigir_texto(estado, "estado")
    if member_state not in _ESTADOS_MIEMBRO:
        raise ValueError("estado debe ser 'activo', 'salio' o 'expulsado'.")
    response = (
        get_supabase_client()
        .table("meta_usuario")
        .update({"estado": member_state})
        .eq("id_meta", meta_id)
        .eq("id_usuario", user_id)
        .select("id_meta,id_usuario")
        .execute()
    )
    return bool(filas(response, "actualizar el estado del miembro"))
