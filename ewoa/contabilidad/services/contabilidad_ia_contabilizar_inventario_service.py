"""
Contabilización inventario con IA (sin motor de parametrización).
"""

# pylint: disable=cyclic-import,duplicate-code,too-many-locals
# pylint: disable=protected-access,broad-exception-caught

from __future__ import annotations

import logging
from typing import Any

from ewoa.contabilidad.errors.errores_contabilidad_metodo_ia import (
    ContabilidadIaCupoAgotadoError,
    ContabilidadIaNoHabilitadaError,
)
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.contabilidad_ia_por_revisar import (
    EstadoContabilidadIaPorRevisarChoices,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import (
    ContabilidadMetodoIa,
    RespaldoSinCupoChoices,
)
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.services.contabilidad_ia_auditoria_service import (
    ContabilidadIaAuditoriaService,
)
from ewoa.contabilidad.services.contabilidad_ia_completar_centro_costo import (
    completar_centro_costo_lineas_inventario,
)
from ewoa.contabilidad.services.contabilidad_ia_cupo_service import (
    ContabilidadIaCupoService,
)
from ewoa.contabilidad.services.contabilidad_ia_inventario_proponer import (
    ContabilidadIaInventarioProponerService,
)
from ewoa.contabilidad.services.contabilidad_ia_mensaje_por_revisar import (
    mensaje_asiento_descuadrado,
    mensaje_cupo_agotado,
    mensaje_desde_fallo_propuesta,
    mensaje_desde_validacion_ia,
    mensaje_umbral_bajo,
    referencia_documento_inventario,
)
from ewoa.contabilidad.services.contabilidad_ia_por_revisar_service import (
    ContabilidadIaPorRevisarService,
)
from ewoa.contabilidad.services.contabilidad_ia_validador import (
    ContabilidadIaValidacionError,
)
from ewoa.contabilidad.services.documento_ct_service import DocumentoCtService
from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
    MotorReglasInventarioV1,
)
from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (
    etiqueta_documento,
)
from ewoa.core.models.evento_cola import EventoCola
from ewoa.inventory.models.documentos import Documento

logger = logging.getLogger(__name__)


