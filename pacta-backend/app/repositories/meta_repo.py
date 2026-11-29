"""Acceso a meta, meta_usuario y auditoria_escudo.

Montos: SOL en lamports (monto, abonado, saldo_lamports), USDC en micro-USDC (saldo_usdc).
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from app.repositories.supabase_client import obtener_cliente, primera_fila

TABLA_META = "meta"
TABLA_MIEMBROS = "meta_usuario"
TABLA_AUDITORIA = "auditoria_escudo"


def crear_meta(
    id_creador: str,
    nombre_meta: str,
    tipo: str,
    monto: int,
    fecha_fin: datetime,
    descripcion: Optional[str] = None,
    fecha_inicio: Optional[datetime] = None,
    precio_referencia: Optional[Decimal] = None,
) -> dict:
    """Crea la meta. Un trigger agrega al creador como primer miembro activo."""
    fila = {
        "id_creador": id_creador,
        "nombre_meta": nombre_meta,
        "descripcion": descripcion,
        "tipo": tipo,
        "monto": monto,
        "fecha_fin": fecha_fin.isoformat(),
    }
    if fecha_inicio is not None:
        fila["fecha_inicio"] = fecha_inicio.isoformat()
    if precio_referencia is not None:
        fila["precio_referencia"] = str(precio_referencia)
    return primera_fila(
        obtener_cliente().table(TABLA_META).insert(fila).execute()
    )


def obtener_meta(id_meta: str) -> Optional[dict]:
    return primera_fila(obtener_cliente().table(TABLA_META).select("*").eq("id_meta", id_meta).limit(1).execute())


def listar_metas_de_usuario(id_usuario: str) -> list[dict]:
    respuesta = (
        obtener_cliente()
        .table(TABLA_MIEMBROS)
        .select("estado, hora_fecha_ingreso, meta(*)")
        .eq("id_usuario", id_usuario)
        .execute()
    )
    return respuesta.data


def listar_metas_activas() -> list[dict]:
    return obtener_cliente().table(TABLA_META).select("*").eq("estado", "activo").execute().data


def actualizar_estado_meta(id_meta: str, estado: str) -> Optional[dict]:
    return _actualizar_meta(id_meta, {"estado": estado})


def actualizar_saldo_meta(
    id_meta: str,
    saldo_lamports: Optional[int] = None,
    saldo_usdc: Optional[int] = None,
) -> Optional[dict]:
    """Ajuste directo de saldos (p. ej. tras un depósito). Los aportes usan pago_repo.acreditar_pago."""
    cambios = {}
    if saldo_lamports is not None:
        cambios["saldo_lamports"] = saldo_lamports
    if saldo_usdc is not None:
        cambios["saldo_usdc"] = saldo_usdc
    if not cambios:
        return obtener_meta(id_meta)
    return _actualizar_meta(id_meta, cambios)


def agregar_miembro(id_meta: str, id_usuario: str) -> dict:
    fila = {"id_meta": id_meta, "id_usuario": id_usuario}
    return primera_fila(
        obtener_cliente().table(TABLA_MIEMBROS).insert(fila).execute()
    )


def obtener_miembro(id_meta: str, id_usuario: str) -> Optional[dict]:
    respuesta = (
        obtener_cliente()
        .table(TABLA_MIEMBROS)
        .select("*")
        .eq("id_meta", id_meta)
        .eq("id_usuario", id_usuario)
        .limit(1)
        .execute()
    )
    return primera_fila(respuesta)


def listar_miembros_activos(id_meta: str) -> list[dict]:
    respuesta = (
        obtener_cliente()
        .table(TABLA_MIEMBROS)
        .select("*, usuario(nombre_usuario, wallet)")
        .eq("id_meta", id_meta)
        .eq("estado", "activo")
        .execute()
    )
    return respuesta.data


def actualizar_estado_miembro(id_meta: str, id_usuario: str, estado: str) -> Optional[dict]:
    cambios = {"estado": estado}
    if estado in ("salio", "expulsado"):
        cambios["hora_fecha_salida"] = datetime.now(timezone.utc).isoformat()
    respuesta = (
        obtener_cliente()
        .table(TABLA_MIEMBROS)
        .update(cambios)
        .eq("id_meta", id_meta)
        .eq("id_usuario", id_usuario)
        .execute()
    )
    return primera_fila(respuesta)


def registrar_salida_miembro(
    id_meta: str, id_usuario: str, id_extraccion_salida: str
) -> Optional[dict]:
    parametros = {
        "p_id_meta": id_meta,
        "p_id_usuario": id_usuario,
        "p_id_extraccion_salida": id_extraccion_salida,
    }
    return primera_fila(obtener_cliente().rpc("registrar_salida_miembro", parametros).execute())


def registrar_conversion_escudo(
    id_meta: str,
    tipo_evento: str,
    precio: Decimal,
    origen_precio: str,
    monto_entrada: int,
    monto_salida: int,
) -> dict:
    """Convierte todo el saldo de la meta (SOL_A_USDC o USDC_A_SOL) y lo audita, en una transacción."""
    parametros = {
        "p_id_meta": id_meta,
        "p_tipo_evento": tipo_evento,
        "p_precio": str(precio),
        "p_origen": origen_precio,
        "p_monto_entrada": monto_entrada,
        "p_monto_salida": monto_salida,
    }
    return primera_fila(obtener_cliente().rpc("registrar_conversion_escudo", parametros).execute())


def listar_auditoria_escudo(id_meta: str) -> list[dict]:
    respuesta = (
        obtener_cliente().table(TABLA_AUDITORIA).select("*").eq("id_meta", id_meta).order("timestamp_evento").execute()
    )
    return respuesta.data


def _actualizar_meta(id_meta: str, cambios: dict) -> Optional[dict]:
    return primera_fila(obtener_cliente().table(TABLA_META).update(cambios).eq("id_meta", id_meta).execute())
