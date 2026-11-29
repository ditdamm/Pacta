import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from solders.hash import Hash
from solders.keypair import Keypair

from app.adapters.solana_adapter import (
    MockSolanaAdapter,
    SolanaAdapter,
    _unidades_minimas,
)
from app.repositories import meta_repo, pago_repo


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows
        self.filters = []
        self.columns = "*"
        self.row_limit = None

    def select(self, columns):
        self.columns = columns
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def limit(self, limit):
        self.row_limit = limit
        return self

    def execute(self):
        rows = [
            row
            for row in self.rows
            if all(row.get(column) == value for column, value in self.filters)
        ]
        if self.columns != "*":
            selected = self.columns.split(",")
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
    def __init__(self, table_rows=None, rpc_result=None):
        self.table_rows = table_rows or {}
        self.rpc_result = rpc_result or {}
        self.rpc_calls = []

    def table(self, name):
        return FakeQuery(self.table_rows.get(name, []))

    def rpc(self, name, params):
        self.rpc_calls.append((name, params))
        return FakeRpc(self.rpc_result)


class FakeSolanaRpc:
    def __init__(self, transaction):
        self.transaction = transaction
        self.request = None

    def get_transaction(self, signature, encoding, commitment, max_supported_transaction_version):
        self.request = (signature, encoding, commitment, max_supported_transaction_version)
        return SimpleNamespace(value=self.transaction)


class FakeTransferRpc:
    def __init__(self):
        self.blockhash = Hash.new_unique()
        self.signature = Keypair().sign_message(b"transfer fixture")
        self.transaction = None
        self.confirmed = False
        self.requested_account = None
        self.destination_account_exists = True

    def get_latest_blockhash(self, commitment):
        self.blockhash_commitment = commitment
        return SimpleNamespace(
            value=SimpleNamespace(
                blockhash=self.blockhash,
                last_valid_block_height=123,
            )
        )

    def send_transaction(self, transaction, opts):
        self.transaction = transaction
        self.options = opts
        return SimpleNamespace(value=self.signature)

    def confirm_transaction(self, signature, commitment, last_valid_block_height):
        self.confirmation_commitment = commitment
        self.confirmed = signature == self.signature and last_valid_block_height == 123
        return SimpleNamespace(value=[SimpleNamespace(err=None)])

    def get_account_info(self, account, commitment):
        self.requested_account = (account, commitment)
        return SimpleNamespace(
            value=object() if self.destination_account_exists else None
        )


class RepositoryTests(unittest.TestCase):
    def test_crear_meta_calls_atomic_rpc_and_sets_currency(self):
        expected = {"id_meta": "m1", "moneda": "USDC"}
        client = FakeClient(rpc_result=expected)
        datos = {
            "nombre_meta": "Viaje",
            "tipo": "personal",
            "monto": 20,
            "fecha_inicio": "2026-01-01",
            "fecha_fin": "2026-12-31",
            "moneda": "usdc",
        }

        with patch.object(meta_repo, "get_supabase_client", return_value=client):
            result = meta_repo.crear_meta(datos, "u1")

        self.assertEqual(expected, result)
        self.assertEqual(client.rpc_calls[0][0], "pacta_crear_meta")
        self.assertEqual(client.rpc_calls[0][1]["p_datos_meta"]["moneda"], "USDC")

    def test_total_aportado_sums_only_completed_payments(self):
        client = FakeClient(
            table_rows={
                "pago": [
                    {"id_meta": "m1", "id_usuario": "u1", "estado": "completada", "monto": "1.25"},
                    {"id_meta": "m1", "id_usuario": "u1", "estado": "error", "monto": "100"},
                    {"id_meta": "m2", "id_usuario": "u1", "estado": "completada", "monto": "50"},
                ]
            }
        )

        with patch.object(pago_repo, "get_supabase_client", return_value=client):
            total = pago_repo.obtener_total_aportado_usuario("m1", "u1")

        self.assertEqual(total, 1.25)


