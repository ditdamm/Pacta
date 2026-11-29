"""Servicio de autenticacion."""

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from app.adapters.solana_adapter import obtener_solana_adapter
from app.repositories import usuario_repo
from app.repositories._supabase import exigir_texto


class AuthService:
    DURACION_DESAFIO = timedelta(minutes=5)

    @staticmethod
    def crear_desafio_wallet(wallet: str) -> dict:
        wallet = exigir_texto(wallet, "wallet")
        solana = obtener_solana_adapter()
        if not solana.es_wallet_valida(wallet):
            raise ValueError("La wallet no es una dirección válida de Solana.")

        id_usuario = str(uuid.uuid4())
        nonce = secrets.token_urlsafe(32)
        expira_en = datetime.now(timezone.utc) + AuthService.DURACION_DESAFIO
        desafio = usuario_repo.crear_desafio_wallet(
            id_usuario=id_usuario,
            wallet=wallet,
            nonce=nonce,
            expira_en=expira_en.isoformat(),
        )
        if desafio is None:
            raise RuntimeError("Supabase no devolvió el desafío de wallet creado.")
        return {
            "id_usuario": id_usuario,
            "wallet": wallet,
            "nonce": nonce,
            "mensaje": solana.mensaje_verificacion_wallet(id_usuario, nonce),
            "expira_en": expira_en.isoformat(),
        }

    @staticmethod
    def registrar_usuario(
        nombre_usuario: str,
        contraseña: str,
        wallet: str,
        id_usuario: str,
        nonce: str,
        firma_wallet: str,
        acepto_terminos: bool,
    ) -> dict:
        nombre_usuario = exigir_texto(nombre_usuario, "nombre_usuario")
        contraseña = exigir_texto(contraseña, "contraseña")
        wallet = exigir_texto(wallet, "wallet")
        id_usuario = exigir_texto(id_usuario, "id_usuario")
        nonce = exigir_texto(nonce, "nonce")
        firma_wallet = exigir_texto(firma_wallet, "firma_wallet")
        if len(contraseña) < 8:
            raise ValueError("La contraseña debe tener al menos 8 caracteres.")
        if acepto_terminos is not True:
            raise ValueError("Debes aceptar las Bases y Condiciones para registrarte.")

        solana = obtener_solana_adapter()
        if not solana.es_wallet_valida(wallet):
            raise ValueError("La wallet no es una dirección válida de Solana.")
        if usuario_repo.obtener_usuario_por_wallet(wallet):
            raise ValueError("Esta wallet ya se encuentra registrada.")
        if usuario_repo.obtener_usuario_por_nombre(nombre_usuario):
            raise ValueError("Ese nombre de usuario ya se encuentra registrado.")

        desafio = usuario_repo.obtener_desafio_wallet(nonce)
        if (
            desafio is None
            or desafio["id_usuario"] != id_usuario
            or desafio["wallet"] != wallet
        ):
            raise ValueError("El desafío de wallet es inválido, vencido o ya fue utilizado.")

        mensaje = solana.mensaje_verificacion_wallet(id_usuario, nonce)
        if not solana.verificar_firma(wallet, mensaje, firma_wallet):
            raise ValueError("La firma no acredita la propiedad de la wallet.")
        if usuario_repo.consumir_desafio_wallet(nonce) is None:
            raise ValueError("El desafío de wallet venció o ya fue utilizado.")

        ahora = datetime.now(timezone.utc).isoformat()
        usuario = usuario_repo.crear_usuario(
            nombre_usuario=nombre_usuario,
            contraseña_hash=generate_password_hash(contraseña),
            wallet=wallet,
            id_usuario=id_usuario,
            wallet_verificada_en=ahora,
            terminos_aceptados_en=ahora,
        )
        if usuario is None:
            raise RuntimeError("Supabase no devolvió el usuario recién creado.")
        return _usuario_publico(usuario)

    @staticmethod
    def login_usuario(wallet: str, contraseña: str) -> dict:
        wallet = exigir_texto(wallet, "wallet")
        contraseña = exigir_texto(contraseña, "contraseña")
        usuario = usuario_repo.obtener_usuario_por_wallet(wallet)
        if (
            usuario is None
            or not usuario.get("wallet_verificada_en")
            or not usuario.get("terminos_aceptados_en")
            or not check_password_hash(usuario["contraseña"], contraseña)
        ):
            raise ValueError("Credenciales inválidas o wallet no verificada.")
        return _usuario_publico(usuario)


def _usuario_publico(usuario: dict) -> dict:
    return {clave: valor for clave, valor in usuario.items() if clave != "contraseña"}
