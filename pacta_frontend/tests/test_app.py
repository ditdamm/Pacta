import sys
import unittest
from pathlib import Path
from unittest.mock import patch


FRONTEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FRONTEND_ROOT))

import app as frontend


class FrontendApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        frontend.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        self.client = frontend.app.test_client()

    def test_login_proxies_backend_and_stores_only_public_identity(self):
        backend_response = {
            "ok": True,
            "data": {
                "id_usuario": "user-1",
                "nombre_usuario": "PactaUser",
                "wallet": "wallet-public",
                "contraseña": "must-not-be-saved",
            },
            "error": None,
        }

        with patch.object(
            frontend, "_backend_request", return_value=(backend_response, 200)
        ) as backend:
            response = self.client.post(
                "/auth/login",
                json={"wallet": "wallet-public", "contraseña": "password"},
            )

        self.assertEqual(response.status_code, 200)
        backend.assert_called_once_with(
            "/api/auth/login",
            "POST",
            {"wallet": "wallet-public", "contraseña": "password"},
        )
        with self.client.session_transaction() as browser_session:
            self.assertEqual(
                browser_session["usuario"],
                {
                    "id_usuario": "user-1",
                    "nombre_usuario": "PactaUser",
                    "wallet": "wallet-public",
                },
            )
            self.assertNotIn("contraseña", browser_session["usuario"])

    def test_user_metas_are_converted_from_lamports_for_ui(self):
        backend_response = {
            "ok": True,
            "data": [
                {
                    "estado": "activo",
                    "hora_fecha_ingreso": "2026-11-29T00:00:00+00:00",
                    "meta": {
                        "id_meta": "goal-1",
                        "nombre_meta": "Fondo",
                        "tipo": "grupal",
                        "monto": 2_500_000_000,
                        "abonado": 750_000_000,
                        "estado": "activo",
                        "fecha_fin": "2027-01-01T00:00:00+00:00",
                    },
                }
            ],
            "error": None,
        }
        with self.client.session_transaction() as browser_session:
            browser_session["usuario"] = {
                "id_usuario": "user-1",
                "nombre_usuario": "PactaUser",
                "wallet": "wallet-public",
            }

        with patch.object(frontend, "_backend_request", return_value=(backend_response, 200)):
            response = self.client.get("/cliente/mis-metas")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Fondo", response.data)
        self.assertIn(b"SOL 0.75", response.data)
        self.assertIn(b"SOL 2.5", response.data)

    def test_create_goal_sends_backend_contract_and_creator_from_session(self):
        with self.client.session_transaction() as browser_session:
            browser_session["usuario"] = {
                "id_usuario": "user-1",
                "nombre_usuario": "PactaUser",
                "wallet": "wallet-public",
            }

        with patch.object(
            frontend,
            "_backend_request",
            return_value=({"ok": True, "data": {"id_meta": "goal-1"}}, 201),
        ) as backend:
            response = self.client.post(
                "/cliente/nueva-meta",
                data={
                    "titulo": "Viaje",
                    "descripcion": "Ahorro grupal",
                    "tipo": "Compartida",
                    "objetivo": "1.25",
                    "fecha_fin": "2027-01-01",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/cliente/mis-metas"))
        backend.assert_called_once_with(
            "/api/metas",
            "POST",
            {
                "id_creador": "user-1",
                "nombre_meta": "Viaje",
                "descripcion": "Ahorro grupal",
                "tipo": "grupal",
                "monto": "1.25",
                "fecha_fin": "2027-01-01",
            },
        )

    def test_payment_forwards_transaction_signature_and_session_user(self):
        with self.client.session_transaction() as browser_session:
            browser_session["usuario"] = {
                "id_usuario": "user-1",
                "nombre_usuario": "PactaUser",
                "wallet": "wallet-public",
            }

        with patch.object(
            frontend,
            "_backend_request",
            return_value=({"ok": True, "data": {}}, 201),
        ) as backend:
            response = self.client.post(
                "/cliente/meta/goal-1/depositar",
                data={"hash_transaccion": "signature-1"},
            )

        self.assertEqual(response.status_code, 302)
        backend.assert_called_once_with(
            "/api/pagos/registrar",
            "POST",
            {
                "id_meta": "goal-1",
                "id_usuario": "user-1",
                "hash_transaccion": "signature-1",
            },
        )

    def test_goal_detail_shows_demo_warning_in_mock_chain_mode(self):
        goal_response = {
            "ok": True,
            "data": [
                {
                    "meta": {
                        "id_meta": "goal-1",
                        "nombre_meta": "Fondo",
                        "tipo": "personal",
                        "monto": 1_000_000_000,
                        "abonado": 0,
                        "estado": "activo",
                        "fecha_fin": "2027-01-01",
                    }
                }
            ],
        }
        treasury_response = {
            "ok": True,
            "data": {"wallet": "mock-treasury", "modo_demo": True},
        }
        with self.client.session_transaction() as browser_session:
            browser_session["usuario"] = {
                "id_usuario": "user-1",
                "nombre_usuario": "PactaUser",
                "wallet": "wallet-public",
            }

        with patch.object(
            frontend,
            "_backend_request",
            side_effect=[(goal_response, 200), (treasury_response, 200)],
        ):
            response = self.client.get("/cliente/meta/goal-1")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"El backend est\xc3\xa1 en modo demo", response.data)
        self.assertNotIn(b"mock-treasury", response.data)

    def test_private_pages_require_a_frontend_session(self):
        response = self.client.get("/cliente/mis-metas")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/"))


if __name__ == "__main__":
    unittest.main()
