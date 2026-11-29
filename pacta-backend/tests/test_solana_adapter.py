import unittest
from types import SimpleNamespace

from solders.hash import Hash
from solders.keypair import Keypair

from app.adapters.solana_adapter import (
    SolanaAdapter,
    TransaccionNoConciliadaError,
)


class SolanaAdapterConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.adapter = SolanaAdapter(clave_privada="")
        self.adapter._maestra = Keypair()
        self.adapter._cliente = _ClienteFalso()

    def test_failed_on_chain_confirmation_never_returns_success_hash(self):
        self.adapter._cliente.error_confirmacion = {"InstructionError": [0, "failed"]}

        with self.assertRaises(TransaccionNoConciliadaError) as contexto:
            self.adapter._firmar_y_enviar([])

        self.assertTrue(contexto.exception.hash_transaccion)

    def test_successful_confirmation_returns_the_signed_hash(self):
        resultado = self.adapter._firmar_y_enviar([])

        self.assertEqual(resultado, str(self.adapter._cliente.hash_transaccion))


class _ClienteFalso:
    def __init__(self):
        self.hash_transaccion = None
        self.error_confirmacion = None

    def get_latest_blockhash(self):
        return SimpleNamespace(value=SimpleNamespace(blockhash=Hash.default()))

    def send_transaction(self, transaccion, opts):
        self.hash_transaccion = transaccion.signatures[0]
        return SimpleNamespace(value=self.hash_transaccion)

    def confirm_transaction(self, firma, commitment):
        return SimpleNamespace(
            value=[SimpleNamespace(err=self.error_confirmacion)]
        )


if __name__ == "__main__":
    unittest.main()
