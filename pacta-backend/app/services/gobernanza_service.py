"""Solicitudes de extracción, votación unánime y abandono de metas grupales."""

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_FLOOR

from app.adapters.solana_adapter import SolanaError, obtener_solana_adapter
from app.repositories import extraccion_repo, meta_repo, pago_repo, usuario_repo

logger = logging.getLogger(__name__)
COMISION_ABANDONO = Decimal("0.05")
VOTOS_PERMITIDOS = {"aprobado", "abstencion", "negativo"}
MOTIVOS_SOLICITABLES = {"meta completa", "cancelacion"}


class TransferenciaExtraccionError(RuntimeError):
    """Un depósito no se pudo enviar o registrar de forma confirmada."""


class GobernanzaService:
    @staticmethod
    def crear_extraccion(datos: dict) -> dict:
        id_meta = _texto(datos.get("id_meta"), "id_meta")
        id_solicitante = _texto(datos.get("id_solicitante"), "id_solicitante")
        motivo = _texto(datos.get("motivo"), "motivo")
        if motivo not in MOTIVOS_SOLICITABLES:
            raise ValueError("El motivo debe ser 'meta completa' o 'cancelacion'.")

        meta = meta_repo.obtener_meta(id_meta)
        if not meta or meta.get("estado") != "activo":
            raise ValueError("La meta no existe o no está activa.")
        miembro = meta_repo.obtener_miembro(id_meta, id_solicitante)
        if not miembro or miembro.get("estado") != "activo":
            raise ValueError("El solicitante debe ser miembro activo de la meta.")
        if motivo == "meta completa" and int(meta.get("abonado") or 0) < int(meta["monto"]):
            raise ValueError("La meta aún no alcanzó el monto objetivo.")

        miembros = meta_repo.listar_miembros_activos(id_meta)
        if not miembros:
            raise ValueError("La meta no tiene miembros activos.")
        saldo_sol = int(meta.get("saldo_lamports") or 0)
        saldo_usdc = int(meta.get("saldo_usdc") or 0)
        if saldo_sol <= 0 and saldo_usdc <= 0:
            raise ValueError("La meta no tiene saldo disponible para extraer.")

        return extraccion_repo.crear_extraccion(
            id_meta=id_meta,
            id_solicitante=id_solicitante,
            motivo=motivo,
            cuorum_necesario=len(miembros),
            total=saldo_sol,
            total_usdc=saldo_usdc,
            descripcion=datos.get("descripcion"),
        )

    @staticmethod
    def crear_mensaje_voto(id_extraccion: str, id_usuario: str, voto: str) -> dict:
        id_extraccion = _texto(id_extraccion, "id_extraccion")
        id_usuario = _texto(id_usuario, "id_usuario")
        _validar_voto(voto)
        extraccion = _obtener_extraccion_pendiente(id_extraccion)
        _exigir_miembro_activo(extraccion["id_meta"], id_usuario)
        if any(
            v["id_usuario"] == id_usuario and v.get("estado") != "no voto"
            for v in extraccion_repo.listar_votos(id_extraccion)
        ):
            raise ValueError("El usuario ya registró un voto para esta extracción.")
        fecha_iso = datetime.now(timezone.utc).isoformat()
        mensaje = obtener_solana_adapter().mensaje_voto(
            id_extraccion, id_usuario, voto, fecha_iso
        )
        return {"mensaje": mensaje, "fecha_iso": fecha_iso}

    @staticmethod
    def votar(
        id_extraccion: str, id_usuario: str, voto: str, fecha_iso: str, firma: str
    ) -> dict:
        id_extraccion = _texto(id_extraccion, "id_extraccion")
        id_usuario = _texto(id_usuario, "id_usuario")
        _validar_voto(voto)
        extraccion = _obtener_extraccion_pendiente(id_extraccion)
        _exigir_miembro_activo(extraccion["id_meta"], id_usuario)
        usuario = usuario_repo.obtener_usuario(id_usuario)
        if not usuario or not usuario.get("wallet_verificada_en"):
            raise ValueError("El usuario no tiene una wallet verificada.")
        if not firma:
            raise ValueError("La firma del voto es obligatoria.")
        fecha = _fecha_voto(fecha_iso)
        ahora = datetime.now(timezone.utc)
        if fecha < ahora - timedelta(minutes=5) or fecha > ahora + timedelta(minutes=1):
            raise ValueError("El mensaje de voto expiró; solicita uno nuevo.")

        adapter = obtener_solana_adapter()
        mensaje = adapter.mensaje_voto(id_extraccion, id_usuario, voto, fecha_iso)
        if not adapter.verificar_firma(usuario["wallet"], mensaje, firma):
            raise ValueError("La firma del voto no es válida.")

        resultado = extraccion_repo.registrar_voto(
            id_extraccion=id_extraccion,
            id_usuario=id_usuario,
            voto=voto,
            mensaje=mensaje,
            firma=firma,
        )
        if not resultado:
            raise RuntimeError("Supabase no devolvió la extracción actualizada.")
        if resultado.get("estado") == "aprobada":
            resultado = GobernanzaService.ejecutar_extraccion(id_extraccion)
            _ejecutar_extracciones_aprobadas(extraccion["id_meta"], id_extraccion)
        return resultado

    @staticmethod
    def abandonar_meta(id_meta: str, id_usuario: str) -> dict:
        id_meta = _texto(id_meta, "id_meta")
        id_usuario = _texto(id_usuario, "id_usuario")
        meta = meta_repo.obtener_meta(id_meta)
        if not meta or meta.get("estado") != "activo":
            raise ValueError("La meta no existe o no está activa.")
        if meta.get("tipo") != "grupal":
            raise ValueError("El abandono voluntario solo aplica a metas grupales.")
        miembro = meta_repo.obtener_miembro(id_meta, id_usuario)
        if not miembro or miembro.get("estado") != "activo":
            raise ValueError("El usuario no es miembro activo de esta meta.")

        miembros = meta_repo.listar_miembros_activos(id_meta)
        restantes = [fila for fila in miembros if fila["id_usuario"] != id_usuario]
        pendientes = [
            fila
            for fila in extraccion_repo.listar_extracciones_meta(id_meta)
            if fila.get("estado") == "aprobada"
        ]
        if pendientes:
            raise ValueError("No se puede abandonar mientras se ejecuta otra extracción.")

        usuario_saliente = usuario_repo.obtener_usuario(id_usuario)
        if not usuario_saliente or not usuario_saliente.get("wallet_verificada_en"):
            raise ValueError("El usuario no tiene una wallet verificada.")

        moneda = meta.get("activo_actual", "SOL")
        saldo_sol = int(meta.get("saldo_lamports") or 0)
        saldo_usdc = int(meta.get("saldo_usdc") or 0)
        pesos = {fila["id_usuario"]: 0 for fila in miembros}
        valores_usdc = {fila["id_usuario"]: Decimal(0) for fila in miembros}
        for pago in pago_repo.listar_pagos_meta(id_meta):
            id_aportante = pago.get("id_usuario")
            if pago.get("estado") != "completada" or id_aportante not in pesos:
                continue
            monto_aportado = int(pago["monto"])
            pesos[id_aportante] += monto_aportado
            if moneda == "USDC":
                precio_aporte = pago.get("precio_sol_aporte")
                if precio_aporte is None:
                    raise ValueError(
                        "Falta el precio histórico de un aporte para calcular el reembolso USDC."
                    )
                valores_usdc[id_aportante] += (
                    Decimal(monto_aportado)
                    / Decimal(1_000_000_000)
                    * Decimal(str(precio_aporte))
                    * Decimal(1_000_000)
                )
        peso_total = sum(pesos.values())
        if peso_total:
            saldo_actual = saldo_sol if moneda == "SOL" else saldo_usdc
            parte_saliente = saldo_actual * pesos[id_usuario] // peso_total
        else:
            saldo_actual = saldo_sol if moneda == "SOL" else saldo_usdc
            parte_saliente = saldo_actual // len(miembros)

        if not restantes:
            reembolso_bruto = saldo_actual
            comision = 0
        else:
            if moneda == "SOL":
                aporte_en_activo = pesos[id_usuario]
            else:
                aporte_en_activo = int(
                    valores_usdc[id_usuario].to_integral_value(rounding=ROUND_FLOOR)
                )
            reembolso_bruto = min(aporte_en_activo, parte_saliente)
            comision = min(
                reembolso_bruto,
                int(
                    (Decimal(aporte_en_activo) * COMISION_ABANDONO).to_integral_value(
                        rounding=ROUND_FLOOR
                    )
                ),
            )
        pagos = {}
        if reembolso_bruto - comision > 0:
            pagos[id_usuario] = reembolso_bruto - comision
        if comision:
            por_miembro, sobrante = divmod(comision, len(restantes))
            for indice, fila in enumerate(sorted(restantes, key=lambda item: item["id_usuario"])):
                parte_comision = por_miembro + (1 if indice < sobrante else 0)
                if parte_comision:
                    pagos[fila["id_usuario"]] = pagos.get(fila["id_usuario"], 0) + parte_comision

        destinos = {
            fila["id_usuario"]: _wallet_miembro(fila)
            for fila in miembros
        }
        destinos[id_usuario] = usuario_saliente["wallet"]
        total_salida = sum(pagos.values())
        extraccion = extraccion_repo.crear_extraccion(
            id_meta=id_meta,
            id_solicitante=id_usuario,
            motivo="retiro de un miembro",
            cuorum_necesario=0,
            total=total_salida if moneda == "SOL" else 0,
            total_usdc=total_salida if moneda == "USDC" else 0,
            comision_lamports=comision if moneda == "SOL" else 0,
            comision_usdc=comision if moneda == "USDC" else 0,
            descripcion="Abandono voluntario del miembro.",
        )
        extraccion = extraccion_repo.actualizar_estado_extraccion(
            extraccion["id_extraccion"], "aprobada"
        ) or extraccion
        depositos = [
            {
                "id_extraccion": extraccion["id_extraccion"],
                "id_usuario": beneficiario,
                "cuenta_destino": destinos[beneficiario],
                "activo": moneda,
                "monto": monto,
            }
            for beneficiario, monto in pagos.items()
        ]
        if depositos:
            extraccion_repo.crear_depositos(extraccion["id_extraccion"], depositos)

        salida = meta_repo.registrar_salida_miembro(
            id_meta, id_usuario, extraccion["id_extraccion"]
        )
        if not salida:
            raise RuntimeError("No se pudo registrar la salida del miembro.")
        resultado = GobernanzaService.ejecutar_extraccion(extraccion["id_extraccion"])
        _ejecutar_extracciones_aprobadas(id_meta, extraccion["id_extraccion"])
        return resultado

    @staticmethod
    def ejecutar_extraccion(id_extraccion: str) -> dict:
        extraccion = extraccion_repo.obtener_extraccion(id_extraccion)
        if not extraccion:
            raise ValueError("La extracción no existe.")
        if extraccion.get("estado") == "ejecutada":
            return extraccion
        if extraccion.get("estado") != "aprobada":
            raise ValueError("La extracción aún no cuenta con aprobación unánime.")

        depositos = extraccion_repo.listar_depositos(id_extraccion)
        if not depositos:
            depositos = _crear_depositos_proporcionales(extraccion)
        if not depositos:
            return extraccion_repo.actualizar_estado_extraccion(
                id_extraccion, "ejecutada"
            ) or extraccion
        if any(deposito.get("estado") == "procesando" for deposito in depositos):
            raise TransferenciaExtraccionError(
                "La extracción tiene un depósito en proceso y requiere conciliación."
            )

        adapter = obtener_solana_adapter()
        for deposito in depositos:
            if deposito.get("estado") not in {"pendiente", "procesando"}:
                continue
            tomado = extraccion_repo.marcar_deposito_procesando(
                deposito["id_deposito"]
            )
            if not tomado:
                continue
            try:
                if tomado["activo"] == "SOL":
                    hash_transaccion = adapter.enviar_sol(
                        tomado["cuenta_destino"], int(tomado["monto"])
                    )
                else:
                    hash_transaccion = adapter.enviar_usdc(
                        tomado["cuenta_destino"], int(tomado["monto"])
                    )
            except SolanaError as error:
                _marcar_transferencia_fallida(tomado, id_extraccion, error)
                raise TransferenciaExtraccionError(
                    f"No se pudo transferir el depósito {tomado['id_deposito']}."
                ) from error
            except Exception as error:
                _marcar_transferencia_fallida(tomado, id_extraccion, error)
                raise TransferenciaExtraccionError(
                    f"No se pudo transferir el depósito {tomado['id_deposito']}."
                ) from error

            try:
                confirmado = extraccion_repo.marcar_deposito_completado(
                    tomado["id_deposito"], hash_transaccion
                )
                if not confirmado:
                    raise RuntimeError("Supabase no confirmó el depósito ejecutado.")
            except Exception as error:
                logger.exception(
                    "La transferencia %s se envió, pero no pudo liquidarse en el ledger.",
                    hash_transaccion,
                )
                extraccion_repo.marcar_deposito_error(
                    tomado["id_deposito"], str(error), hash_transaccion=hash_transaccion
                )
                extraccion_repo.actualizar_estado_extraccion(id_extraccion, "error")
                raise TransferenciaExtraccionError(
                    "La transferencia fue enviada, pero requiere conciliación del ledger."
                ) from error

        resultado = extraccion_repo.obtener_extraccion(id_extraccion)
        if resultado and resultado.get("estado") == "error":
            raise TransferenciaExtraccionError(
                "La extracción quedó en estado de error y requiere revisión."
            )
        return resultado or extraccion

    @staticmethod
    def reintentar_extraccion(id_extraccion: str, id_usuario: str) -> dict:
        extraccion = extraccion_repo.obtener_extraccion(id_extraccion)
        if not extraccion:
            raise ValueError("La extracción no existe.")
        if extraccion.get("id_solicitante") != id_usuario:
            raise ValueError("Solo el solicitante puede reintentar esta extracción.")
        if extraccion.get("estado") not in {"error", "aprobada"}:
            raise ValueError("La extracción no está lista para reintentar.")

        depositos = extraccion_repo.listar_depositos(id_extraccion)
        if any(deposito.get("estado") == "procesando" for deposito in depositos):
            raise ValueError("Hay un depósito en proceso; requiere conciliación.")
        if any(
            deposito.get("estado") == "error" and deposito.get("hash_transaccion")
            for deposito in depositos
        ):
            raise ValueError(
                "Hay una transferencia confirmada pendiente de conciliación; no se reintentará automáticamente."
            )
        for deposito in depositos:
            if deposito.get("estado") == "error":
                if not extraccion_repo.reabrir_deposito_fallido(deposito["id_deposito"]):
                    raise RuntimeError(
                        f"No se pudo reabrir el depósito {deposito['id_deposito']}."
                    )

        if extraccion.get("estado") == "error":
            aprobada = extraccion_repo.actualizar_estado_extraccion(
                id_extraccion, "aprobada"
            )
            if not aprobada:
                raise RuntimeError("No se pudo reabrir la extracción para reintentar.")
        resultado = GobernanzaService.ejecutar_extraccion(id_extraccion)
        _ejecutar_extracciones_aprobadas(extraccion["id_meta"], id_extraccion)
        return resultado


