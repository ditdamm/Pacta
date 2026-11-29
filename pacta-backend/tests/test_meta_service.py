import unittest
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from app.services.meta_service import MetaService


class MetaServiceTests(unittest.TestCase):
    def setUp(self):
        self.usuario = {
            "id_usuario": "usuario-1",
            "wallet_verificada_en": "ahora",
            "terminos_aceptados_en": "ahora",
        }
        self.datos = {
            "nombre_meta": "Viaje",
            "tipo": "personal",
            "monto": "1.25",
            "fecha_inicio": "2026-01-01T00:00:00Z",
            "fecha_fin": "2027-01-01T00:00:00Z",
        }

    def test_create_meta_converts_decimal_sol_to_lamports_and_saves_price(self):
        meta = {"id_meta": "meta-1"}
        with (
            patch("app.services.meta_service.usuario_repo.obtener_usuario", return_value=self.usuario),
            patch(
                "app.services.meta_service.obtener_jupiter_adapter",
                return_value=SimpleNamespace(
                    obtener_precio_sol=lambda: SimpleNamespace(precio_usd=Decimal("145.25"))
                ),
            ),
            patch("app.services.meta_service.meta_repo.crear_meta", return_value=meta) as crear,
        ):
            result = MetaService.crear_meta(self.datos, "usuario-1")

        self.assertEqual(result, meta)
        self.assertEqual(crear.call_args.kwargs["monto"], 1_250_000_000)
        self.assertEqual(crear.call_args.kwargs["precio_referencia"], Decimal("145.25"))
        self.assertIsInstance(crear.call_args.kwargs["fecha_inicio"], datetime)
        self.assertEqual(crear.call_args.kwargs["fecha_inicio"].tzinfo, timezone.utc)

    def test_rejects_amounts_with_more_than_nine_decimal_places(self):
        with (
            patch("app.services.meta_service.usuario_repo.obtener_usuario", return_value=self.usuario),
            patch("app.services.meta_service.obtener_jupiter_adapter") as quote,
        ):
            with self.assertRaisesRegex(ValueError, "9 decimales"):
                MetaService.crear_meta({**self.datos, "monto": "0.0000000001"}, "usuario-1")

        quote.assert_not_called()

    def test_blocks_joining_while_a_withdrawal_is_pending(self):
        usuario = {
            "id_usuario": "usuario-2",
            "wallet_verificada_en": "ahora",
            "terminos_aceptados_en": "ahora",
        }
        meta = {"tipo": "grupal", "estado": "activo"}
        with (
            patch(
                "app.services.meta_service.usuario_repo.obtener_usuario",
                return_value=usuario,
            ),
            patch(
                "app.services.meta_service.meta_repo.obtener_meta",
                return_value=meta,
            ),
            patch(
                "app.services.meta_service.meta_repo.obtener_miembro",
                return_value=None,
            ),
            patch(
                "app.services.meta_service.extraccion_repo.listar_extracciones_meta",
                return_value=[{"estado": "pendiente"}],
            ),
            patch("app.services.meta_service.meta_repo.agregar_miembro") as agregar,
        ):
            with self.assertRaisesRegex(ValueError, "extracción en curso"):
                MetaService.unirse_a_meta("meta-1", "usuario-2")

        agregar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
