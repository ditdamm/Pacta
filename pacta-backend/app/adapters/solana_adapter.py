"""Integración con Solana para firmas, pagos y transferencias de tesorería."""
from __future__ import annotations

import json
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

from app.config import Config


class SolanaAdapterError(RuntimeError):
    """Error explícito al consultar o enviar una operación a Solana."""


def _moneda_y_decimales(moneda: str) -> tuple[str, int]:
    if not isinstance(moneda, str):
        raise ValueError("La moneda debe ser SOL o USDC.")
    normalized = moneda.strip().upper()
    if normalized == "SOL":
        return normalized, 9
    if normalized == "USDC":
        return normalized, 6
    raise ValueError("La moneda debe ser SOL o USDC.")


def _monto_decimal(monto: float) -> Decimal:
    try:
        amount = Decimal(str(monto))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("El monto debe ser numérico.") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("El monto debe ser mayor que cero.")
    return amount


def _unidades_minimas(monto: float, moneda: str) -> tuple[Decimal, int, str]:
    currency, decimals = _moneda_y_decimales(moneda)
    amount = _monto_decimal(monto)
    units = amount * (10**decimals)
    if units != units.to_integral_value():
        raise ValueError(
            f"El monto de {currency} supera su precisión máxima de {decimals} decimales."
        )
    integer_units = int(units)
    if integer_units > 2**64 - 1:
        raise ValueError("El monto excede el máximo permitido por Solana.")
    return amount, integer_units, currency


def _validar_wallet(wallet: str) -> Any:
    if not isinstance(wallet, str) or not wallet.strip():
        raise ValueError("La wallet es obligatoria.")
    from solders.pubkey import Pubkey

    return Pubkey.from_string(wallet.strip())


