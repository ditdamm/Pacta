import json
import unittest
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from solders.hash import Hash
from solders.keypair import Keypair

from app.adapters.solana_adapter import (
    MockSolanaAdapter,
    SolanaAdapter,
    TransaccionNoEncontradaError,
)
from app.repositories import extraccion_repo, meta_repo, pago_repo


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows
        self.filters = []
        self.columns = "*"
        self.row_limit = None
        self.action = "select"
        self.values = None
        self.sort_column = None

    def select(self, columns):
        if self.action != "select":
            raise AttributeError("Mutation builders do not support select().")
        self.columns = columns
        return self

    def insert(self, values):
        self.action = "insert"
        self.values = values
        return self

    def update(self, values):
        self.action = "update"
        self.values = values
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def is_(self, column, value):
        self.filters.append((column, None if value == "null" else value))
        return self

    def limit(self, limit):
        self.row_limit = limit
        return self

    def order(self, column):
        self.sort_column = column
        return self

    def execute(self):
        if self.action == "insert":
            inserted = self.values if isinstance(self.values, list) else [self.values]
            self.rows.extend(dict(row) for row in inserted)
            rows = self.rows[-len(inserted) :]
        else:
            rows = [
                row
                for row in self.rows
                if all(row.get(column) == value for column, value in self.filters)
            ]
            if self.action == "update":
                for row in rows:
                    row.update(self.values)

        if self.sort_column:
            rows = sorted(rows, key=lambda row: row.get(self.sort_column) or "")
        if self.columns != "*":
            selected = [column.strip() for column in self.columns.split(",")]
            rows = [{key: value for key, value in row.items() if key in selected} for row in rows]
        if self.row_limit is not None:
            rows = rows[: self.row_limit]
        return SimpleNamespace(data=rows)


class FakeRpc:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return SimpleNamespace(data=self.result)


class FakeClient:
    def __init__(self, table_rows=None, rpc_results=None):
        self.table_rows = table_rows if table_rows is not None else {}
        self.rpc_results = rpc_results if rpc_results is not None else {}
        self.rpc_calls = []

    def table(self, name):
        return FakeQuery(self.table_rows.setdefault(name, []))

    def rpc(self, name, params):
        self.rpc_calls.append((name, params))
        return FakeRpc(self.rpc_results.get(name))


class FakeSolanaRpc:
    def __init__(self, transaction):
        self.transaction = transaction
        self.request = None

    def get_transaction(self, signature, encoding, commitment, max_supported_transaction_version):
        self.request = (signature, encoding, commitment, max_supported_transaction_version)
        return SimpleNamespace(
            value=self.transaction,
            to_json=lambda: json.dumps({"result": self.transaction}),
        )


class FakeTransferRpc:
    def __init__(self):
        self.blockhash = Hash.new_unique()
        self.transaction = None
        self.confirmed_signature = None

    def get_latest_blockhash(self):
        return SimpleNamespace(value=SimpleNamespace(blockhash=self.blockhash))

    def send_transaction(self, transaction, opts):
        self.transaction = transaction
        self.options = opts
        return SimpleNamespace(value=transaction.signatures[0])

    def confirm_transaction(self, signature, commitment):
        self.confirmed_signature = signature
        self.confirmation_commitment = commitment
        return SimpleNamespace(value=[SimpleNamespace(err=None)])


