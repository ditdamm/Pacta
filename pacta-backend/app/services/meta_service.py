"""Servicio de metas."""

from datetime import datetime, timezone

from app.adapters.jupiter_adapter import obtener_jupiter_adapter
from app.repositories import extraccion_repo, meta_repo, usuario_repo
from app.repositories._supabase import exigir_texto, validar_monto

LAMPORTS_POR_SOL = 1_000_000_000


class MetaService:
    @staticmethod
    def crear_meta(datos: dict, id_creador: str) -> dict:
        creador = usuario_repo.obtener_usuario(id_creador)
        if not creador or not creador.get("wallet_verificada_en"):
            raise ValueError("El usuario debe tener una wallet verificada para crear metas.")
        if not creador.get("terminos_aceptados_en"):
            raise ValueError("El usuario debe aceptar las Bases y Condiciones.")

        nombre_meta = exigir_texto(datos.get("nombre_meta"), "nombre_meta")
        tipo = exigir_texto(datos.get("tipo"), "tipo")
        if tipo not in {"personal", "grupal"}:
            raise ValueError("El tipo de meta debe ser personal o grupal.")

        cantidad_sol = validar_monto(datos.get("monto"), "monto")
        lamports_decimal = cantidad_sol * LAMPORTS_POR_SOL
        if lamports_decimal != lamports_decimal.to_integral_value():
            raise ValueError("El monto admite como máximo 9 decimales de SOL.")
        monto_lamports = int(lamports_decimal)

        fecha_inicio = _fecha_utc(datos.get("fecha_inicio"), "fecha_inicio", opcional=True)
        fecha_fin = _fecha_utc(datos.get("fecha_fin"), "fecha_fin")
        if fecha_fin <= (fecha_inicio or datetime.now(timezone.utc)):
            raise ValueError("fecha_fin debe ser posterior a fecha_inicio.")

        cotizacion = obtener_jupiter_adapter().obtener_precio_sol()
        return meta_repo.crear_meta(
            id_creador=id_creador,
            nombre_meta=nombre_meta,
            tipo=tipo,
            monto=monto_lamports,
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            descripcion=datos.get("descripcion"),
            precio_referencia=cotizacion.precio_usd,
        )

    @staticmethod
    def unirse_a_meta(id_meta: str, id_usuario: str) -> dict:
        usuario = usuario_repo.obtener_usuario(id_usuario)
        if not usuario or not usuario.get("wallet_verificada_en"):
            raise ValueError("El usuario debe tener una wallet verificada para unirse.")
        if not usuario.get("terminos_aceptados_en"):
            raise ValueError("El usuario debe aceptar las Bases y Condiciones.")

        meta = meta_repo.obtener_meta(id_meta)
        if not meta:
            raise ValueError("La meta no existe.")
        if meta["tipo"] != "grupal":
            raise ValueError("Solo se puede unir a una meta grupal.")
        if meta["estado"] != "activo":
            raise ValueError("La meta no está activa.")
        if meta_repo.obtener_miembro(id_meta, id_usuario):
            raise ValueError("El usuario ya tiene un registro de pertenencia en esta meta.")
        if any(
            extraccion.get("estado") in {"pendiente", "aprobada"}
            for extraccion in extraccion_repo.listar_extracciones_meta(id_meta)
        ):
            raise ValueError(
                "No se puede unir a una meta mientras haya una extracción en curso."
            )
        return meta_repo.agregar_miembro(id_meta, id_usuario)

    @staticmethod
    def obtener_metas_de_usuario(id_usuario: str) -> list[dict]:
        if not usuario_repo.obtener_usuario(id_usuario):
            raise ValueError("El usuario no existe.")
        return meta_repo.listar_metas_de_usuario(id_usuario)


def _fecha_utc(valor, nombre: str, opcional: bool = False):
    if valor is None and opcional:
        return None
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"{nombre} es obligatoria y debe ser una fecha ISO-8601.")
    try:
        fecha = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{nombre} debe ser una fecha ISO-8601 válida.") from error
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha.astimezone(timezone.utc)
