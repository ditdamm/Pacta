"""Conexión con Solana: verificación de aportes, firmas de no repudio y envíos desde la Cuenta Maestra.

SolanaAdapter habla con la red; MockSolanaAdapter tiene la misma interfaz y trabaja en memoria
(demo y pruebas). obtener_solana_adapter() elige uno según SOLANA_MOCK.

Variables de entorno:
    SOLANA_RPC_URL          RPC de Solana (por defecto devnet)
    TREASURY_PRIVATE_KEY    clave de la Cuenta Maestra: base58 o arreglo JSON de 64 bytes
    USDC_MINT               mint de USDC (por defecto el USDC de Circle en devnet)
    SOLANA_MOCK             "true" para usar MockSolanaAdapter
"""

import base64
import json
import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional, Union

from solana.rpc.api import Client
from solana.rpc.commitment import Commitment, Confirmed, Finalized
from solana.rpc.types import TxOpts
from solders.keypair import Keypair
from solders.message import Message
from solders.pubkey import Pubkey
from solders.signature import Signature
from solders.system_program import TransferParams, transfer
from solders.transaction import Transaction
from spl.token.constants import TOKEN_PROGRAM_ID
from spl.token.instructions import (
    TransferCheckedParams,
    create_idempotent_associated_token_account,
    get_associated_token_address,
    transfer_checked,
)

RPC_DEVNET = "https://api.devnet.solana.com"
USDC_MINT_DEVNET = "4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU"
USDC_DECIMALES = 6
SYSTEM_PROGRAM = "11111111111111111111111111111111"


class SolanaError(Exception):
    pass


class TransaccionNoEncontradaError(SolanaError):
    """El hash no existe o todavía no alcanzó el nivel de confirmación pedido; conviene reintentar."""


class TransaccionInvalidaError(SolanaError):
    """La transacción existe pero no sirve como aporte (falló, otro origen/destino, monto insuficiente)."""


class TransaccionNoConciliadaError(SolanaError):
    """Se conoce la firma del envío, pero no se pudo confirmar su resultado."""

    def __init__(self, hash_transaccion: str, detalle: str):
        self.hash_transaccion = hash_transaccion
        super().__init__(f"{detalle} Firma para conciliación: {hash_transaccion}")


@dataclass(frozen=True)
class TransferenciaVerificada:
    hash_transaccion: str
    origen: str
    destino: str
    lamports: int
    slot: int
    fecha_bloque: Optional[int]


def _cargar_keypair(clave: str) -> Keypair:
    clave = clave.strip()
    if not clave:
        raise SolanaError("Falta TREASURY_PRIVATE_KEY en el entorno")
    if clave.startswith("["):
        return Keypair.from_bytes(bytes(json.loads(clave)))
    return Keypair.from_base58_string(clave)


def _decodificar_firma(firma: str) -> Signature:
    try:
        return Signature.from_string(firma)
    except ValueError:
        crudo = base64.b64decode(firma, validate=True)
        if len(crudo) != Signature.LENGTH:
            raise ValueError("La firma debe tener 64 bytes")
        return Signature.from_bytes(crudo)


