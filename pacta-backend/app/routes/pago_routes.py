"""Rutas HTTP de pagos."""
from flask import Blueprint, jsonify, request

from app.adapters.jupiter_adapter import PrecioNoDisponibleError
from app.adapters.solana_adapter import (
    MockSolanaAdapter,
    SolanaError,
    obtener_solana_adapter,
)
from app.services.pago_service import PagoNoProcesadoError, PagoService

pago_bp = Blueprint("pagos", __name__, url_prefix="/api/pagos")


@pago_bp.get("/cuenta-maestra")
def obtener_cuenta_maestra():
    try:
        adaptador = obtener_solana_adapter()
        wallet = adaptador.direccion_cuenta_maestra()
    except SolanaError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 503
    return jsonify(
        {
            "ok": True,
            "data": {
                "wallet": wallet,
                "modo_demo": isinstance(adaptador, MockSolanaAdapter),
            },
            "error": None,
        }
    ), 200


@pago_bp.post("/registrar")
def registrar_pago():
    datos = request.get_json(silent=True)
    campos = ("id_meta", "id_usuario", "hash_transaccion")
    if not isinstance(datos, dict) or any(not datos.get(campo) for campo in campos):
        return jsonify(
            {"ok": False, "data": None, "error": "Faltan datos obligatorios del pago."}
        ), 400
    try:
        resultado = PagoService.registrar_pago(**{campo: datos[campo] for campo in campos})
    except ValueError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 400
    except SolanaError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 422
    except PrecioNoDisponibleError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 503
    except PagoNoProcesadoError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 502
    return jsonify({"ok": True, "data": resultado, "error": None}), 201