class RepositoryTests(unittest.TestCase):
    def test_crear_meta_inserts_fields_in_current_schema(self):
        client = FakeClient()
        fecha_inicio = datetime(2026, 1, 1, tzinfo=timezone.utc)
        fecha_fin = datetime(2026, 12, 31, tzinfo=timezone.utc)

        with patch.object(meta_repo, "obtener_cliente", return_value=client):
            result = meta_repo.crear_meta(
                id_creador="u1",
                nombre_meta="Viaje",
                tipo="personal",
                monto=2_500_000_000,
                fecha_inicio=fecha_inicio,
                fecha_fin=fecha_fin,
                precio_referencia=Decimal("150.25"),
            )

        self.assertEqual(result["id_creador"], "u1")
        self.assertEqual(result["monto"], 2_500_000_000)
        self.assertEqual(result["fecha_inicio"], fecha_inicio.isoformat())
        self.assertEqual(result["fecha_fin"], fecha_fin.isoformat())
        self.assertEqual(result["precio_referencia"], "150.25")

    def test_total_aportado_sums_only_completed_payments_in_lamports(self):
        client = FakeClient(
            table_rows={
                "pago": [
                    {"id_meta": "m1", "id_usuario": "u1", "estado": "completada", "monto": 1_250_000_000},
                    {"id_meta": "m1", "id_usuario": "u1", "estado": "error", "monto": 8_000_000_000},
                    {"id_meta": "m2", "id_usuario": "u1", "estado": "completada", "monto": 5_000_000_000},
                ]
            }
        )

        with patch.object(pago_repo, "obtener_cliente", return_value=client):
            total = pago_repo.total_aportado("m1", "u1")

        self.assertEqual(total, 1_250_000_000)

    def test_crear_extraccion_inserts_amounts_and_quorum(self):
        client = FakeClient()

        with patch.object(extraccion_repo, "obtener_cliente", return_value=client):
            result = extraccion_repo.crear_extraccion(
                id_meta="m1",
                id_solicitante="u1",
                motivo="meta completa",
                cuorum_necesario=3,
                total=2_000_000_000,
                total_usdc=500_000,
                comision_lamports=100_000,
                descripcion="Meta alcanzada",
            )

        self.assertEqual(result["id_meta"], "m1")
        self.assertEqual(result["id_solicitante"], "u1")
        self.assertEqual(result["cuorum_necesario"], 3)
        self.assertEqual(result["total"], 2_000_000_000)
        self.assertEqual(result["total_usdc"], 500_000)
        self.assertEqual(result["comision_lamports"], 100_000)

    def test_registrar_voto_uses_atomic_rpc_with_signed_message(self):
        extraction = {"id_extraccion": "e1", "cuorum_actual": 1}
        client = FakeClient(rpc_results={"registrar_voto": extraction})

        with patch.object(extraccion_repo, "obtener_cliente", return_value=client):
            result = extraccion_repo.registrar_voto(
                "e1", "u1", "aprobado", "mensaje firmado", "firma wallet"
            )

        self.assertEqual(result, extraction)
        self.assertEqual(
            client.rpc_calls,
            [
                (
                    "registrar_voto",
                    {
                        "p_id_extraccion": "e1",
                        "p_id_usuario": "u1",
                        "p_estado": "aprobado",
                        "p_mensaje": "mensaje firmado",
                        "p_firma": "firma wallet",
                    },
                )
            ],
        )

    def test_crear_depositos_uses_atomic_rpc_and_returns_rows(self):
        depositos = [{"id_usuario": "u1", "monto": 900_000_000}]
        resultado = [{"id_deposito": "d1", **depositos[0]}]
        client = FakeClient(rpc_results={"crear_depositos": resultado})

        with patch.object(extraccion_repo, "obtener_cliente", return_value=client):
            result = extraccion_repo.crear_depositos("e1", depositos)

        self.assertEqual(result, resultado)
        self.assertEqual(
            client.rpc_calls,
            [("crear_depositos", {"p_id_extraccion": "e1", "p_depositos": depositos})],
        )

    def test_deposit_state_transitions_only_take_eligible_rows(self):
        client = FakeClient(
            table_rows={
                "deposito": [
                    {"id_deposito": "d1", "estado": "pendiente", "hash_transaccion": None},
                    {"id_deposito": "d2", "estado": "error", "hash_transaccion": None},
                    {"id_deposito": "d3", "estado": "error", "hash_transaccion": "tx-known"},
                ]
            }
        )

        with patch.object(extraccion_repo, "obtener_cliente", return_value=client):
            processing = extraccion_repo.marcar_deposito_procesando("d1")
            reopened = extraccion_repo.reabrir_deposito_fallido("d2")
            unsafe_retry = extraccion_repo.reabrir_deposito_fallido("d3")

        self.assertEqual(processing["estado"], "procesando")
        self.assertEqual(reopened["estado"], "pendiente")
        self.assertIsNone(reopened["detalle_error"])
        self.assertIsNone(unsafe_retry)
        self.assertEqual(client.table_rows["deposito"][2]["estado"], "error")


