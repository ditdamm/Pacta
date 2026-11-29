import unittest
from unittest.mock import patch

from app import create_app
from app.adapters.solana_adapter import MockSolanaAdapter


class PagoRoutesTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app().test_client()

    def test_treasury_endpoint_returns_public_address_and_demo_mode(self):
        adapter = MockSolanaAdapter()

        with patch(
            "app.routes.pago_routes.obtener_solana_adapter", return_value=adapter
        ):
            response = self.client.get("/api/pagos/cuenta-maestra")

        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["data"]["wallet"], adapter.direccion_cuenta_maestra())
        self.assertTrue(body["data"]["modo_demo"])


if __name__ == "__main__":
    unittest.main()
