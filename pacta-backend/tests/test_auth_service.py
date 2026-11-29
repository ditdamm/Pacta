import unittest
from types import SimpleNamespace
from unittest.mock import patch

from werkzeug.security import check_password_hash

from app.services.auth_service import AuthService


class AuthServiceTests(unittest.TestCase):
    def setUp(self):
        self.wallet = "wallet-solana-de-prueba"
        self.desafio = {
            "id_usuario": "usuario-1",
            "wallet": self.wallet,
            "nonce": "nonce-1",
        }
        self.adapter = SimpleNamespace(
            es_wallet_valida=lambda _wallet: True,
            mensaje_verificacion_wallet=lambda _id, _nonce: "mensaje firmado",
            verificar_firma=lambda _wallet, _mensaje, _firma: True,
        )

    def test_registration_requires_terms_acceptance(self):
        with self.assertRaisesRegex(ValueError, "aceptar las Bases"):
            AuthService.registrar_usuario(
                "ana",
                "contraseña-segura",
                self.wallet,
                "usuario-1",
                "nonce-1",
                "firma",
                False,
            )

    def test_registration_consumes_matching_challenge_and_never_returns_password(self):
        usuario_guardado = {
            "id_usuario": "usuario-1",
            "nombre_usuario": "ana",
            "wallet": self.wallet,
            "contraseña": "hash",
            "wallet_verificada_en": "ahora",
            "terminos_aceptados_en": "ahora",
        }
        with (
            patch("app.services.auth_service.obtener_solana_adapter", return_value=self.adapter),
            patch("app.services.auth_service.usuario_repo.obtener_usuario_por_wallet", return_value=None),
            patch("app.services.auth_service.usuario_repo.obtener_usuario_por_nombre", return_value=None),
            patch("app.services.auth_service.usuario_repo.obtener_desafio_wallet", return_value=self.desafio),
            patch(
                "app.services.auth_service.usuario_repo.consumir_desafio_wallet",
                return_value=self.desafio,
            ) as consumir,
            patch(
                "app.services.auth_service.usuario_repo.crear_usuario",
                return_value=usuario_guardado,
            ) as crear,
        ):
            usuario = AuthService.registrar_usuario(
                "ana",
                "contraseña-segura",
                self.wallet,
                "usuario-1",
                "nonce-1",
                "firma",
                True,
            )

        self.assertNotIn("contraseña", usuario)
        self.assertEqual(crear.call_args.kwargs["id_usuario"], "usuario-1")
        self.assertTrue(
            check_password_hash(
                crear.call_args.kwargs["contraseña_hash"],
                "contraseña-segura",
            )
        )
        consumir.assert_called_once_with("nonce-1")


if __name__ == "__main__":
    unittest.main()
