import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from app.services.escudo_service import EscudoService
from app.workers.escudo_worker import detener_worker, iniciar_worker


class EscudoServiceTests(unittest.TestCase):
    def test_converts_balance_when_price_reaches_ten_percent_drop(self):
        meta = {
            "id_meta": "meta-1",
            "activo_actual": "SOL",
            "saldo_lamports": 2_000_000_000,
            "precio_referencia": "100",
        }
        adapter = SimpleNamespace(
            obtener_precio_sol=lambda: SimpleNamespace(
                precio_usd=Decimal("90"), origen="pyth"
            ),
            simular_swap_sol_a_usdc=lambda _monto, _precio: 180_000_000,
        )
        with (
            patch(
                "app.services.escudo_service.meta_repo.listar_metas_activas",
                return_value=[meta],
            ),
            patch(
                "app.services.escudo_service.obtener_jupiter_adapter",
                return_value=adapter,
            ),
            patch(
                "app.services.escudo_service.meta_repo.registrar_conversion_escudo",
                return_value={"id_meta": "meta-1", "activo_actual": "USDC"},
            ) as registrar,
        ):
            resultado = EscudoService.proteger_metas_activas()

        self.assertEqual(resultado[0]["activo_actual"], "USDC")
        self.assertEqual(registrar.call_args.kwargs["monto_entrada"], 2_000_000_000)
        self.assertEqual(registrar.call_args.kwargs["monto_salida"], 180_000_000)
        self.assertEqual(registrar.call_args.kwargs["tipo_evento"], "SOL_A_USDC")

    def test_does_not_fetch_price_when_there_are_no_active_goals(self):
        with (
            patch(
                "app.services.escudo_service.meta_repo.listar_metas_activas",
                return_value=[],
            ),
            patch("app.services.escudo_service.obtener_jupiter_adapter") as adapter,
        ):
            self.assertEqual(EscudoService.proteger_metas_activas(), [])

        adapter.assert_not_called()


class EscudoWorkerTests(unittest.TestCase):
    def test_worker_checks_goals_every_thirty_seconds(self):
        scheduler = iniciar_worker()
        try:
            job = scheduler.get_job("escudo-sol-usdc")
            self.assertIsNotNone(job)
            self.assertEqual(job.trigger.interval.total_seconds(), 30)
        finally:
            detener_worker()


if __name__ == "__main__":
    unittest.main()
