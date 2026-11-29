"""Scheduler del escudo anti-volatilidad (intervalo de 30 segundos)."""

import logging
from threading import Lock

from apscheduler.schedulers.background import BackgroundScheduler

from app.services.escudo_service import EscudoService

logger = logging.getLogger(__name__)
_scheduler = None
_candado = Lock()


def iniciar_worker() -> BackgroundScheduler:
    global _scheduler
    with _candado:
        if _scheduler and _scheduler.running:
            return _scheduler
        _scheduler = BackgroundScheduler(timezone="UTC")
        _scheduler.add_job(
            _ejecutar_ciclo,
            trigger="interval",
            seconds=30,
            id="escudo-sol-usdc",
            max_instances=1,
            coalesce=True,
        )
        _scheduler.start()
        logger.info("Worker del Escudo iniciado; intervalo de 30 segundos.")
        return _scheduler


def detener_worker() -> None:
    global _scheduler
    with _candado:
        if _scheduler and _scheduler.running:
            _scheduler.shutdown(wait=False)
            logger.info("Worker del Escudo detenido.")
        _scheduler = None


def _ejecutar_ciclo() -> None:
    try:
        resultados = EscudoService.proteger_metas_activas()
        if resultados:
            logger.info("El Escudo convirtió %s metas a USDC.", len(resultados))
    except Exception:
        logger.exception("Falló el ciclo del worker del Escudo.")
