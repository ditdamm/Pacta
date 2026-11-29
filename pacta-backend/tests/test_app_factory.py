import unittest

from app import create_app


class AppFactoryTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = self.app.test_client()

    def test_registers_all_api_blueprints(self):
        self.assertEqual(
            set(self.app.blueprints),
            {"auth", "metas", "pagos", "extracciones"},
        )

    def test_health_endpoint_returns_success(self):
        response = self.client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["ok"])
        self.assertIsNone(response.json["error"])

    def test_registers_meta_abandonment_and_governance_routes(self):
        reglas = {str(regla) for regla in self.app.url_map.iter_rules()}

        self.assertIn("/api/metas/<id_meta>/abandonar", reglas)
        self.assertIn("/api/extracciones", reglas)
        self.assertIn("/api/extracciones/<id_extraccion>/mensaje-voto", reglas)
        self.assertIn("/api/extracciones/<id_extraccion>/votar", reglas)
        self.assertIn("/api/extracciones/<id_extraccion>/reintentar", reglas)


if __name__ == "__main__":
    unittest.main()
