"""Servicio de registro y acreditación de aportes en SOL."""

import logging

from app.adapters.jupiter_adapter import obtener_jupiter_adapter
from app.adapters.solana_adapter import obtener_solana_adapter
from app.repositories import meta_repo, pago_repo, usuario_repo

logger = logging.getLogger(__name__)


class PagoNoProcesadoError(RuntimeError):
    """La transferencia llegó a Solana, pero no pudo acreditarse en el libro mayor."""


class PagoService:
    @staticmethod
    def registrar_pago(id_meta: str, id_usuario: str, hash_transaccion: str) -> dict:
        if pago_repo.existe_hash(hash_transaccion):
            raise ValueError("El hash de transacción ya fue registrado.")

        usuario = usuario_repo.obtener_usuario(id_usuario)
        if not usuario or not usuario.get("wallet_verificada_en"):
            raise ValueError("El usuario no tiene una wallet verificada.")
        miembro = meta_repo.obtener_miembro(id_meta, id_usuario)
        if not miembro or miembro.get("estado") != "activo":
            raise ValueError("El usuario no es miembro activo de esta meta.")
        meta = meta_repo.obtener_meta(id_meta)
        if not meta or meta.get("estado") != "activo":
            raise ValueError("La meta no existe o no está activa.")

        cotizacion = obtener_jupiter_adapter().obtener_precio_sol()
        transferencia = obtener_solana_adapter().verificar_transferencia_sol(
            hash_transaccion=hash_transaccion,
            wallet_origen=usuario["wallet"],
        )
        monto_usdc = obtener_jupiter_adapter().simular_swap_sol_a_usdc(
            transferencia.lamports, cotizacion.precio_usd
        )
        pago = pago_repo.guardar_pago(
            id_meta=id_meta,
            id_usuario=id_usuario,
            monto=transferencia.lamports,
            hash_transaccion=hash_transaccion,
        )
        if pago is None:
            raise RuntimeError("Supabase no devolvió el pago recién registrado.")

        try:
            meta_actualizada = pago_repo.acreditar_pago(
                id_pago=pago["id_pago"],
                monto_verificado=transferencia.lamports,
                precio_sol_aporte=cotizacion.precio_usd,
                monto_usdc=monto_usdc,
            )
        except Exception as error:
            logger.exception(
                "No se pudo acreditar el pago confirmado %s en el ledger.",
                hash_transaccion,
            )
            pago_repo.marcar_pago_error(pago["id_pago"], str(error))
            raise PagoNoProcesadoError(
                "La transferencia se confirmó, pero no pudo acreditarse. Contacta soporte."
            ) from error

        return {"pago": pago, "meta": meta_actualizada}
