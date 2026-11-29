"""Rutas HTTP de extracciones y votaciones."""

import logging

from flask import Blueprint, jsonify, request

from app.adapters.solana_adapter import SolanaError
from app.services.gobernanza_service import (
    GobernanzaService,
    TransferenciaExtraccionError,
)

logger = logging.getLogger(__name__)
extraccion_bp = Blueprint("extracciones", __name__, url_prefix="/api/extracciones")


@extraccion_bp.post("")
def crear_extraccion():
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or any(
        not datos.get(campo) for campo in ("id_meta", "id_solicitante", "motivo")
    ):
        return _respuesta_error("Faltan datos obligatorios de la extracción.", 400)
    try:
        resultado = GobernanzaService.crear_extraccion(datos)
    except ValueError as error:
        return _respuesta_error(str(error), 400)
    except Exception:
        logger.exception("No se pudo crear la solicitud de extracción.")
        return _respuesta_error("No se pudo crear la extracción.", 500)
    return jsonify({"ok": True, "data": resultado, "error": None}), 201


@extraccion_bp.get("/<id_extraccion>/mensaje-voto")
def crear_mensaje_voto(id_extraccion: str):
    id_usuario = request.args.get("id_usuario")
    voto = request.args.get("voto")
    if not id_usuario or not voto:
        return _respuesta_error("Se requieren id_usuario y voto.", 400)
    try:
        mensaje = GobernanzaService.crear_mensaje_voto(id_extraccion, id_usuario, voto)
    except ValueError as error:
        return _respuesta_error(str(error), 400)
    except Exception:
        logger.exception("No se pudo crear el mensaje firmado del voto.")
        return _respuesta_error("No se pudo crear el mensaje del voto.", 500)
    return jsonify({"ok": True, "data": mensaje, "error": None}), 200


@extraccion_bp.post("/<id_extraccion>/votar")
def votar(id_extraccion: str):
    datos = request.get_json(silent=True)
    campos = ("id_usuario", "voto", "fecha_iso", "firma")
    if not isinstance(datos, dict) or any(not datos.get(campo) for campo in campos):
        return _respuesta_error("Faltan datos obligatorios del voto.", 400)
    try:
        resultado = GobernanzaService.votar(
            id_extraccion=id_extraccion,
            id_usuario=datos["id_usuario"],
            voto=datos["voto"],
            fecha_iso=datos["fecha_iso"],
            firma=datos["firma"],
        )
    except ValueError as error:
        return _respuesta_error(str(error), 400)
    except SolanaError as error:
        return _respuesta_error(str(error), 422)
    except TransferenciaExtraccionError as error:
        return _respuesta_error(str(error), 502)
    except Exception:
        logger.exception("No se pudo registrar el voto o ejecutar la extracción.")
        return _respuesta_error("No se pudo procesar el voto.", 500)
    return jsonify({"ok": True, "data": resultado, "error": None}), 200


@extraccion_bp.post("/<id_extraccion>/reintentar")
def reintentar_extraccion(id_extraccion: str):
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or not datos.get("id_usuario"):
        return _respuesta_error("Se requiere id_usuario.", 400)
    try:
        resultado = GobernanzaService.reintentar_extraccion(
            id_extraccion, datos["id_usuario"]
        )
    except ValueError as error:
        return _respuesta_error(str(error), 400)
    except SolanaError as error:
        return _respuesta_error(str(error), 422)
    except TransferenciaExtraccionError as error:
        return _respuesta_error(str(error), 502)
    except Exception:
        logger.exception("No se pudo reintentar la extracción.")
        return _respuesta_error("No se pudo reintentar la extracción.", 500)
    return jsonify({"ok": True, "data": resultado, "error": None}), 200


def _respuesta_error(mensaje: str, estado: int):
    return jsonify({"ok": False, "data": None, "error": mensaje}), estado