class SolanaAdapter:
    def __init__(
        self,
        rpc_url: Optional[str] = None,
        clave_privada: Optional[str] = None,
        usdc_mint: Optional[str] = None,
    ):
        self._rpc_url = rpc_url or os.environ.get("SOLANA_RPC_URL", RPC_DEVNET)
        self._clave_privada = clave_privada if clave_privada is not None else os.environ.get("TREASURY_PRIVATE_KEY", "")
        self._usdc_mint = usdc_mint or os.environ.get("USDC_MINT", USDC_MINT_DEVNET)
        self._cliente: Optional[Client] = None
        self._maestra: Optional[Keypair] = None

    @property
    def cliente(self) -> Client:
        if self._cliente is None:
            self._cliente = Client(self._rpc_url, commitment=Confirmed)
        return self._cliente

    @property
    def cuenta_maestra(self) -> Keypair:
        if self._maestra is None:
            self._maestra = _cargar_keypair(self._clave_privada)
        return self._maestra

    def direccion_cuenta_maestra(self) -> str:
        return str(self.cuenta_maestra.pubkey())

    def mint_usdc(self) -> Pubkey:
        return Pubkey.from_string(self._usdc_mint)

    # -------------------------------------------------------------------------
    # Wallets y firmas de no repudio (Art. 1.1, 1.3 y 2.2). No usan la red.
    # -------------------------------------------------------------------------
    @staticmethod
    def es_wallet_valida(wallet: str) -> bool:
        """True si es una dirección de wallet de Solana (clave pública sobre la curva ed25519)."""
        try:
            return Pubkey.from_string(wallet).is_on_curve()
        except (ValueError, TypeError):
            return False

    @staticmethod
    def mensaje_verificacion_wallet(id_usuario: str, nonce: str) -> str:
        """Texto que la wallet firma al registrarse para probar que es suya (Art. 1.1)."""
        return f"Pacta: verifico que soy duena de esta wallet.\nusuario: {id_usuario}\nnonce: {nonce}"

    @staticmethod
    def mensaje_voto(id_extraccion: str, id_usuario: str, voto: str, fecha_iso: str) -> str:
        """Texto canónico que el miembro firma al votar; se guarda en cuorum.mensaje_firmado."""
        return (
            "Pacta: voto de extraccion.\n"
            f"extraccion: {id_extraccion}\nusuario: {id_usuario}\nvoto: {voto}\nfecha: {fecha_iso}"
        )

    @staticmethod
    def verificar_firma(wallet: str, mensaje: Union[str, bytes], firma: str) -> bool:
        """Verifica una firma ed25519 hecha con `signMessage` de la wallet. Acepta base58 o base64."""
        try:
            clave_publica = Pubkey.from_string(wallet)
            firma_obj = _decodificar_firma(firma)
        except (ValueError, TypeError):
            return False
        datos = mensaje.encode("utf-8") if isinstance(mensaje, str) else mensaje
        return firma_obj.verify(clave_publica, datos)

    # -------------------------------------------------------------------------
    # Verificación de aportes
    # -------------------------------------------------------------------------
    def verificar_transferencia_sol(
        self,
        hash_transaccion: str,
        wallet_origen: str,
        wallet_destino: Optional[str] = None,
        lamports_minimos: int = 1,
        confirmacion: Commitment = Finalized,
    ) -> TransferenciaVerificada:
        """Comprueba on-chain que `hash_transaccion` es una transferencia de SOL exitosa
        de `wallet_origen` hacia `wallet_destino` (por defecto, la Cuenta Maestra).

        El monto devuelto es el leído de la blockchain y es el que debe acreditarse.
        La unicidad del hash la garantiza la tabla pago.
        """
        destino = wallet_destino or self.direccion_cuenta_maestra()
        try:
            firma = Signature.from_string(hash_transaccion)
        except ValueError as error:
            raise TransaccionInvalidaError("hash_transaccion con formato inválido") from error

        respuesta = self.cliente.get_transaction(
            firma, encoding="jsonParsed", commitment=confirmacion, max_supported_transaction_version=0
        )
        if respuesta.value is None:
            raise TransaccionNoEncontradaError(f"Transacción {hash_transaccion} no encontrada o sin confirmar")

        datos = json.loads(respuesta.to_json())["result"]
        meta = datos.get("meta") or {}
        if meta.get("err") is not None:
            raise TransaccionInvalidaError(f"La transacción falló on-chain: {meta['err']}")

        lamports = sum(
            int(info["lamports"])
            for info in self._transferencias_sistema(datos)
            if info.get("source") == wallet_origen and info.get("destination") == destino
        )
        _validar_monto_transferido(lamports, lamports_minimos)
        return TransferenciaVerificada(
            hash_transaccion=hash_transaccion,
            origen=wallet_origen,
            destino=destino,
            lamports=lamports,
            slot=datos["slot"],
            fecha_bloque=datos.get("blockTime"),
        )

    @staticmethod
    def _transferencias_sistema(datos: dict) -> list[dict]:
        instrucciones = list(datos["transaction"]["message"]["instructions"])
        for interna in (datos.get("meta") or {}).get("innerInstructions") or []:
            instrucciones.extend(interna.get("instructions", []))
        return [
            ix["parsed"]["info"]
            for ix in instrucciones
            if ix.get("programId") == SYSTEM_PROGRAM
            and isinstance(ix.get("parsed"), dict)
            and ix["parsed"].get("type") == "transfer"
        ]

    # -------------------------------------------------------------------------
    # Envíos desde la Cuenta Maestra
    # -------------------------------------------------------------------------
    def enviar_sol(self, wallet_destino: str, lamports: int) -> str:
        """Transfiere SOL desde la Cuenta Maestra y espera la confirmación. Devuelve el hash."""
        _validar_positivo(lamports, "lamports")
        maestra = self.cuenta_maestra.pubkey()
        instruccion = transfer(
            TransferParams(from_pubkey=maestra, to_pubkey=Pubkey.from_string(wallet_destino), lamports=lamports)
        )
        return self._firmar_y_enviar([instruccion])

    def enviar_usdc(self, wallet_destino: str, micro_usdc: int) -> str:
        """Transfiere USDC desde la Cuenta Maestra; crea la cuenta de token del destino si no existe."""
        _validar_positivo(micro_usdc, "micro_usdc")
        maestra = self.cuenta_maestra.pubkey()
        mint = self.mint_usdc()
        destino = Pubkey.from_string(wallet_destino)
        instrucciones = [
            create_idempotent_associated_token_account(payer=maestra, owner=destino, mint=mint),
            transfer_checked(
                TransferCheckedParams(
                    program_id=TOKEN_PROGRAM_ID,
                    source=get_associated_token_address(maestra, mint),
                    mint=mint,
                    dest=get_associated_token_address(destino, mint),
                    owner=maestra,
                    amount=micro_usdc,
                    decimals=USDC_DECIMALES,
                )
            ),
        ]
        return self._firmar_y_enviar(instrucciones)

    def saldo_sol_cuenta_maestra(self) -> int:
        return self.cliente.get_balance(self.cuenta_maestra.pubkey()).value

    def saldo_usdc_cuenta_maestra(self) -> int:
        cuenta = get_associated_token_address(self.cuenta_maestra.pubkey(), self.mint_usdc())
        return int(self.cliente.get_token_account_balance(cuenta).value.amount)

    def _firmar_y_enviar(self, instrucciones: list) -> str:
        maestra = self.cuenta_maestra
        blockhash = self.cliente.get_latest_blockhash().value.blockhash
        transaccion = Transaction(
            [maestra], Message.new_with_blockhash(instrucciones, maestra.pubkey(), blockhash), blockhash
        )
        hash_transaccion = str(transaccion.signatures[0])
        try:
            firma = self.cliente.send_transaction(
                transaccion, opts=TxOpts(preflight_commitment=Confirmed)
            ).value
            confirmacion = self.cliente.confirm_transaction(firma, commitment=Confirmed)
            estado = confirmacion.value[0] if confirmacion.value else None
            if str(firma) != hash_transaccion or estado is None or estado.err is not None:
                raise TransaccionNoConciliadaError(
                    hash_transaccion, "La transacción no quedó confirmada correctamente."
                )
        except TransaccionNoConciliadaError:
            raise
        except Exception as error:
            raise TransaccionNoConciliadaError(
                hash_transaccion, "No se pudo confirmar el envío desde la Cuenta Maestra."
            ) from error
        return hash_transaccion