def _objeto_transaccion(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    to_json = getattr(value, "to_json", None)
    if not callable(to_json):
        raise SolanaAdapterError("Solana devolvió un formato de transacción no compatible.")
    parsed = json.loads(to_json())
    if not isinstance(parsed, dict):
        raise SolanaAdapterError("Solana devolvió un formato de transacción inválido.")
    return parsed


class SolanaAdapter:
    """Adaptador síncrono para el RPC y la cuenta maestra de Solana."""

    def __init__(
        self,
        rpc_client: Any | None = None,
        treasury_public_key: str | None = None,
        treasury_private_key: str | None = None,
        usdc_mint: str | None = None,
    ) -> None:
        self._rpc_client = rpc_client
        self._treasury_public_key = (
            Config.TREASURY_PUBLIC_KEY if treasury_public_key is None else treasury_public_key
        )
        self._treasury_private_key = (
            Config.TREASURY_PRIVATE_KEY if treasury_private_key is None else treasury_private_key
        )
        self._usdc_mint = Config.USDC_MINT if usdc_mint is None else usdc_mint

    def _client(self) -> Any:
        if self._rpc_client is None:
            if not Config.SOLANA_RPC_URL:
                raise SolanaAdapterError("SOLANA_RPC_URL no está configurado.")
            from solana.rpc.api import Client
            from solana.rpc.commitment import Finalized

            self._rpc_client = Client(
                Config.SOLANA_RPC_URL,
                commitment=Finalized,
                timeout=Config.SOLANA_RPC_TIMEOUT,
            )
        return self._rpc_client

    def _treasury(self) -> Any:
        if not self._treasury_public_key:
            raise SolanaAdapterError("TREASURY_PUBLIC_KEY no está configurada.")
        return _validar_wallet(self._treasury_public_key)

    def _keypair(self) -> Any:
        if not self._treasury_private_key:
            raise SolanaAdapterError("TREASURY_PRIVATE_KEY no está configurada.")

        from solders.keypair import Keypair

        private_key = self._treasury_private_key.strip()
        if private_key.startswith("["):
            secret_key = json.loads(private_key)
            if not isinstance(secret_key, list) or any(
                not isinstance(byte, int) or isinstance(byte, bool) or not 0 <= byte <= 255
                for byte in secret_key
            ):
                raise ValueError("TREASURY_PRIVATE_KEY debe ser una clave Solana válida.")
            keypair = Keypair.from_bytes(bytes(secret_key))
        else:
            keypair = Keypair.from_base58_string(private_key)

        if str(keypair.pubkey()) != str(self._treasury()):
            raise SolanaAdapterError(
                "TREASURY_PRIVATE_KEY no corresponde a TREASURY_PUBLIC_KEY."
            )
        return keypair

    def verificar_firma_wallet(self, wallet: str, mensaje: str, firma: str) -> bool:
        public_key = _validar_wallet(wallet)
        if not isinstance(mensaje, str) or not mensaje:
            raise ValueError("El mensaje firmado es obligatorio.")
        if not isinstance(firma, str) or not firma.strip():
            raise ValueError("La firma es obligatoria.")

        from solders.signature import Signature

        signature = Signature.from_string(firma.strip())
        return signature.verify(public_key, mensaje.encode("utf-8"))

    def _instrucciones(self, transaction: dict[str, Any]) -> list[dict[str, Any]]:
        transaction_body = transaction.get("transaction") or {}
        message = transaction_body.get("message") or {}
        instructions = list(message.get("instructions") or [])
        metadata = transaction.get("meta") or {}
        for group in metadata.get("innerInstructions") or []:
            instructions.extend(group.get("instructions") or [])
        return [instruction for instruction in instructions if isinstance(instruction, dict)]

    def _sol_ingresado(self, transaction: dict[str, Any], treasury: str) -> int:
        total_lamports = 0
        for instruction in self._instrucciones(transaction):
            parsed = instruction.get("parsed") or {}
            info = parsed.get("info") or {}
            if (
                instruction.get("program") == "system"
                and parsed.get("type") == "transfer"
                and info.get("destination") == treasury
                and info.get("source") != treasury
            ):
                try:
                    total_lamports += int(info["lamports"])
                except (KeyError, TypeError, ValueError) as exc:
                    raise SolanaAdapterError(
                        "La transferencia SOL contiene un monto RPC inválido."
                    ) from exc
        return total_lamports

    def _usdc_ingresado(self, transaction: dict[str, Any], treasury: str) -> int:
        transaction_body = transaction.get("transaction") or {}
        message = transaction_body.get("message") or {}
        account_keys = message.get("accountKeys") or []
        account_addresses = [
            key if isinstance(key, str) else key.get("pubkey")
            for key in account_keys
        ]
        account_indexes = {
            address: index
            for index, address in enumerate(account_addresses)
            if isinstance(address, str)
        }
        metadata = transaction.get("meta") or {}
        token_balances = metadata.get("postTokenBalances") or []
        if not self._usdc_mint:
            treasury_accounts = {
                account_addresses[balance["accountIndex"]]
                for balance in token_balances
                if balance.get("owner") == treasury
                and isinstance(balance.get("accountIndex"), int)
                and 0 <= balance["accountIndex"] < len(account_addresses)
            }
            for instruction in self._instrucciones(transaction):
                parsed = instruction.get("parsed") or {}
                info = parsed.get("info") or {}
                if (
                    instruction.get("program") in {"spl-token", "spl-token-2022"}
                    and parsed.get("type") in {"transfer", "transferChecked"}
                    and info.get("destination") in treasury_accounts
                ):
                    raise SolanaAdapterError(
                        "USDC_MINT debe configurarse para verificar transferencias SPL."
                    )
            return 0

        destination_accounts: set[str] = set()
        for balance in token_balances:
            if (
                balance.get("owner") == treasury
                and balance.get("mint") == self._usdc_mint
            ):
                account_index = balance.get("accountIndex")
                if isinstance(account_index, int) and 0 <= account_index < len(account_addresses):
                    address = account_addresses[account_index]
                    if isinstance(address, str):
                        destination_accounts.add(address)
        source_owners = {
            balance.get("accountIndex"): balance.get("owner")
            for balance in metadata.get("preTokenBalances") or []
            if balance.get("mint") == self._usdc_mint
        }

        total_units = 0
        for instruction in self._instrucciones(transaction):
            parsed = instruction.get("parsed") or {}
            info = parsed.get("info") or {}
            if (
                instruction.get("program") not in {"spl-token", "spl-token-2022"}
                or parsed.get("type") not in {"transfer", "transferChecked"}
                or info.get("destination") not in destination_accounts
            ):
                continue
            if parsed.get("type") == "transferChecked" and info.get("mint") != self._usdc_mint:
                continue
            source_index = account_indexes.get(info.get("source"))
            if source_index is not None and source_owners.get(source_index) == treasury:
                continue
            amount_value = info.get("amount")
            if amount_value is None:
                token_amount = info.get("tokenAmount") or {}
                amount_value = token_amount.get("amount")
            try:
                total_units += int(amount_value)
            except (TypeError, ValueError) as exc:
                raise SolanaAdapterError(
                    "La transferencia USDC contiene un monto RPC inválido."
                ) from exc
        return total_units

    def verificar_transaccion_pago(self, hash_tx: str, monto_esperado: float) -> dict:
        transaction_hash = hash_tx.strip() if isinstance(hash_tx, str) else ""
        if not transaction_hash:
            raise ValueError("hash_tx es obligatorio.")
        expected = _monto_decimal(monto_esperado)
        treasury = self._treasury()

        from solders.signature import Signature
        from solana.rpc.commitment import Finalized

        response = self._client().get_transaction(
            Signature.from_string(transaction_hash),
            encoding="jsonParsed",
            commitment=Finalized,
            max_supported_transaction_version=0,
        )
        if response.value is None:
            return {
                "confirmada": False,
                "hash_transaccion": transaction_hash,
                "estado": "no_encontrada",
            }

        transaction = _objeto_transaccion(response.value)
        metadata = transaction.get("meta") or {}
        if metadata.get("err") is not None:
            return {
                "confirmada": False,
                "hash_transaccion": transaction_hash,
                "estado": "fallida",
            }

        matches: list[tuple[str, int, int]] = []
        sol_units = self._sol_ingresado(transaction, str(treasury))
        if sol_units and Decimal(sol_units) / Decimal(10**9) == expected:
            matches.append(("SOL", sol_units, 9))
        usdc_units = self._usdc_ingresado(transaction, str(treasury))
        if usdc_units and Decimal(usdc_units) / Decimal(10**6) == expected:
            matches.append(("USDC", usdc_units, 6))

        if len(matches) != 1:
            return {
                "confirmada": False,
                "hash_transaccion": transaction_hash,
                "estado": "monto_o_destino_no_coincide" if not matches else "moneda_ambigua",
            }

        currency, units, decimals = matches[0]
        return {
            "confirmada": True,
            "hash_transaccion": transaction_hash,
            "destino": str(treasury),
            "monto": float(Decimal(units) / Decimal(10**decimals)),
            "moneda": currency,
            "estado": "finalizada",
            "slot": transaction.get("slot"),
        }

    def transferir_desde_treasury(
        self,
        wallet_destino: str,
        monto: float,
        moneda: str,
    ) -> str:
        destination = _validar_wallet(wallet_destino)
        _, units, currency = _unidades_minimas(monto, moneda)
        treasury = self._treasury()
        if destination == treasury:
            raise ValueError("La wallet de destino no puede ser la tesorería.")
        keypair = self._keypair()

        from solders.message import Message
        from solders.transaction import Transaction
        from solana.rpc.commitment import Confirmed, Finalized
        from solana.rpc.types import TxOpts

        instructions = []
        if currency == "SOL":
            from solders.system_program import TransferParams, transfer

            instructions.append(
                transfer(
                    TransferParams(
                        from_pubkey=treasury,
                        to_pubkey=destination,
                        lamports=units,
                    )
                )
            )
        else:
            if not self._usdc_mint:
                raise SolanaAdapterError("USDC_MINT no está configurado.")
            from solders.pubkey import Pubkey
            from spl.token.constants import TOKEN_PROGRAM_ID
            from spl.token.instructions import (
                TransferCheckedParams,
                create_associated_token_account,
                get_associated_token_address,
                transfer_checked,
            )

            mint = Pubkey.from_string(self._usdc_mint)
            source_account = get_associated_token_address(treasury, mint)
            destination_account = get_associated_token_address(destination, mint)
            client = self._client()
            if client.get_account_info(
                destination_account,
                commitment=Confirmed,
            ).value is None:
                instructions.append(
                    create_associated_token_account(
                        payer=treasury,
                        owner=destination,
                        mint=mint,
                    )
                )
            instructions.append(
                transfer_checked(
                    TransferCheckedParams(
                        program_id=TOKEN_PROGRAM_ID,
                        source=source_account,
                        mint=mint,
                        dest=destination_account,
                        owner=treasury,
                        amount=units,
                        decimals=6,
                    )
                )
            )

        client = self._client()
        latest_blockhash = client.get_latest_blockhash(commitment=Confirmed).value
        if latest_blockhash is None:
            raise SolanaAdapterError("El RPC no devolvió un blockhash reciente.")
        message = Message.new_with_blockhash(
            instructions,
            treasury,
            latest_blockhash.blockhash,
        )
        transaction = Transaction.new_unsigned(message)
        transaction.sign([keypair], latest_blockhash.blockhash)
        signature = client.send_transaction(
            transaction,
            opts=TxOpts(
                skip_confirmation=True,
                skip_preflight=False,
                preflight_commitment=Confirmed,
                last_valid_block_height=latest_blockhash.last_valid_block_height,
            ),
        ).value
        if signature is None:
            raise SolanaAdapterError("El RPC no devolvió la firma de la transferencia.")

        confirmation = client.confirm_transaction(
            signature,
            commitment=Finalized,
            last_valid_block_height=latest_blockhash.last_valid_block_height,
        )
        statuses = confirmation.value or []
        if not statuses or statuses[0] is None:
            raise SolanaAdapterError("La transferencia no alcanzó confirmación final.")
        if statuses[0].err is not None:
            raise SolanaAdapterError("La transferencia fue rechazada por Solana.")
        return str(signature)


class MockSolanaAdapter:
    """Adaptador de demo que solo verifica fixtures registrados explícitamente."""

    def __init__(self, treasury_public_key: str | None = None) -> None:
        self._treasury_public_key = (
            Config.TREASURY_PUBLIC_KEY if treasury_public_key is None else treasury_public_key
        )
        self._firmas: set[tuple[str, str, str]] = set()
        self._transacciones: dict[str, dict[str, Any]] = {}

    def registrar_firma(self, wallet: str, mensaje: str, firma: str) -> None:
        self._firmas.add((wallet, mensaje, firma))

    def registrar_transaccion(self, hash_tx: str, datos: dict[str, Any]) -> None:
        if not isinstance(datos, dict):
            raise TypeError("datos debe ser un diccionario.")
        self._transacciones[exigir_hash(hash_tx)] = dict(datos)

    def verificar_firma_wallet(self, wallet: str, mensaje: str, firma: str) -> bool:
        if not wallet or not mensaje or not firma:
            raise ValueError("wallet, mensaje y firma son obligatorios.")
        return (wallet, mensaje, firma) in self._firmas

    def verificar_transaccion_pago(self, hash_tx: str, monto_esperado: float) -> dict:
        transaction_hash = exigir_hash(hash_tx)
        expected = _monto_decimal(monto_esperado)
        transaction = self._transacciones.get(transaction_hash)
        if transaction is None:
            return {
                "confirmada": False,
                "hash_transaccion": transaction_hash,
                "estado": "no_encontrada",
                "es_mock": True,
            }
        currency, _ = _moneda_y_decimales(transaction.get("moneda", ""))
        amount = _monto_decimal(transaction.get("monto"))
        confirmed = (
            transaction.get("confirmada") is True
            and transaction.get("destino") == self._treasury_public_key
            and amount == expected
        )
        return {
            "confirmada": confirmed,
            "hash_transaccion": transaction_hash,
            "destino": transaction.get("destino"),
            "monto": float(amount),
            "moneda": currency,
            "estado": "simulada" if confirmed else "no_coincide",
            "es_mock": True,
        }

    def transferir_desde_treasury(
        self,
        wallet_destino: str,
        monto: float,
        moneda: str,
    ) -> str:
        _validar_wallet(wallet_destino)
        amount, _, currency = _unidades_minimas(monto, moneda)
        signature = f"mock-{uuid.uuid4()}"
        self._transacciones[signature] = {
            "confirmada": True,
            "destino": wallet_destino,
            "monto": str(amount),
            "moneda": currency,
            "direccion": "salida",
        }
        return signature


def exigir_hash(hash_tx: str) -> str:
    if not isinstance(hash_tx, str) or not hash_tx.strip():
        raise ValueError("hash_tx es obligatorio.")
    return hash_tx.strip()


_adaptador: SolanaAdapter | MockSolanaAdapter | None = None


def _obtener_adaptador() -> SolanaAdapter | MockSolanaAdapter:
    global _adaptador
    if _adaptador is None:
        _adaptador = MockSolanaAdapter() if Config.USE_MOCK_SOLANA else SolanaAdapter()
    return _adaptador


def verificar_firma_wallet(wallet: str, mensaje: str, firma: str) -> bool:
    return _obtener_adaptador().verificar_firma_wallet(wallet, mensaje, firma)


def verificar_transaccion_pago(hash_tx: str, monto_esperado: float) -> dict:
    return _obtener_adaptador().verificar_transaccion_pago(hash_tx, monto_esperado)


def transferir_desde_treasury(wallet_destino: str, monto: float, moneda: str) -> str:
    return _obtener_adaptador().transferir_desde_treasury(wallet_destino, monto, moneda)
