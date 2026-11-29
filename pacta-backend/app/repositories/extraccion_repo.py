"""Acceso a extraccion, cuorum y deposito."""

from typing import Optional

from app.repositories.supabase_client import obtener_cliente, primera_fila

TABLA_EXTRACCION = "extraccion"
TABLA_CUORUM = "cuorum"
TABLA_DEPOSITO = "deposito"


def crear_extraccion(
    id_meta: str,
    id_solicitante: str,
    motivo: str,
    cuorum_necesario: int,
    total: int = 0,
    total_usdc: int = 0,
    comision_lamports: int = 0,
    comision_usdc: int = 0,
    descripcion: Optional[str] = None,
) -> dict:
    fila = {
        "id_meta": id_meta,
        "id_solicitante": id_solicitante,
        "motivo": motivo,
        "descripcion": descripcion,
        "cuorum_necesario": cuorum_necesario,
        "total": total,
        "total_usdc": total_usdc,
        "comision_lamports": comision_lamports,
        "comision_usdc": comision_usdc,
    }
    return primera_fila(
        obtener_cliente().table(TABLA_EXTRACCION).insert(fila).execute()
    )


def obtener_extraccion(id_extraccion: str) -> Optional[dict]:
    respuesta = (
        obtener_cliente().table(TABLA_EXTRACCION).select("*").eq("id_extraccion", id_extraccion).limit(1).execute()
    )
    return primera_fila(respuesta)


def listar_extracciones_meta(id_meta: str) -> list[dict]:
    return (
        obtener_cliente().table(TABLA_EXTRACCION).select("*").eq("id_meta", id_meta).order("creada_en").execute().data
    )


def listar_extracciones_por_estado(estado: str) -> list[dict]:
    return obtener_cliente().table(TABLA_EXTRACCION).select("*").eq("estado", estado).order("creada_en").execute().data


def actualizar_estado_extraccion(
    id_extraccion: str, estado: str, hash_transaccion: Optional[str] = None
) -> Optional[dict]:
    cambios = {"estado": estado}
    if hash_transaccion is not None:
        cambios["hash_transaccion"] = hash_transaccion
    respuesta = (
        obtener_cliente()
        .table(TABLA_EXTRACCION)
        .update(cambios)
        .eq("id_extraccion", id_extraccion)
        .execute()
    )
    return primera_fila(respuesta)


def registrar_voto(id_extraccion: str, id_usuario: str, voto: str, mensaje: str, firma: str) -> dict:
    """Guarda el voto (firma en cuorum.no_repudio, mensaje en cuorum.mensaje_firmado) y recalcula
    el cuórum en una transacción. La firma debe verificarse antes con SolanaAdapter.verificar_firma.
    Devuelve la extracción actualizada.
    """
    parametros = {
        "p_id_extraccion": id_extraccion,
        "p_id_usuario": id_usuario,
        "p_estado": voto,
        "p_mensaje": mensaje,
        "p_firma": firma,
    }
    return primera_fila(obtener_cliente().rpc("registrar_voto", parametros).execute())


def actualizar_cuorum_necesario(id_extraccion: str, cuorum_necesario: int) -> Optional[dict]:
    """Recalcula el cuórum requerido, p. ej. cuando un miembro sale del grupo (Art. 1.4)."""
    respuesta = (
        obtener_cliente()
        .table(TABLA_EXTRACCION)
        .update({"cuorum_necesario": cuorum_necesario})
        .eq("id_extraccion", id_extraccion)
        .execute()
    )
    return primera_fila(respuesta)


def listar_votos(id_extraccion: str) -> list[dict]:
    return (
        obtener_cliente()
        .table(TABLA_CUORUM)
        .select("*")
        .eq("id_extraccion", id_extraccion)
        .order("hora_fecha")
        .execute()
        .data
    )


def crear_deposito(id_extraccion: str, id_usuario: str, cuenta_destino: str, activo: str, monto: int) -> dict:
    fila = {
        "id_extraccion": id_extraccion,
        "id_usuario": id_usuario,
        "cuenta_destino": cuenta_destino,
        "activo": activo,
        "monto": monto,
    }
    return primera_fila(
        obtener_cliente().table(TABLA_DEPOSITO).insert(fila).execute()
    )


def crear_depositos(id_extraccion: str, depositos: list[dict]) -> list[dict]:
    respuesta = obtener_cliente().rpc(
        "crear_depositos",
        {"p_id_extraccion": id_extraccion, "p_depositos": depositos},
    ).execute()
    if not isinstance(respuesta.data, list) or any(
        not isinstance(fila, dict) for fila in respuesta.data
    ):
        raise RuntimeError("Respuesta inválida de Supabase al crear los depósitos.")
    return respuesta.data


def listar_depositos(id_extraccion: str, estado: Optional[str] = None) -> list[dict]:
    consulta = obtener_cliente().table(TABLA_DEPOSITO).select("*").eq("id_extraccion", id_extraccion)
    if estado is not None:
        consulta = consulta.eq("estado", estado)
    return consulta.execute().data


def marcar_deposito_procesando(id_deposito: str) -> Optional[dict]:
    """Toma el depósito solo si sigue 'pendiente'; devuelve None si otro proceso ya lo tomó."""
    respuesta = (
        obtener_cliente()
        .table(TABLA_DEPOSITO)
        .update({"estado": "procesando"})
        .eq("id_deposito", id_deposito)
        .eq("estado", "pendiente")
        .execute()
    )
    return primera_fila(respuesta)


def marcar_deposito_completado(id_deposito: str, hash_transaccion: str) -> Optional[dict]:
    parametros = {
        "p_id_deposito": id_deposito,
        "p_hash_transaccion": hash_transaccion,
    }
    return primera_fila(obtener_cliente().rpc("finalizar_deposito", parametros).execute())


def marcar_deposito_error(
    id_deposito: str, detalle: str, hash_transaccion: Optional[str] = None
) -> Optional[dict]:
    cambios = {"estado": "error", "detalle_error": detalle}
    if hash_transaccion is not None:
        cambios["hash_transaccion"] = hash_transaccion
    respuesta = (
        obtener_cliente()
        .table(TABLA_DEPOSITO)
        .update(cambios)
        .eq("id_deposito", id_deposito)
        .execute()
    )
    return primera_fila(respuesta)


def reabrir_deposito_fallido(id_deposito: str) -> Optional[dict]:
    respuesta = (
        obtener_cliente()
        .table(TABLA_DEPOSITO)
        .update({"estado": "pendiente", "detalle_error": None})
        .eq("id_deposito", id_deposito)
        .eq("estado", "error")
        .is_("hash_transaccion", "null")
        .execute()
    )
    return primera_fila(respuesta)
