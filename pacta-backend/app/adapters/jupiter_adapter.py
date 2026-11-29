"""Precio de SOL y swap SOL <-> USDC del Escudo. No usa Jupiter (no tiene liquidez en devnet).

  * Precio SOL/USD: oráculo Pyth vía Hermes (HTTP); si falla, CoinGecko como respaldo.
  * Swap: simulado. Convierte montos con ese precio y el libro mayor se actualiza
    con meta_repo.registrar_conversion_escudo.
  * Modo demo: se puede fijar un precio manual para forzar subidas o bajadas.

Uso: obtener_jupiter_adapter().obtener_precio_sol()

Variables de entorno:
    PYTH_HERMES_URL          por defecto https://hermes.pyth.network
    PYTH_API_KEY             opcional; se envía como "Authorization: Bearer <clave>"
    COINGECKO_URL            por defecto https://api.coingecko.com/api/v3
    PERMITIR_PRECIO_MANUAL   "true" para habilitar el precio manual (solo demo; nunca en producción)
"""

import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import ROUND_FLOOR, Decimal
from functools import lru_cache
from typing import Optional

import httpx

PYTH_HERMES_URL = "https://hermes.pyth.network"
PYTH_FEED_SOL_USD = "ef0d8b6fda2ceba41da15d4095d1da392a0d2f8ed0c6c7bc0f4cfac8c280b56d"
PYTH_ANTIGUEDAD_MAXIMA_SEGUNDOS = 120
COINGECKO_URL = "https://api.coingecko.com/api/v3"
LAMPORTS_POR_SOL = 1_000_000_000
MICRO_USDC_POR_USDC = 1_000_000
TIMEOUT_SEGUNDOS = 10.0


class PrecioNoDisponibleError(Exception):
    pass


class PrecioManualDeshabilitadoError(Exception):
    pass


@dataclass(frozen=True)
class CotizacionSol:
    precio_usd: Decimal
    origen: str  # 'pyth' | 'coingecko' | 'manual' (mismos valores que el enum origen_precio)
    obtenida_en: datetime


class JupiterAdapter:
    """Precio de SOL y swap del Escudo. En el MVP el swap es simulado; la interfaz queda lista
    para enchufar un swap real (Jupiter u otro) sin cambiar a quien lo usa.
    """

    def __init__(self):
        self._precio_manual: Optional[Decimal] = None
        self._candado = threading.Lock()

    @staticmethod
    def precio_manual_habilitado() -> bool:
        return os.environ.get("PERMITIR_PRECIO_MANUAL", "").lower() == "true"

    def fijar_precio_manual(self, precio_usd: Optional[Decimal]) -> None:
        """Fija (o borra con None) el precio de SOL para la demo. Requiere PERMITIR_PRECIO_MANUAL=true."""
        if not self.precio_manual_habilitado():
            raise PrecioManualDeshabilitadoError("El precio manual está deshabilitado")
        if precio_usd is not None and Decimal(precio_usd) <= 0:
            raise ValueError("El precio debe ser mayor a 0")
        with self._candado:
            self._precio_manual = None if precio_usd is None else Decimal(precio_usd)

    def obtener_precio_sol(self) -> CotizacionSol:
        """Precio actual de SOL en USD: manual (si está activo), Pyth o, si falla, CoinGecko."""
        ahora = datetime.now(timezone.utc)
        with self._candado:
            manual = self._precio_manual
        if manual is not None and self.precio_manual_habilitado():
            return CotizacionSol(precio_usd=manual, origen="manual", obtenida_en=ahora)
        errores = []
        for origen, consultar in (("pyth", _precio_pyth), ("coingecko", _precio_coingecko)):
            try:
                return CotizacionSol(precio_usd=_positivo(consultar()), origen=origen, obtenida_en=ahora)
            except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, PrecioNoDisponibleError) as error:
                errores.append(f"{origen}: {error}")
        raise PrecioNoDisponibleError("No se pudo obtener el precio de SOL (" + "; ".join(errores) + ")")

    @staticmethod
    def simular_swap_sol_a_usdc(lamports: int, precio_usd: Decimal) -> int:
        """Devuelve los micro-USDC que se obtienen por `lamports` al precio dado (redondeo hacia abajo)."""
        _validar(lamports, precio_usd)
        usdc = Decimal(lamports) / LAMPORTS_POR_SOL * Decimal(precio_usd)
        return int((usdc * MICRO_USDC_POR_USDC).to_integral_value(rounding=ROUND_FLOOR))

    @staticmethod
    def simular_swap_usdc_a_sol(micro_usdc: int, precio_usd: Decimal) -> int:
        """Devuelve los lamports que se obtienen por `micro_usdc` al precio dado (redondeo hacia abajo)."""
        _validar(micro_usdc, precio_usd)
        sol = Decimal(micro_usdc) / MICRO_USDC_POR_USDC / Decimal(precio_usd)
        return int((sol * LAMPORTS_POR_SOL).to_integral_value(rounding=ROUND_FLOOR))


@lru_cache(maxsize=1)
def obtener_jupiter_adapter() -> JupiterAdapter:
    """Instancia única: el precio manual de la demo vive en ella."""
    return JupiterAdapter()


def _precio_pyth() -> Decimal:
    url = os.environ.get("PYTH_HERMES_URL", PYTH_HERMES_URL).rstrip("/") + "/v2/updates/price/latest"
    clave = os.environ.get("PYTH_API_KEY")
    encabezados = {"Authorization": f"Bearer {clave}"} if clave else {}
    respuesta = httpx.get(
        url,
        params={"ids[]": PYTH_FEED_SOL_USD, "parsed": "true"},
        headers=encabezados,
        timeout=TIMEOUT_SEGUNDOS,
    )
    respuesta.raise_for_status()
    precio = respuesta.json()["parsed"][0]["price"]
    antiguedad = time.time() - int(precio["publish_time"])
    if antiguedad > PYTH_ANTIGUEDAD_MAXIMA_SEGUNDOS:
        raise PrecioNoDisponibleError(f"precio de Pyth desactualizado ({int(antiguedad)} s)")
    return Decimal(precio["price"]).scaleb(int(precio["expo"]))


def _precio_coingecko() -> Decimal:
    url = os.environ.get("COINGECKO_URL", COINGECKO_URL).rstrip("/") + "/simple/price"
    respuesta = httpx.get(url, params={"ids": "solana", "vs_currencies": "usd"}, timeout=TIMEOUT_SEGUNDOS)
    respuesta.raise_for_status()
    return Decimal(str(respuesta.json()["solana"]["usd"]))


def _positivo(precio: Decimal) -> Decimal:
    if precio <= 0:
        raise PrecioNoDisponibleError("precio no positivo")
    return precio


def _validar(monto: int, precio_usd: Decimal) -> None:
    if monto < 0:
        raise ValueError("El monto no puede ser negativo")
    if Decimal(precio_usd) <= 0:
        raise ValueError("El precio debe ser mayor a 0")
