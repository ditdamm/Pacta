"""Protección de saldos SOL cuando el precio alcanza una caída del 10%."""

import logging
from decimal import Decimal

from app.adapters.jupiter_adapter import obtener_jupiter_adapter
from app.repositories import meta_repo

logger = logging.getLogger(__name__)
CAIDA_UMBRAL = Decimal("0.10")


class EscudoService:
    @staticmethod
    def proteger_metas_activas() -> list[dict]:
        metas = meta_repo.listar_metas_activas()
        if not metas:
            return []
        adapter = obtener_jupiter_adapter()
        cotizacion = adapter.obtener_precio_sol()
        conversiones = []
        for meta in metas:
            if meta.get("activo_actual") != "SOL":
                continue
            saldo_lamports = int(meta.get("saldo_lamports") or 0)
            precio_referencia = meta.get("precio_referencia")
            if saldo_lamports <= 0 or precio_referencia is None:
                continue

            referencia = Decimal(str(precio_referencia))
            if referencia <= 0 or cotizacion.precio_usd > referencia * (1 - CAIDA_UMBRAL):
                continue

            monto_usdc = adapter.simular_swap_sol_a_usdc(saldo_lamports, cotizacion.precio_usd)
            if monto_usdc <= 0:
                logger.error(
                    "No se protegió la meta %s: el saldo es demasiado pequeño para generar USDC.",
                    meta["id_meta"],
                )
                continue
            try:
                resultado = meta_repo.registrar_conversion_escudo(
                    id_meta=meta["id_meta"],
                    tipo_evento="SOL_A_USDC",
                    precio=cotizacion.precio_usd,
                    origen_precio=cotizacion.origen,
                    monto_entrada=saldo_lamports,
                    monto_salida=monto_usdc,
                )
            except Exception:
                logger.exception(
                    "No se pudo registrar la conversión del escudo para la meta %s.",
                    meta["id_meta"],
                )
                continue
            conversiones.append(resultado)
        return conversiones
