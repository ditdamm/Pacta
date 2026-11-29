import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from app.services.pago_service import PagoService


class PagoServiceTests(unittest.TestCase):
    def test_credits_only_verified_on_chain_amount(self):
        usuario = {"wallet": "wallet-1", "wallet_verificada_en": "ahora"}
        miembro = {"estado": "activo"}
        meta = {"estado": "activo"}
        transferencia = SimpleNamespace(lamports=250_000_000)
        pago = {"id_pago": "pago-1", "monto": 250_000_000, "estado": "procesando"}
        meta_actualizada = {"id_meta": "meta-1", "abonado": 250_000_000}
        with (
            patch("app.services.pago_service.pago_repo.existe_hash", return_value=False),
            patch("app.services.pago_service.usuario_repo.obtener_usuario", return_value=usuario),
            patch("app.services.pago_service.meta_repo.obtener_miembro", return_value=miembro),
            patch("app.services.pago_service.meta_repo.obtener_meta", return_value=meta),
            patch(
                "app.services.pago_service.obtener_jupiter_adapter",
                return_value=SimpleNamespace(
                    obtener_precio_sol=lambda: SimpleNamespace(precio_usd=Decimal("100")),
                    simular_swap_sol_a_usdc=lambda _monto, _precio: 25_000_000,
                ),
            ),
            patch(
                "app.services.pago_service.obtener_solana_adapter",
                return_value=SimpleNamespace(
                    verificar_transferencia_sol=lambda **_kwargs: transferencia
                ),
            ) as adapter,
            patch("app.services.pago_service.pago_repo.guardar_pago", return_value=pago) as guardar,
            patch(
                "app.services.pago_service.pago_repo.acreditar_pago",
                return_value=meta_actualizada,
            ) as acreditar,
        ):
            result = PagoService.registrar_pago("meta-1", "usuario-1", "hash-1")

        self.assertEqual(result, {"pago": pago, "meta": meta_actualizada})
        self.assertEqual(guardar.call_args.kwargs["monto"], transferencia.lamports)
        self.assertEqual(acreditar.call_args.kwargs["monto_verificado"], transferencia.lamports)
        self.assertEqual(acreditar.call_args.kwargs["monto_usdc"], 25_000_000)
        adapter.assert_called_once()

    def test_duplicate_hash_is_rejected_before_solana_verification(self):
        with (
            patch("app.services.pago_service.pago_repo.existe_hash", return_value=True),
            patch("app.services.pago_service.obtener_solana_adapter") as adapter,
        ):
            with self.assertRaisesRegex(ValueError, "ya fue registrado"):
                PagoService.registrar_pago("meta-1", "usuario-1", "hash-1")

        adapter.assert_not_called()


if __name__ == "__main__":
    unittest.main()
