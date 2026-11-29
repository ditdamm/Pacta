import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from app.services.gobernanza_service import GobernanzaService, _distribuir


class GobernanzaServiceTests(unittest.TestCase):
    def test_distribution_is_proportional_and_conserves_integer_units(self):
        resultado = _distribuir(101, {"usuario-1": 1, "usuario-2": 2})

        self.assertEqual(resultado, {"usuario-1": 34, "usuario-2": 67})
        self.assertEqual(sum(resultado.values()), 101)

    def test_last_member_leaves_with_full_balance_and_no_commission(self):
        meta = {
            "id_meta": "meta-1",
            "estado": "activo",
            "tipo": "grupal",
            "activo_actual": "SOL",
            "saldo_lamports": 1_000,
            "saldo_usdc": 0,
        }
        miembro = {
            "id_usuario": "usuario-1",
            "usuario": {"wallet": "wallet-1"},
        }
        extraccion = {"id_extraccion": "extraccion-1"}
        with (
            patch("app.services.gobernanza_service.meta_repo.obtener_meta", return_value=meta),
            patch(
                "app.services.gobernanza_service.meta_repo.obtener_miembro",
                return_value={"estado": "activo"},
            ),
            patch(
                "app.services.gobernanza_service.meta_repo.listar_miembros_activos",
                return_value=[miembro],
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.listar_extracciones_meta",
                return_value=[],
            ),
            patch(
                "app.services.gobernanza_service.usuario_repo.obtener_usuario",
                return_value={"wallet": "wallet-1", "wallet_verificada_en": "ahora"},
            ),
            patch(
                "app.services.gobernanza_service.pago_repo.listar_pagos_meta",
                return_value=[
                    {"id_usuario": "usuario-1", "monto": 1_000, "estado": "completada"}
                ],
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.crear_extraccion",
                return_value=extraccion,
            ) as crear,
            patch(
                "app.services.gobernanza_service.extraccion_repo.actualizar_estado_extraccion",
                return_value={**extraccion, "estado": "aprobada"},
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.crear_depositos",
                return_value=[{"id_deposito": "deposito-1"}],
            ) as crear_depositos,
            patch(
                "app.services.gobernanza_service.meta_repo.registrar_salida_miembro",
                return_value={"id_extracciones_aprobadas": []},
            ),
            patch.object(
                GobernanzaService,
                "ejecutar_extraccion",
                return_value={**extraccion, "estado": "ejecutada"},
            ),
        ):
            resultado = GobernanzaService.abandonar_meta("meta-1", "usuario-1")

        self.assertEqual(resultado["estado"], "ejecutada")
        self.assertEqual(crear.call_args.kwargs["comision_lamports"], 0)
        self.assertEqual(crear.call_args.kwargs["total"], 1_000)
        self.assertEqual(crear_depositos.call_args.args[1][0]["monto"], 1_000)

    def test_other_members_receive_equal_share_of_five_percent_fee(self):
        meta = {
            "id_meta": "meta-1",
            "estado": "activo",
            "tipo": "grupal",
            "activo_actual": "SOL",
            "saldo_lamports": 2_000,
            "saldo_usdc": 0,
        }
        miembros = [
            {"id_usuario": "usuario-1", "usuario": {"wallet": "wallet-1"}},
            {"id_usuario": "usuario-2", "usuario": {"wallet": "wallet-2"}},
        ]
        with (
            patch("app.services.gobernanza_service.meta_repo.obtener_meta", return_value=meta),
            patch(
                "app.services.gobernanza_service.meta_repo.obtener_miembro",
                return_value={"estado": "activo"},
            ),
            patch(
                "app.services.gobernanza_service.meta_repo.listar_miembros_activos",
                return_value=miembros,
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.listar_extracciones_meta",
                return_value=[],
            ),
            patch(
                "app.services.gobernanza_service.usuario_repo.obtener_usuario",
                return_value={"wallet": "wallet-1", "wallet_verificada_en": "ahora"},
            ),
            patch(
                "app.services.gobernanza_service.pago_repo.listar_pagos_meta",
                return_value=[
                    {"id_usuario": "usuario-1", "monto": 1_000, "estado": "completada"},
                    {"id_usuario": "usuario-2", "monto": 1_000, "estado": "completada"},
                ],
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.crear_extraccion",
                return_value={"id_extraccion": "extraccion-1"},
            ) as crear,
            patch(
                "app.services.gobernanza_service.extraccion_repo.actualizar_estado_extraccion",
                return_value={"id_extraccion": "extraccion-1", "estado": "aprobada"},
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.crear_depositos",
                return_value=[],
            ) as crear_depositos,
            patch(
                "app.services.gobernanza_service.meta_repo.registrar_salida_miembro",
                return_value={"id_extracciones_aprobadas": []},
            ),
            patch.object(
                GobernanzaService,
                "ejecutar_extraccion",
                return_value={"id_extraccion": "extraccion-1", "estado": "ejecutada"},
            ),
        ):
            GobernanzaService.abandonar_meta("meta-1", "usuario-1")

        self.assertEqual(crear.call_args.kwargs["comision_lamports"], 50)
        montos = {
            deposito["id_usuario"]: deposito["monto"]
            for deposito in crear_depositos.call_args.args[1]
        }
        self.assertEqual(montos, {"usuario-1": 950, "usuario-2": 50})

    def test_usdc_exit_fee_uses_historical_value_of_completed_contributions(self):
        meta = {
            "id_meta": "meta-1",
            "estado": "activo",
            "tipo": "grupal",
            "activo_actual": "USDC",
            "saldo_lamports": 0,
            "saldo_usdc": 200_000_000,
        }
        miembros = [
            {"id_usuario": "usuario-1", "usuario": {"wallet": "wallet-1"}},
            {"id_usuario": "usuario-2", "usuario": {"wallet": "wallet-2"}},
        ]
        pagos = [
            {
                "id_usuario": "usuario-1",
                "monto": 1_000_000_000,
                "precio_sol_aporte": "100",
                "estado": "completada",
            },
            {
                "id_usuario": "usuario-2",
                "monto": 1_000_000_000,
                "precio_sol_aporte": "100",
                "estado": "completada",
            },
        ]
        with (
            patch("app.services.gobernanza_service.meta_repo.obtener_meta", return_value=meta),
            patch(
                "app.services.gobernanza_service.meta_repo.obtener_miembro",
                return_value={"estado": "activo"},
            ),
            patch(
                "app.services.gobernanza_service.meta_repo.listar_miembros_activos",
                return_value=miembros,
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.listar_extracciones_meta",
                return_value=[],
            ),
            patch(
                "app.services.gobernanza_service.usuario_repo.obtener_usuario",
                return_value={"wallet": "wallet-1", "wallet_verificada_en": "ahora"},
            ),
            patch(
                "app.services.gobernanza_service.pago_repo.listar_pagos_meta",
                return_value=pagos,
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.crear_extraccion",
                return_value={"id_extraccion": "extraccion-1"},
            ) as crear,
            patch(
                "app.services.gobernanza_service.extraccion_repo.actualizar_estado_extraccion",
                return_value={"id_extraccion": "extraccion-1", "estado": "aprobada"},
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.crear_depositos",
                return_value=[],
            ) as crear_depositos,
            patch(
                "app.services.gobernanza_service.meta_repo.registrar_salida_miembro",
                return_value={"id_extracciones_aprobadas": []},
            ),
            patch.object(
                GobernanzaService,
                "ejecutar_extraccion",
                return_value={"id_extraccion": "extraccion-1", "estado": "ejecutada"},
            ),
        ):
            GobernanzaService.abandonar_meta("meta-1", "usuario-1")

        self.assertEqual(crear.call_args.kwargs["comision_usdc"], 5_000_000)
        montos = {
            deposito["id_usuario"]: deposito["monto"]
            for deposito in crear_depositos.call_args.args[1]
        }
        self.assertEqual(montos, {"usuario-1": 95_000_000, "usuario-2": 5_000_000})

    def test_vote_persists_signature_only_after_wallet_verification(self):
        fecha_iso = datetime.now(timezone.utc).isoformat()
        adapter = SimpleNamespace(
            mensaje_voto=lambda *_args: "mensaje canónico",
            verificar_firma=lambda _wallet, mensaje, firma: (
                mensaje == "mensaje canónico" and firma == "firma-valida"
            ),
        )
        with (
            patch(
                "app.services.gobernanza_service.extraccion_repo.obtener_extraccion",
                return_value={
                    "id_extraccion": "extraccion-1",
                    "id_meta": "meta-1",
                    "estado": "pendiente",
                },
            ),
            patch(
                "app.services.gobernanza_service.meta_repo.obtener_miembro",
                return_value={"estado": "activo"},
            ),
            patch(
                "app.services.gobernanza_service.usuario_repo.obtener_usuario",
                return_value={
                    "wallet": "wallet-1",
                    "wallet_verificada_en": "ahora",
                },
            ),
            patch(
                "app.services.gobernanza_service.obtener_solana_adapter",
                return_value=adapter,
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.registrar_voto",
                return_value={"id_extraccion": "extraccion-1", "estado": "pendiente"},
            ) as registrar,
        ):
            resultado = GobernanzaService.votar(
                "extraccion-1", "usuario-1", "aprobado", fecha_iso, "firma-valida"
            )

        self.assertEqual(resultado["estado"], "pendiente")
        self.assertEqual(registrar.call_args.kwargs["firma"], "firma-valida")
        self.assertEqual(registrar.call_args.kwargs["mensaje"], "mensaje canónico")

    def test_invalid_vote_signature_is_not_persisted(self):
        fecha_iso = datetime.now(timezone.utc).isoformat()
        adapter = SimpleNamespace(
            mensaje_voto=lambda *_args: "mensaje canónico",
            verificar_firma=lambda *_args: False,
        )
        with (
            patch(
                "app.services.gobernanza_service.extraccion_repo.obtener_extraccion",
                return_value={
                    "id_extraccion": "extraccion-1",
                    "id_meta": "meta-1",
                    "estado": "pendiente",
                },
            ),
            patch(
                "app.services.gobernanza_service.meta_repo.obtener_miembro",
                return_value={"estado": "activo"},
            ),
            patch(
                "app.services.gobernanza_service.usuario_repo.obtener_usuario",
                return_value={
                    "wallet": "wallet-1",
                    "wallet_verificada_en": "ahora",
                },
            ),
            patch(
                "app.services.gobernanza_service.obtener_solana_adapter",
                return_value=adapter,
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.registrar_voto"
            ) as registrar,
        ):
            with self.assertRaisesRegex(ValueError, "firma del voto"):
                GobernanzaService.votar(
                    "extraccion-1", "usuario-1", "aprobado", fecha_iso, "mala"
                )

        registrar.assert_not_called()

    def test_retry_reopens_only_failed_deposits_without_transaction_hash(self):
        with (
            patch(
                "app.services.gobernanza_service.extraccion_repo.obtener_extraccion",
                return_value={
                    "id_extraccion": "extraccion-1",
                    "id_meta": "meta-1",
                    "id_solicitante": "usuario-1",
                    "estado": "error",
                },
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.listar_depositos",
                return_value=[
                    {
                        "id_deposito": "deposito-1",
                        "estado": "error",
                        "hash_transaccion": None,
                    }
                ],
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.listar_extracciones_meta",
                return_value=[],
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.reabrir_deposito_fallido",
                return_value={"id_deposito": "deposito-1", "estado": "pendiente"},
            ) as reabrir,
            patch(
                "app.services.gobernanza_service.extraccion_repo.actualizar_estado_extraccion",
                return_value={"id_extraccion": "extraccion-1", "estado": "aprobada"},
            ),
            patch.object(
                GobernanzaService,
                "ejecutar_extraccion",
                return_value={"id_extraccion": "extraccion-1", "estado": "ejecutada"},
            ) as ejecutar,
        ):
            resultado = GobernanzaService.reintentar_extraccion(
                "extraccion-1", "usuario-1"
            )

        self.assertEqual(resultado["estado"], "ejecutada")
        reabrir.assert_called_once_with("deposito-1")
        ejecutar.assert_called_once_with("extraccion-1")

    def test_retry_refuses_deposits_with_confirmed_transaction_hash(self):
        with (
            patch(
                "app.services.gobernanza_service.extraccion_repo.obtener_extraccion",
                return_value={
                    "id_extraccion": "extraccion-1",
                    "id_solicitante": "usuario-1",
                    "estado": "error",
                },
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.listar_depositos",
                return_value=[
                    {
                        "id_deposito": "deposito-1",
                        "estado": "error",
                        "hash_transaccion": "firma-confirmada",
                    }
                ],
            ),
            patch(
                "app.services.gobernanza_service.extraccion_repo.reabrir_deposito_fallido"
            ) as reabrir,
        ):
            with self.assertRaisesRegex(ValueError, "conciliación"):
                GobernanzaService.reintentar_extraccion(
                    "extraccion-1", "usuario-1"
                )

        reabrir.assert_not_called()


if __name__ == "__main__":
    unittest.main()