def _crear_depositos_proporcionales(extraccion: dict) -> list[dict]:
    meta = meta_repo.obtener_meta(extraccion["id_meta"])
    if not meta:
        raise ValueError("La meta asociada a la extracción no existe.")
    miembros = meta_repo.listar_miembros_activos(extraccion["id_meta"])
    if not miembros:
        raise ValueError("La meta no tiene miembros activos para recibir el saldo.")

    moneda = meta.get("activo_actual", "SOL")
    total = int(meta.get("saldo_lamports") or 0) if moneda == "SOL" else int(meta.get("saldo_usdc") or 0)
    if total <= 0:
        raise ValueError("La meta no tiene saldo disponible para extraer.")
    pesos = {
        fila["id_usuario"]: pago_repo.total_aportado(
            extraccion["id_meta"], fila["id_usuario"]
        )
        for fila in miembros
    }
    asignaciones = _distribuir(total, pesos)
    depositos = []
    for miembro in miembros:
        monto = asignaciones.get(miembro["id_usuario"], 0)
        if monto <= 0:
            continue
        depositos.append(
            {
                "id_extraccion": extraccion["id_extraccion"],
                "id_usuario": miembro["id_usuario"],
                "cuenta_destino": _wallet_miembro(miembro),
                "activo": moneda,
                "monto": monto,
            }
        )
    return extraccion_repo.crear_depositos(extraccion["id_extraccion"], depositos) if depositos else []


