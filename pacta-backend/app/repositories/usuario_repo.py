"""Acceso a la tabla usuario."""

from datetime import datetime, timezone
from typing import Optional

from app.repositories.supabase_client import obtener_cliente, primera_fila

TABLA = "usuario"


def crear_usuario(
    nombre_usuario: str,
    contraseña_hash: str,
    wallet: str,
    id_usuario: Optional[str] = None,
    wallet_verificada_en: Optional[str] = None,
    terminos_aceptados_en: Optional[str] = None,
) -> dict:
    """Recibe la contraseña ya hasheada (lo hace la capa de servicios); nunca texto plano."""
    fila = {"nombre_usuario": nombre_usuario, "contraseña": contraseña_hash, "wallet": wallet}
    if id_usuario is not None:
        fila["id_usuario"] = id_usuario
    if wallet_verificada_en is not None:
        fila["wallet_verificada_en"] = wallet_verificada_en
    if terminos_aceptados_en is not None:
        fila["terminos_aceptados_en"] = terminos_aceptados_en
    return primera_fila(obtener_cliente().table(TABLA).insert(fila).execute())


def crear_desafio_wallet(
    id_usuario: str, wallet: str, nonce: str, expira_en: str
) -> dict:
    fila = {
        "id_usuario": id_usuario,
        "wallet": wallet,
        "nonce": nonce,
        "expira_en": expira_en,
    }
    return primera_fila(
        obtener_cliente().table("desafio_wallet").insert(fila).execute()
    )


def obtener_desafio_wallet(nonce: str) -> Optional[dict]:
    ahora = datetime.now(timezone.utc).isoformat()
    respuesta = (
        obtener_cliente()
        .table("desafio_wallet")
        .select("*")
        .eq("nonce", nonce)
        .is_("consumido_en", "null")
        .gt("expira_en", ahora)
        .limit(1)
        .execute()
    )
    return primera_fila(respuesta)


def consumir_desafio_wallet(nonce: str) -> Optional[dict]:
    ahora = datetime.now(timezone.utc).isoformat()
    respuesta = (
        obtener_cliente()
        .table("desafio_wallet")
        .update({"consumido_en": ahora})
        .eq("nonce", nonce)
        .is_("consumido_en", "null")
        .gt("expira_en", ahora)
        .execute()
    )
    return primera_fila(respuesta)


def obtener_usuario(id_usuario: str) -> Optional[dict]:
    return _buscar_por("id_usuario", id_usuario)


def obtener_usuario_por_wallet(wallet: str) -> Optional[dict]:
    return _buscar_por("wallet", wallet)


def obtener_usuario_por_nombre(nombre_usuario: str) -> Optional[dict]:
    return _buscar_por("nombre_usuario", nombre_usuario)


def marcar_wallet_verificada(id_usuario: str) -> Optional[dict]:
    return _marcar_ahora(id_usuario, "wallet_verificada_en")


def marcar_terminos_aceptados(id_usuario: str) -> Optional[dict]:
    return _marcar_ahora(id_usuario, "terminos_aceptados_en")


def _marcar_ahora(id_usuario: str, columna: str) -> Optional[dict]:
    cambios = {columna: datetime.now(timezone.utc).isoformat()}
    return primera_fila(obtener_cliente().table(TABLA).update(cambios).eq("id_usuario", id_usuario).execute())


def _buscar_por(columna: str, valor: str) -> Optional[dict]:
    return primera_fila(obtener_cliente().table(TABLA).select("*").eq(columna, valor).limit(1).execute())