class SolanaAdapterTests(unittest.TestCase):
    def setUp(self):
        self.treasury = str(Keypair().pubkey())
        self.source = str(Keypair().pubkey())

    def test_signature_verification_checks_wallet_and_message(self):
        signer = Keypair()
        message = "Pacta wallet ownership proof"
        signature = str(signer.sign_message(message.encode("utf-8")))
        adapter = SolanaAdapter(treasury_public_key=self.treasury)

        self.assertTrue(adapter.verificar_firma_wallet(str(signer.pubkey()), message, signature))
        self.assertFalse(
            adapter.verificar_firma_wallet(str(Keypair().pubkey()), message, signature)
        )

    def test_payment_verification_requires_finalized_incoming_treasury_transfer(self):
        signature = str(Keypair().sign_message(b"transaction fixture"))
        transaction = {
            "slot": 42,
            "transaction": {
                "message": {
                    "instructions": [
                        {
                            "program": "system",
                            "parsed": {
                                "type": "transfer",
                                "info": {
                                    "source": self.source,
                                    "destination": self.treasury,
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
        adapter = SolanaAdapter(
            rpc_client=rpc,
            treasury_public_key=self.treasury,
        )

        result = adapter.verificar_transaccion_pago(signature, 2.5)

        self.assertTrue(result["confirmada"])
        self.assertEqual(result["moneda"], "SOL")
        self.assertEqual(result["destino"], self.treasury)
        self.assertEqual(rpc.request[1], "jsonParsed")
        self.assertEqual(rpc.request[3], 0)

    def test_usdc_payment_verification_checks_mint_and_treasury_owner(self):
        signature = str(Keypair().sign_message(b"USDC transaction fixture"))
        mint = str(Keypair().pubkey())
        source_account = str(Keypair().pubkey())
        destination_account = str(Keypair().pubkey())
        transaction = {
            "transaction": {
                "message": {
                    "accountKeys": [
                        {"pubkey": source_account},
                        {"pubkey": destination_account},
                    ],
                    "instructions": [
                        {
                            "program": "spl-token",
                            "parsed": {
                                "type": "transferChecked",
                                "info": {
                                    "source": source_account,
                                    "destination": destination_account,
                                    "mint": mint,
                                    "tokenAmount": {
                                        "amount": "6250000",
                                        "decimals": 6,
                                    },
                                },
                            },
                        }
                    ],
                }
            },
            "meta": {
                "err": None,
                "preTokenBalances": [
                    {
                        "accountIndex": 0,
                        "mint": mint,
                        "owner": self.source,
                        "uiTokenAmount": {"amount": "10000000"},
                    }
                ],
                "postTokenBalances": [
                    {
                        "accountIndex": 1,
                        "mint": mint,
                        "owner": self.treasury,
                        "uiTokenAmount": {"amount": "6250000"},
                    }
                ],
            },
        }
        rpc = FakeSolanaRpc(transaction)
        adapter = SolanaAdapter(
            rpc_client=rpc,
            treasury_public_key=self.treasury,
            usdc_mint=mint,
        )

        result = adapter.verificar_transaccion_pago(signature, 6.25)

        self.assertTrue(result["confirmada"])
        self.assertEqual(result["moneda"], "USDC")
        self.assertEqual(result["monto"], 6.25)

    def test_token_amount_precision_matches_chain_units(self):
        self.assertEqual(_unidades_minimas(1.25, "USDC")[1], 1_250_000)
        with self.assertRaises(ValueError):
            _unidades_minimas(0.0000001, "USDC")
        with self.assertRaises(ValueError):
            _unidades_minimas(0, "SOL")

    def test_treasury_transfer_is_signed_and_finalized(self):
        treasury_keypair = Keypair()
        destination = str(Keypair().pubkey())
        rpc = FakeTransferRpc()
        adapter = SolanaAdapter(
            rpc_client=rpc,
            treasury_public_key=str(treasury_keypair.pubkey()),
            treasury_private_key=json.dumps(list(bytes(treasury_keypair))),
        )

        signature = adapter.transferir_desde_treasury(destination, 0.5, "SOL")

        self.assertEqual(signature, str(rpc.signature))
        self.assertIsNotNone(rpc.transaction)
        self.assertTrue(rpc.confirmed)

    def test_usdc_transfer_creates_associated_account_when_missing(self):
        treasury_keypair = Keypair()
        destination = str(Keypair().pubkey())
        rpc = FakeTransferRpc()
        rpc.destination_account_exists = False
        adapter = SolanaAdapter(
            rpc_client=rpc,
            treasury_public_key=str(treasury_keypair.pubkey()),
            treasury_private_key=json.dumps(list(bytes(treasury_keypair))),
            usdc_mint=str(Keypair().pubkey()),
        )

        signature = adapter.transferir_desde_treasury(destination, 1.25, "USDC")

        self.assertEqual(signature, str(rpc.signature))
        self.assertEqual(len(rpc.transaction.message.instructions), 2)
        self.assertTrue(rpc.confirmed)

    def test_mock_requires_a_matching_treasury_fixture(self):
        adapter = MockSolanaAdapter(self.treasury)
        adapter.registrar_transaccion(
            "fixture-hash",
            {
                "confirmada": True,
                "destino": self.treasury,
                "monto": "3.0",
                "moneda": "SOL",
            },
        )

        result = adapter.verificar_transaccion_pago("fixture-hash", 3)

        self.assertTrue(result["confirmada"])
        self.assertTrue(result["es_mock"])