def _ejecutar_extracciones_aprobadas(id_meta: str, excluir: str) -> None:
    for extraccion in extraccion_repo.listar_extracciones_meta(id_meta):
        id_extraccion = extraccion["id_extraccion"]
        if id_extraccion != excluir and extraccion.get("estado") == "aprobada":
            GobernanzaService.ejecutar_extraccion(id_extraccion)


def _distribuir(total: int, pesos: dict[str, int]) -> dict[str, int]:
    if total <= 0 or not pesos:
        return {}
    pesos_positivos = {usuario: max(int(peso), 0) for usuario, peso in pesos.items()}
    if sum(pesos_positivos.values()) == 0:
        pesos_positivos = {usuario: 1 for usuario in pesos}
    suma_pesos = sum(pesos_positivos.values())
    asignaciones = {
        usuario: total * peso // suma_pesos
        for usuario, peso in pesos_positivos.items()
    }
    sobrante = total - sum(asignaciones.values())
    orden = sorted(
        pesos_positivos,
        key=lambda usuario: (-(total * pesos_positivos[usuario] % suma_pesos), usuario),
    )
    for usuario in orden[:sobrante]:
        asignaciones[usuario] += 1
    return asignaciones


def _marcar_transferencia_fallida(deposito: dict, id_extraccion: str, error: Exception) -> None:
    logger.exception(
        "Falló el envío del depósito %s de la extracción %s.",
        deposito["id_deposito"],
        id_extraccion,
    )
    extraccion_repo.marcar_deposito_error(
        deposito["id_deposito"],
        str(error),
        hash_transaccion=getattr(error, "hash_transaccion", None),
    )
    extraccion_repo.actualizar_estado_extraccion(id_extraccion, "error")


