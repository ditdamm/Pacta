"""Operaciones de persistencia para usuarios."""
from __future__ import annotations

from app.repositories._supabase import (
    exigir_texto,
    fecha_utc_iso,
    fila_unica,
    filas,
    get_supabase_client,
)


_COLUMNAS_PUBLICAS = "id_usuario,nombre_usuario,wallet,hora_fecha_registro"


def crear_usuario(nombre_usuario: str, password_hash: str, wallet: str) -> dict:
    payload = {
        "nombre_usuario": exigir_texto(nombre_usuario, "nombre_usuario"),
        "contraseña": exigir_texto(password_hash, "password_hash"),
        "wallet": exigir_texto(wallet, "wallet"),
        "hora_fecha_registro": fecha_utc_iso(),
    }
    response = (
        get_supabase_client()
        .table("usuario")
        .insert(payload)
        .select(_COLUMNAS_PUBLICAS)
        .execute()
    )
    return fila_unica(response, "crear el usuario")


def obtener_por_wallet(wallet: str) -> dict | None:
    wallet_value = exigir_texto(wallet, "wallet")
    response = (
        get_supabase_client()
        .table("usuario")
        .select(_COLUMNAS_PUBLICAS)
        .eq("wallet", wallet_value)
        .limit(1)
        .execute()
    )
    records = filas(response, "buscar el usuario por wallet")
    return records[0] if records else None


def obtener_por_id(id_usuario: str) -> dict | None:
    user_id = exigir_texto(id_usuario, "id_usuario")
    response = (
        get_supabase_client()
        .table("usuario")
        .select(_COLUMNAS_PUBLICAS)
        .eq("id_usuario", user_id)
        .limit(1)
        .execute()
    )
    records = filas(response, "buscar el usuario por id")
    return records[0] if records else None
