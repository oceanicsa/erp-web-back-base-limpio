"""Interpreta con OceanicIA (/informe/analisis) y aplica servicios del wizard."""

from __future__ import annotations

import logging
from typing import Any

from django.db import transaction

from ewoa.core.tenant_transaction import resolve_tenant_db_alias
from ewoa.core.errors.errores_parametrizacion_inicial import (
    ParametrizacionSinEmpresaError,
)
from ewoa.core.services.parametrizacion_agente.catalogo import (
    CATALOGO,
    catalogo_para_nefer,
)
from ewoa.core.services.parametrizacion_agente.contrato import (
    acciones_iguales,
    filtrar_acciones,
    normalizar_respuesta,
    resolver_tarifas_inc,
)
from ewoa.core.services.parametrizacion_agente.cupo import limite_interacciones
from ewoa.core.services.parametrizacion_agente.dispatcher import (
    despachar,
    mensaje_excepcion,
)
from ewoa.core.services.parametrizacion_agente.estado import (
    completo,
    fusionar_estado,
    hidratar,
    resumen_desde_estado,
)
from ewoa.core.services.parametrizacion_agente.guia import (
    construir_progreso,
    detectar_paso_a_reabrir,
    es_confirmacion_usuario,
    es_rechazo_propuesta_pendiente,
    humanizar_mensaje_asistente,
    intentar_respuesta_local,
    mensaje_reabrir_paso,
    texto_bienvenida_con_progreso,
)
from ewoa.core.services.parametrizacion_agente.repositorio import (
    ROL_ASISTENTE,
    ROL_USUARIO,
    ParametrizacionAgenteRepo,
)
from ewoa.core.services.parametrizacion_agente.textos import (
    TEXTO_ACLARACION,
    TEXTO_CAMBIAR,
    TEXTO_CERRADA,
    TEXTO_ERROR_NEFER,
    TEXTO_FALTA_PARA_CERRAR,
    TEXTO_SIN_PROPUESTA,
    texto_cupo,
    texto_error_aplicar,
    texto_feedback,
)
from ewoa.ia.errors.errores_ia import IaError
from ewoa.ia.services.parametrizacion_ia_client import ParametrizacionIaClient

logger = logging.getLogger(__name__)

HISTORIAL_MAX = 12