def _obtener_extraccion_pendiente(id_extraccion: str) -> dict:
    extraccion = extraccion_repo.obtener_extraccion(id_extraccion)
    if not extraccion:
        raise ValueError("La extracción no existe.")
    if extraccion.get("estado") != "pendiente":
        raise ValueError("La extracción ya no admite votos.")
    return extraccion


def _exigir_miembro_activo(id_meta: str, id_usuario: str) -> dict:
    miembro = meta_repo.obtener_miembro(id_meta, id_usuario)
    if not miembro or miembro.get("estado") != "activo":
        raise ValueError("El usuario no es miembro activo de la meta.")
    return miembro


def _wallet_miembro(miembro: dict) -> str:
    usuario = miembro.get("usuario")
    if isinstance(usuario, list):
        usuario = usuario[0] if usuario else None
    wallet = usuario.get("wallet") if isinstance(usuario, dict) else None
    if not wallet:
        raise RuntimeError(f"No se encontró la wallet del miembro {miembro['id_usuario']}.")
    return wallet


def _validar_voto(voto: str) -> None:
    if not isinstance(voto, str) or voto not in VOTOS_PERMITIDOS:
        raise ValueError("El voto debe ser aprobado, abstencion o negativo.")


def _fecha_voto(valor: str) -> datetime:
    if not isinstance(valor, str):
        raise ValueError("fecha_iso es obligatoria.")
    try:
        fecha = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("fecha_iso debe ser una fecha ISO-8601 válida.") from error
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha.astimezone(timezone.utc)


def _texto(valor, nombre: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ValueError(f"{nombre} es obligatorio.")
    return valor.strip()