class SolanaAdapterTests(unittest.TestCase):
    def test_signature_verification_checks_wallet_and_message(self):
        signer = Keypair()
        message = "Pacta wallet ownership proof"
        signature = str(signer.sign_message(message.encode("utf-8")))

        self.assertTrue(SolanaAdapter.verificar_firma(str(signer.pubkey()), message, signature))
        self.assertFalse(
            SolanaAdapter.verificar_firma(str(Keypair().pubkey()), message, signature)
        )

    def test_payment_verification_checks_finalized_incoming_sol_transfer(self):
        signer = Keypair()
        treasury = str(Keypair().pubkey())
        source = str(signer.pubkey())
        signature = str(signer.sign_message(b"transaction fixture"))
        transaction = {
            "slot": 42,
            "transaction": {
                "message": {
                    "instructions": [
                        {
                            "programId": "11111111111111111111111111111111",
                            "parsed": {
                                "type": "transfer",
                                "info": {
                                    "source": source,
                                    "destination": treasury,
                                    "lamports": 2_500_000_000,
                                },
                            },
                        }
                    ]
                }
            },
            "meta": {"err": None, "innerInstructions": []},
        }
        rpc = FakeSolanaRpc(transaction)
        adapter = SolanaAdapter()
        adapter._cliente = rpc

        result = adapter.verificar_transferencia_sol(
            signature, source, wallet_destino=treasury, lamports_minimos=2_500_000_000
        )

        self.assertEqual(result.lamports, 2_500_000_000)
        self.assertEqual(result.origen, source)
        self.assertEqual(result.destino, treasury)
        self.assertEqual(rpc.request[1], "jsonParsed")
        self.assertEqual(rpc.request[3], 0)

    def test_treasury_sol_transfer_is_signed_and_confirmed(self):
        keypair = Keypair()
        destination = str(Keypair().pubkey())
        rpc = FakeTransferRpc()
        adapter = SolanaAdapter(clave_privada=json.dumps(list(bytes(keypair))))
        adapter._cliente = rpc

        signature = adapter.enviar_sol(destination, 500_000_000)

        self.assertEqual(signature, str(rpc.confirmed_signature))
        self.assertIsNotNone(rpc.transaction)

    def test_treasury_usdc_transfer_builds_associated_account_and_transfer(self):
        keypair = Keypair()
        destination = str(Keypair().pubkey())
        rpc = FakeTransferRpc()
        adapter = SolanaAdapter(
            clave_privada=json.dumps(list(bytes(keypair))),
            usdc_mint=str(Keypair().pubkey()),
        )
        adapter._cliente = rpc

        signature = adapter.enviar_usdc(destination, 1_250_000)

        self.assertEqual(signature, str(rpc.confirmed_signature))
        self.assertEqual(len(rpc.transaction.message.instructions), 2)

    def test_mock_adapter_verifies_only_matching_registered_transfer(self):
        adapter = MockSolanaAdapter()
        source = str(Keypair().pubkey())
        adapter.registrar_transferencia_sol("fixture-hash", source, 3_000_000_000)

        result = adapter.verificar_transferencia_sol(
            "fixture-hash", source, lamports_minimos=2_500_000_000
        )

        self.assertEqual(result.lamports, 3_000_000_000)
        with self.assertRaises(TransaccionNoEncontradaError):
            adapter.verificar_transferencia_sol("unknown-hash", source)


if __name__ == "__main__":
    unittest.main()