class ParametrizacionAgenteOrquestador:
    def __init__(self, repo=None, cliente=None):
        self.repo = repo or ParametrizacionAgenteRepo
        self.cliente = cliente or ParametrizacionIaClient

    def consultar_en_curso(self, user) -> dict[str, Any]:
        """No crea sesión. True solo si ya hay conversación guardada."""
        sesion = self.repo.obtener_en_curso(user)
        if sesion is None or not self.repo.tiene_mensajes(sesion):
            return {"sesion_en_curso": False}
        return {"sesion_en_curso": True, "sesion_id": sesion.pk}

    def obtener_vista(self, user, request) -> dict[str, Any]:
        sesion = self._sesion(user)
        snapshot = hidratar(user, request)
        self._bienvenida(sesion, snapshot)
        return self._respuesta(sesion, snapshot, user)

    def procesar_mensaje(self, user, request, mensaje: str) -> dict[str, Any]:
        texto = (mensaje or "").strip()
        sesion = self._sesion(user)
        snapshot = hidratar(user, request)
        self._bienvenida(sesion, snapshot)
        self.repo.agregar_mensaje(sesion, ROL_USUARIO, texto, {})
        limite = limite_interacciones(self._empresa_id(user))
        if int(sesion.interacciones_usadas or 0) >= limite:
            self._decir(sesion, texto_cupo(sesion.interacciones_usadas, limite))
            return self._respuesta(sesion, snapshot, user)

        slots_previos = self.repo.slots(sesion)
        pendiente = (slots_previos.get("propuesta_pendiente") or {}).get(
            "actions"
        ) or []
        if pendiente:
            if es_confirmacion_usuario(texto):
                return self._ejecutar(sesion, user, request, pendiente, "")
            if es_rechazo_propuesta_pendiente(texto):
                slots_previos["propuesta_pendiente"] = None
                self.repo.guardar_slots(sesion, slots_previos)
                pendiente = []

        estado_turno = fusionar_estado(snapshot, self.repo.slots(sesion))
        reabrir = detectar_paso_a_reabrir(texto, estado_turno)
        if reabrir:
            slots_previos["en_revision"] = reabrir
            slots_previos["propuesta_pendiente"] = None
            self.repo.guardar_slots(sesion, slots_previos)
            self._decir_asistente(
                sesion,
                snapshot,
                mensaje_reabrir_paso(reabrir),
            )
            return self._respuesta(sesion, snapshot, user)

        local = intentar_respuesta_local(texto, estado_turno, snapshot)
        if local is not None:
            respuesta = normalizar_respuesta(local)
            return self._aplicar_interpretacion(
                sesion, user, request, snapshot, respuesta
            )

        if self.repo.consumir_interaccion(sesion, limite) is None:
            self._decir(sesion, texto_cupo(sesion.interacciones_usadas, limite))
            return self._respuesta(sesion, snapshot, user)
        try:
            crudo = self.cliente.interpretar(
                self._payload_ia(sesion, snapshot, texto, user, estado_turno)
            )
            respuesta = normalizar_respuesta(crudo)
        except (IaError, ValueError) as exc:
            logger.warning("IA parametrización (informe/analisis): %s", exc)
            self.repo.reembolsar_interaccion(sesion)
            self._decir(sesion, TEXTO_ERROR_NEFER, {"error": True})
            return self._respuesta(sesion, snapshot, user)

        return self._aplicar_interpretacion(sesion, user, request, snapshot, respuesta)

    def confirmar(self, user, request, aceptar: bool) -> dict[str, Any]:
        sesion = self._sesion(user)
        snapshot = hidratar(user, request)
        if not aceptar:
            slots = self.repo.slots(sesion)
            slots["propuesta_pendiente"] = None
            self.repo.guardar_slots(sesion, slots)
            self._decir(sesion, TEXTO_CAMBIAR)
            return self._respuesta(sesion, snapshot, user)
        acciones = self.repo.tomar_propuesta_pendiente(sesion)
        if not acciones:
            self._decir(sesion, TEXTO_SIN_PROPUESTA)
            return self._respuesta(sesion, snapshot, user)
        return self._ejecutar(sesion, user, request, acciones, "")

    def finalizar(self, user, request) -> dict[str, Any]:
        sesion = self._sesion(user)
        snapshot = hidratar(user, request)
        estado = fusionar_estado(snapshot, self.repo.slots(sesion))
        if not completo(estado):
            self._decir(sesion, TEXTO_FALTA_PARA_CERRAR)
            return self._respuesta(sesion, snapshot, user)
        self.repo.finalizar(sesion)
        self._decir(sesion, TEXTO_CERRADA)
        return self._respuesta(sesion, snapshot, user)

    def _aplicar_interpretacion(
        self, sesion, user, request, snapshot, respuesta: dict[str, Any]
    ) -> dict[str, Any]:
        validas, avisos = filtrar_acciones(
            respuesta["proposed_actions"], respuesta["extractions"]
        )
        validas, avisos_inc = resolver_tarifas_inc(
            validas, snapshot.get("tarifas_inc") or []
        )
        avisos = avisos + avisos_inc
        slots = self.repo.slots(sesion)
        pendiente = (slots.get("propuesta_pendiente") or {}).get("actions") or []
        if _puede_confirmar_pendiente(respuesta, pendiente):
            if not validas or acciones_iguales(validas, pendiente):
                return self._ejecutar(
                    sesion, user, request, pendiente, respuesta["message"]
                )
        if not validas:
            self._decir_asistente(
                sesion,
                snapshot,
                _texto_sin_accion(respuesta["message"], avisos),
            )
            slots["propuesta_pendiente"] = None
            self.repo.guardar_slots(sesion, slots)
            return self._respuesta(sesion, snapshot, user)

        slots["propuesta_pendiente"] = {"actions": validas}
        self.repo.guardar_slots(sesion, slots)
        self._decir_asistente(
            sesion,
            snapshot,
            _texto_sin_accion(respuesta["message"], avisos),
            {"propuesta": validas},
        )
        return self._respuesta(sesion, snapshot, user)

    def _ejecutar(
        self,
        sesion,
        user,
        request,
        acciones: list[dict[str, Any]],
        prefijo: str,
    ) -> dict[str, Any]:
        slots = self.repo.slots(sesion)
        hechos: list[str] = []
        db_alias = resolve_tenant_db_alias(user)
        try:
            with transaction.atomic(using=db_alias):
                for indice, accion in enumerate(acciones):
                    try:
                        resultado = _ejecutar_una(user, request, accion)
                    except Exception as exc:
                        logger.warning(
                            "Parametrización agente no aplicada (%s): %s",
                            accion.get("action"),
                            exc,
                        )
                        slots["propuesta_pendiente"] = {
                            "actions": acciones[indice:]
                        }
                        self.repo.guardar_slots(sesion, slots)
                        detalle = texto_error_aplicar(mensaje_excepcion(exc))
                        texto = _unir(prefijo, hechos, detalle)
                        self._decir(
                            sesion,
                            texto,
                            {"error": True, "aplicadas": hechos},
                        )
                        snapshot = _hidratar_o(user, request)
                        return self._respuesta(sesion, snapshot, user)
                    _marcar_slot(slots, accion)
                    hechos.append(texto_feedback(accion, resultado))
                slots["propuesta_pendiente"] = None
                self.repo.guardar_slots(sesion, slots)
        except Exception:
            logger.exception("Fallo transaccional al aplicar propuesta")
            raise
        self._decir(sesion, _unir(prefijo, hechos, ""), {"aplicadas": hechos})
        snapshot = _hidratar_o(user, request)
        return self._respuesta(sesion, snapshot, user)

    def _respuesta(self, sesion, snapshot: dict[str, Any], user) -> dict[str, Any]:
        slots = self.repo.slots(sesion)
        if isinstance(snapshot, dict):
            estado = fusionar_estado(snapshot, slots)
        else:
            estado = {}
        listo = bool(estado) and completo(estado)
        progreso = construir_progreso(estado) if estado else construir_progreso({})
        limite = limite_interacciones(self._empresa_id(user))
        usadas = int(sesion.interacciones_usadas or 0)
        fe = (estado.get("facturacion_electronica") or {}).get("valor_aplicado")
        return {
            "sesion_id": sesion.pk,
            "estado": sesion.estado,
            "mensajes": self.repo.listar_mensajes(sesion),
            "propuesta_pendiente": slots.get("propuesta_pendiente"),
            "puede_confirmar": bool(
                (slots.get("propuesta_pendiente") or {}).get("actions")
            ),
            "cupo": {
                "usadas": usadas,
                "limite": limite,
                "agotado": usadas >= limite,
            },
            "completo": listo,
            "resumen": resumen_desde_estado(estado) if listo else None,
            "mostrar_panel_fe": listo and fe is True,
            "estado_slots": estado,
            "progreso": progreso,
        }

    def _sesion(self, user):
        return self.repo.obtener_o_crear_en_curso(user)

    def _bienvenida(self, sesion, snapshot: dict[str, Any]) -> None:
        if self.repo.tiene_mensajes(sesion):
            return
        estado = fusionar_estado(snapshot, self.repo.slots(sesion))
        progreso = construir_progreso(estado)
        self._decir(
            sesion,
            texto_bienvenida_con_progreso(snapshot, progreso),
            {"tipo": "bienvenida"},
        )

    def _decir(self, sesion, contenido: str, metadata: dict[str, Any] | None = None):
        texto = (contenido or "").strip()
        if not texto:
            return
        self.repo.agregar_mensaje(sesion, ROL_ASISTENTE, texto, metadata or {})

    def _decir_asistente(
        self,
        sesion,
        snapshot: dict[str, Any],
        contenido: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        estado = fusionar_estado(snapshot, self.repo.slots(sesion))
        progreso = construir_progreso(estado)
        paso = progreso.get("paso_actual") or {}
        meta = dict(metadata or {})
        if paso.get("id"):
            meta["paso_id"] = paso["id"]
            meta["paso_orden"] = paso.get("orden")
        self._decir(
            sesion,
            humanizar_mensaje_asistente(contenido, progreso),
            meta,
        )

    def _payload_ia(
        self, sesion, snapshot, mensaje: str, user, estado: dict[str, Any]
    ) -> dict[str, Any]:
        historial = self.repo.listar_mensajes(sesion)[-HISTORIAL_MAX:]
        return {
            "mensaje": mensaje,
            "historial": [
                {"rol": item["rol"], "contenido": item["contenido"]}
                for item in historial
            ],
            "session_id": sesion.pk,
            "empresa_id": self._empresa_id(user),
            "usuario_id": int(user.pk),
            "estado": estado,
            "catalogo_acciones": catalogo_para_nefer(),
            "tarifas_inc": snapshot.get("tarifas_inc") or [],
            "progreso": construir_progreso(estado),
        }

    @staticmethod
    def _empresa_id(user) -> int:
        empresa_id = getattr(user, "empresa_id", None)
        if not empresa_id:
            raise ParametrizacionSinEmpresaError()
        return int(empresa_id)


def _puede_confirmar_pendiente(
    respuesta: dict[str, Any], pendiente: list[dict[str, Any]]
) -> bool:
    if not respuesta["confirma_pendiente"] or not pendiente:
        return False
    bajos = {
        item["slot"]
        for item in respuesta["extractions"]
        if item["confidence"] == "low"
    }
    slots_pendiente = {
        CATALOGO[accion["action"]]["slot"]
        for accion in pendiente
        if accion.get("action") in CATALOGO
    }
    return not bool(bajos & slots_pendiente)


def _ejecutar_una(user, request, accion: dict[str, Any]) -> dict[str, Any]:
    spec = CATALOGO[accion["action"]]
    if spec.get("sesion"):
        return {"omitido": True}
    return despachar(user, request, accion)


def _marcar_slot(slots: dict[str, Any], accion: dict[str, Any]) -> None:
    spec = CATALOGO[accion["action"]]
    slot = spec["slot"]
    confirmados = dict(slots.get("confirmados") or {})
    confirmados[slot] = True
    slots["confirmados"] = confirmados
    if spec.get("sesion"):
        omitidos = dict(slots.get("omitidos") or {})
        omitidos[slot] = True
        slots["omitidos"] = omitidos
    if slots.get("en_revision") == slot:
        slots["en_revision"] = None


def _texto_sin_accion(mensaje: str, avisos: list[str]) -> str:
    ocultos = {
        "accion_fuera_de_whitelist",
        "parametro_invalido",
        "parametro_requerido",
        "confianza_baja",
        "inc_sin_tarifa",
        "inc_tarifa_invalida",
    }
    extras = [aviso for aviso in avisos if aviso not in ocultos]
    partes = [mensaje.strip()]
    if "confianza_baja" in avisos:
        partes.append(TEXTO_ACLARACION)
    if "inc_sin_tarifa" in avisos:
        partes.append(
            "Para activar el impuesto al consumo indica el porcentaje "
            "de tarifa (por ejemplo 8)."
        )
    if "inc_tarifa_invalida" in avisos:
        partes.append(
            "La tarifa de impuesto al consumo indicada no existe en tu "
            "empresa. Elige un porcentaje del catálogo."
        )
    partes.extend(extras)
    return "\n\n".join(parte for parte in partes if parte)


def _unir(prefijo: str, hechos: list[str], cierre: str) -> str:
    partes = [prefijo.strip(), *hechos, cierre.strip()]
    return "\n\n".join(parte for parte in partes if parte)


def _hidratar_o(user, request) -> dict[str, Any]:
    try:
        return hidratar(user, request)
    except Exception:
        logger.exception("No se pudo releer la parametrización")
        return {}