class MockSolanaAdapter(SolanaAdapter):
    """Misma interfaz que SolanaAdapter, sin red. Las firmas se verifican de verdad (ed25519).

    Para simular un aporte: registrar_transferencia_sol(hash, origen, lamports) y después
    verificar_transferencia_sol(hash, origen).
    """

    def __init__(self, saldo_sol: int = 0, saldo_usdc: int = 0, clave_privada: Optional[str] = None):
        super().__init__(rpc_url="mock://", clave_privada=clave_privada or "", usdc_mint=USDC_MINT_DEVNET)
        if not clave_privada:
            self._maestra = Keypair()
        self.saldo_sol = saldo_sol
        self.saldo_usdc = saldo_usdc
        self._transferencias: dict[str, tuple[str, str, int]] = {}
        self.envios: list[dict] = []

    @property
    def cliente(self) -> Client:
        raise SolanaError("MockSolanaAdapter no usa RPC")

    def registrar_transferencia_sol(
        self, hash_transaccion: str, wallet_origen: str, lamports: int, wallet_destino: Optional[str] = None
    ) -> None:
        destino = wallet_destino or self.direccion_cuenta_maestra()
        self._transferencias[hash_transaccion] = (wallet_origen, destino, lamports)
        if destino == self.direccion_cuenta_maestra():
            self.saldo_sol += lamports

    def verificar_transferencia_sol(
        self,
        hash_transaccion: str,
        wallet_origen: str,
        wallet_destino: Optional[str] = None,
        lamports_minimos: int = 1,
        confirmacion: Commitment = Finalized,
    ) -> TransferenciaVerificada:
        destino = wallet_destino or self.direccion_cuenta_maestra()
        if hash_transaccion not in self._transferencias:
            raise TransaccionNoEncontradaError(f"Transacción {hash_transaccion} no encontrada (mock)")
        origen_real, destino_real, lamports = self._transferencias[hash_transaccion]
        monto = lamports if (origen_real, destino_real) == (wallet_origen, destino) else 0
        _validar_monto_transferido(monto, lamports_minimos)
        return TransferenciaVerificada(hash_transaccion, wallet_origen, destino, monto, slot=0, fecha_bloque=None)

    def enviar_sol(self, wallet_destino: str, lamports: int) -> str:
        _validar_positivo(lamports, "lamports")
        return self._registrar_envio(wallet_destino, "SOL", lamports)

    def enviar_usdc(self, wallet_destino: str, micro_usdc: int) -> str:
        _validar_positivo(micro_usdc, "micro_usdc")
        return self._registrar_envio(wallet_destino, "USDC", micro_usdc)

    def saldo_sol_cuenta_maestra(self) -> int:
        return self.saldo_sol

    def saldo_usdc_cuenta_maestra(self) -> int:
        return self.saldo_usdc

    def _registrar_envio(self, wallet_destino: str, activo: str, monto: int) -> str:
        Pubkey.from_string(wallet_destino)
        atributo = "saldo_sol" if activo == "SOL" else "saldo_usdc"
        if getattr(self, atributo) < monto:
            raise SolanaError(f"Saldo {activo} insuficiente en la Cuenta Maestra (mock)")
        setattr(self, atributo, getattr(self, atributo) - monto)
        hash_transaccion = str(Signature.from_bytes(secrets.token_bytes(64)))
        self.envios.append({"hash": hash_transaccion, "destino": wallet_destino, "activo": activo, "monto": monto})
        return hash_transaccion


def _validar_monto_transferido(lamports: int, lamports_minimos: int) -> None:
    if lamports == 0:
        raise TransaccionInvalidaError(
            "La transacción no transfiere SOL desde la wallet del usuario a la Cuenta Maestra"
        )
    if lamports < lamports_minimos:
        raise TransaccionInvalidaError(f"Monto insuficiente: {lamports} < {lamports_minimos} lamports")


def _validar_positivo(monto: int, nombre: str) -> None:
    if monto <= 0:
        raise ValueError(f"{nombre} debe ser mayor a 0")


@lru_cache(maxsize=1)
def obtener_solana_adapter() -> SolanaAdapter:
    """Instancia única; el mock queda activo por defecto para desarrollo y pruebas."""
    usar_mock = os.environ.get(
        "USE_MOCK_SOLANA", os.environ.get("SOLANA_MOCK", "true")
    ).lower() == "true"
    if usar_mock:
        return MockSolanaAdapter()
    return SolanaAdapter()