class ContabilidadIaContabilizarInventarioService:
    @classmethod
    def contabilizar(  # pylint: disable=too-many-statements
        cls,
        documento: Documento,
        evento: EventoCola | None = None,
        *,
        tipo_comprobante: TipoComprobante,
    ) -> dict[str, Any]:
        from ewoa.contabilidad.services.contabilizar_documento_service import (
            ContabilizarDocumentoService,
        )

        user = ContabilizarDocumentoService._resolver_usuario(documento)
        empresa_id = int(evento.tenant_id) if evento is not None else None
        cfg = ContabilidadMetodoIa.obtener_o_crear()
        try:
            ContabilidadIaCupoService.assert_puede_contabilizar(
                user,
                empresa_id=empresa_id,
            )
        except ContabilidadIaNoHabilitadaError as exc:
            raise ContabilizarDocumentoReglaError(
                "CTBIA_003",
                str((exc.detail or {}).get("errors", [{}])[0].get("message", "")),
            ) from exc
        except ContabilidadIaCupoAgotadoError as exc:
            if cfg.sin_cupo == RespaldoSinCupoChoices.POR_REVISAR:
                ref = referencia_documento_inventario(documento)
                cls._enviar_por_revisar(
                    documento,
                    pregunta=mensaje_cupo_agotado(
                        referencia=ref,
                        modulo="inventario",
                    ),
                )
                return {"procesado": False, "por_revisar": True}
            raise ContabilizarDocumentoReglaError(
                "CTBIA_004",
                "Cupo mensual de contabilización con IA agotado.",
            ) from exc

        try:
            propuesta = ContabilidadIaInventarioProponerService.proponer(
                documento,
                cfg,
            )
        except ContabilizarDocumentoReglaError:
            raise
        except ContabilidadIaValidacionError as exc:
            logger.warning("IA inventario doc=%s validación: %s", documento.pk, exc)
            ref = referencia_documento_inventario(documento)
            cls._enviar_por_revisar(
                documento,
                pregunta=mensaje_desde_validacion_ia(
                    exc,
                    referencia=ref,
                    modulo="inventario",
                ),
                estado=EstadoContabilidadIaPorRevisarChoices.DESCUADRADO,
            )
            return {"procesado": False, "por_revisar": True}
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logger.warning("IA inventario doc=%s fallo: %s", documento.pk, exc)
            ref = referencia_documento_inventario(documento)
            cls._enviar_por_revisar(
                documento,
                pregunta=mensaje_desde_fallo_propuesta(
                    exc,
                    referencia=ref,
                    modulo="inventario",
                ),
                estado=EstadoContabilidadIaPorRevisarChoices.DESCUADRADO,
            )
            return {"procesado": False, "por_revisar": True}

        umbral_ratio = cfg.umbral / 100.0
        conf = propuesta.get("confianza_global")
        conf_f = float(conf) if conf is not None else 0.0
        pregunta = propuesta.get("pregunta_al_contador")
        lineas = propuesta.get("_lineas_propuesta") or []
        lineas = completar_centro_costo_lineas_inventario(
            lineas,
            documento,
            contexto=etiqueta_documento(documento),
        )
        operacion = str(propuesta.get("_operacion") or "")
        aplico_comodin = bool(propuesta.get("_aplico_cuenta_comodin"))

        if conf_f < umbral_ratio and not aplico_comodin:
            cls._auditar(
                documento,
                None,
                propuesta,
                operacion,
                exito=False,
            )
            ref = referencia_documento_inventario(documento)
            cls._enviar_por_revisar(
                documento,
                pregunta=mensaje_umbral_bajo(
                    referencia=ref,
                    confianza_ratio=conf_f,
                    umbral_pct=int(cfg.umbral),
                    observacion_modelo=pregunta,
                    modulo="inventario",
                ),
            )
            return {
                "procesado": False,
                "por_revisar": True,
                "confianza_global": conf_f,
            }

        try:
            MotorReglasInventarioV1._validar_cuadrado(lineas, documento)
        except ContabilizarDocumentoReglaError:
            cls._auditar(documento, None, propuesta, operacion, exito=False)
            ref = referencia_documento_inventario(documento)
            cls._enviar_por_revisar(
                documento,
                pregunta=mensaje_asiento_descuadrado(
                    referencia=ref,
                    modulo="inventario",
                ),
                estado=EstadoContabilidadIaPorRevisarChoices.DESCUADRADO,
            )
            return {"procesado": False, "por_revisar": True}

        documento_ct = ContabilizarDocumentoService._crear_documento_ct(
            user,
            documento,
            tipo_comprobante,
        )
        obs_cabecera = documento_ct.observaciones or ""
        for linea in lineas:
            ContabilizarDocumentoService._adicionar_linea_contable(
                user,
                linea,
                documento_ct.pk,
                MotorReglasInventarioV1.linea_a_payload,
                documento=documento,
                observaciones_cabecera=obs_cabecera,
            )
        DocumentoCtService.cerrar_edicion(user, documento_ct.pk)
        ContabilizarDocumentoService._marcar_documento_interfazado(documento)
        ContabilidadIaCupoService.registrar_movimiento(
            user,
            empresa_id=empresa_id,
            iteraciones=int(propuesta.get("_iteraciones") or 1),
            tokens_entrada=propuesta.get("_tokens_entrada", 0),
            tokens_salida=propuesta.get("_tokens_salida", 0),
        )
        cls._auditar(
            documento,
            documento_ct.pk,
            propuesta,
            operacion,
            exito=True,
        )
        logger.info(
            "IA inventario ok doc_inv=%s documento_ct=%s evento=%s",
            documento.pk,
            documento_ct.pk,
            getattr(evento, "pk", None),
        )
        return {
            "procesado": True,
            "documento_ct_id": documento_ct.pk,
            "lineas": len(lineas),
            "confianza_global": conf_f,
        }

    @staticmethod
    def _auditar(
        documento: Documento,
        documento_ct_id: int | None,
        propuesta: dict[str, Any],
        operacion: str,
        *,
        exito: bool,
    ) -> None:
        ContabilidadIaAuditoriaService.registrar(
            documento_inv_id=documento.pk,
            documento_ct_id=documento_ct_id,
            origen="inventario",
            operacion=operacion,
            resultado=propuesta,
            tokens_entrada=int(propuesta.get("_tokens_entrada") or 0),
            tokens_salida=int(propuesta.get("_tokens_salida") or 0),
            iteraciones=int(propuesta.get("_iteraciones") or 1),
            exito=exito,
        )

    @staticmethod
    def _enviar_por_revisar(
        documento: Documento,
        *,
        pregunta: str | None,
        estado: str = EstadoContabilidadIaPorRevisarChoices.POR_REVISAR,
    ) -> None:
        ContabilidadIaPorRevisarService.registrar_inventario(
            documento,
            pregunta=pregunta,
            estado=estado,
        )
