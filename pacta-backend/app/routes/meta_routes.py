"""Rutas HTTP de metas."""
import logging

from flask import Blueprint, jsonify, request

from app.adapters.solana_adapter import SolanaError
from app.services.gobernanza_service import (
    GobernanzaService,
    TransferenciaExtraccionError,
)
from app.services.meta_service import MetaService

meta_bp = Blueprint("metas", __name__, url_prefix="/api/metas")
logger = logging.getLogger(__name__)


@meta_bp.post("")
def crear_meta():
    datos = request.get_json(silent=True)
    campos = ("id_creador", "nombre_meta", "tipo", "monto", "fecha_fin")
    if not isinstance(datos, dict) or any(campo not in datos for campo in campos):
        return jsonify(
            {"ok": False, "data": None, "error": "Faltan datos obligatorios de la meta."}
        ), 400
    try:
        meta = MetaService.crear_meta(datos, datos["id_creador"])
    except ValueError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 400
    return jsonify({"ok": True, "data": meta, "error": None}), 201


@meta_bp.post("/<id_meta>/unirse")
def unirse_a_meta(id_meta: str):
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or not datos.get("id_usuario"):
        return jsonify(
            {"ok": False, "data": None, "error": "Se requiere id_usuario."}
        ), 400
    try:
        miembro = MetaService.unirse_a_meta(id_meta, datos["id_usuario"])
    except ValueError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 400
    return jsonify({"ok": True, "data": miembro, "error": None}), 201


@meta_bp.get("/usuario/<id_usuario>")
def listar_metas_de_usuario(id_usuario: str):
    try:
        metas = MetaService.obtener_metas_de_usuario(id_usuario)
    except ValueError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 404
    return jsonify({"ok": True, "data": metas, "error": None}), 200


@meta_bp.post("/<id_meta>/abandonar")
def abandonar_meta(id_meta: str):
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or not datos.get("id_usuario"):
        return jsonify(
            {"ok": False, "data": None, "error": "Se requiere id_usuario."}
        ), 400
    try:
        resultado = GobernanzaService.abandonar_meta(id_meta, datos["id_usuario"])
    except ValueError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 400
    except SolanaError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 422
    except TransferenciaExtraccionError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 502
    except Exception:
        logger.exception("No se pudo procesar el abandono de la meta.")
        return jsonify(
            {
                "ok": False,
                "data": None,
                "error": "No se pudo procesar el abandono de la meta.",
            }
        ), 500
    return jsonify({"ok": True, "data": resultado, "error": None}), 200
