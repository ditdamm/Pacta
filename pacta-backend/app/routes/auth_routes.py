"""Rutas HTTP de autenticacion."""
from flask import Blueprint, jsonify, request

from app.services.auth_service import AuthService

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.post("/desafio-wallet")
def crear_desafio_wallet():
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or not datos.get("wallet"):
        return jsonify({"ok": False, "data": None, "error": "Se requiere wallet."}), 400
    try:
        desafio = AuthService.crear_desafio_wallet(datos["wallet"])
    except ValueError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 400
    return jsonify({"ok": True, "data": desafio, "error": None}), 200


@auth_bp.post("/registro")
def registrar_usuario():
    datos = request.get_json(silent=True)
    campos = (
        "nombre_usuario",
        "contraseña",
        "wallet",
        "id_usuario",
        "nonce",
        "firma_wallet",
        "acepto_terminos",
    )
    if not isinstance(datos, dict) or any(campo not in datos for campo in campos):
        return jsonify(
            {"ok": False, "data": None, "error": "Faltan campos obligatorios de registro."}
        ), 400
    try:
        usuario = AuthService.registrar_usuario(**{campo: datos[campo] for campo in campos})
    except ValueError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 400
    return jsonify({"ok": True, "data": usuario, "error": None}), 201


@auth_bp.post("/login")
def login_usuario():
    datos = request.get_json(silent=True)
    if (
        not isinstance(datos, dict)
        or not datos.get("wallet")
        or not datos.get("contraseña")
    ):
        return jsonify(
            {"ok": False, "data": None, "error": "Wallet y contraseña son obligatorias."}
        ), 400
    try:
        usuario = AuthService.login_usuario(datos["wallet"], datos["contraseña"])
    except ValueError as error:
        return jsonify({"ok": False, "data": None, "error": str(error)}), 401
    return jsonify({"ok": True, "data": usuario, "error": None}), 200
