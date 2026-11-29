"""Acceso a la tabla usuario."""

from datetime import datetime, timezone
from typing import Optional

from app.repositories.supabase_client import obtener_cliente, primera_fila

TABLA = "usuario"


def crear_usuario(nombre_usuario: str, contraseña_hash: str, wallet: str) -> dict:
    """Recibe la contraseña ya hasheada (lo hace la capa de servicios); nunca texto plano."""
    fila = {"nombre_usuario": nombre_usuario, "contraseña": contraseña_hash, "wallet": wallet}
    return primera_fila(obtener_cliente().table(TABLA).insert(fila).execute())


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
