"""
Servicio de orquestación para Consultas DIAN.

Flujo por consulta:
    1. Validar permiso (view_plandecuentas)
    2. Obtener credenciales desde BD (ConsultasDianConfigService)
    3. Validar NIT empresa (endpoints tercero)
    4. Validar/deserializar datos del request
    5. Llamar RPAConsultasDianService
    6. Normalizar respuesta RPA
    7. Enviar por correo si se solicitó
"""

from __future__ import annotations

import logging
import time
from typing import Callable

from rest_framework.exceptions import ValidationError

from ewoa.common.services.email_user_errors import registrar_fallo_envio_correo
from ewoa.contabilidad.constants.consultas_dian import (
    TIPO_RESPUESTA_JSON,
    TIPO_RESPUESTA_PDF,
)
from ewoa.contabilidad.errors.errores_consultas_dian import (
    MENSAJE_CONSULTA_EXITOSA,
    MENSAJE_CORREO_CONSULTA_OK,
    MENSAJE_CORREO_ENVIADO,
    MENSAJE_PDF_NO_ENCONTRADO_RUT,
    ConsultasDianDatosInvalidosError,
    ConsultasDianEmailError,
    ConsultasDianPermissionError,
    ConsultasDianRpaAutomationError,
    ConsultasDianRpaConnectionError,
    mensaje_pdf_no_encontrado_formulario,
    mensaje_pdf_no_encontrado_recibo_pago,
    mensaje_pdf_no_encontrado_renta,
)
from ewoa.contabilidad.serializers.consultas_dian import (
    ConsultasDianFormulariosSerializer,
    ConsultasDianObligacionesSerializer,
    ConsultasDianReciboPagoSerializer,
    ConsultasDianRentaSerializer,
    ConsultasDianRutSerializer,
    ConsultasDianVencimientosSerializer,
)
from ewoa.contabilidad.services.consultas_dian_config_service import (
    ConsultasDianConfigService,
)
from ewoa.contabilidad.services.consultas_dian_correo_service import (
    ConsultasDianCorreoService,
)
from ewoa.contabilidad.services.consultas_dian_quota_service import (
    ConsultasDianQuotaService,
)
from ewoa.contabilidad.services.rpa_consultas_dian_service import (
    RPAConsultasDianService,
)

logger = logging.getLogger(__name__)


class ConsultasDianService:
    """Orquestación de todas las consultas DIAN."""

    # ──────────────────────────────────────────────────────────────────
    # Helpers privados
    # ──────────────────────────────────────────────────────────────────

    @staticmethod
    def _validar_permiso_admin(user) -> None:
        if not user or not user.is_authenticated:
            raise ConsultasDianPermissionError()
        if not (
            getattr(user, "is_staff", False) or getattr(user, "is_superuser", False)
        ):
            raise ConsultasDianPermissionError()

    @staticmethod
    def _validar_permiso(user) -> None:
        ConsultasDianService._validar_permiso_admin(user)

    @staticmethod
    def _nit_empresa(user) -> str:
        try:
            nit = str(user.empresa.nit or "").strip()
        except AttributeError:
            nit = ""
        if not nit:
            from ewoa.contabilidad.errors.errores_consultas_dian import (
                ConsultasDianDatoRequeridoError,
            )

            raise ConsultasDianDatoRequeridoError(
                "nit",
                "El NIT de la empresa no está configurado. Complételo en la configuración de la empresa.",
            )
        return nit

    @staticmethod
    def _resolver_nit(user, config) -> str:
        """NIT guardado en config DIAN o, si vacío, NIT de la empresa."""
        nit = (getattr(config, "nit_tercero", None) or "").strip()
        if nit:
            return nit
        return ConsultasDianService._nit_empresa(user)

    @staticmethod
    def _deserializar(serializer_class, data: dict) -> dict:
        """Valida data con el serializer y devuelve datos limpios o lanza error tipado."""
        ser = serializer_class(data=data)
        if not ser.is_valid():
            errores = ser.errors
            primer_campo, primer_msg_lista = next(iter(errores.items()))
            primer_msg = (
                primer_msg_lista[0]
                if isinstance(primer_msg_lista, list)
                else str(primer_msg_lista)
            )
            raise ConsultasDianDatosInvalidosError(
                str(primer_msg),
                field=primer_campo,
            )
        return ser.validated_data

    @staticmethod
    def _respuesta_tiene_pdf(rpa_data: dict) -> bool:
        """True si la respuesta RPA incluye al menos un PDF en base64."""
        pdf_base64 = (
            rpa_data.get("pdfBase64") or rpa_data.get("pdf_base64") or ""
        ).strip()
        if pdf_base64:
            return True
        for item in rpa_data.get("pdfs") or []:
            b64 = (item.get("pdfBase64") or item.get("pdf_base64") or "").strip()
            if b64:
                return True
        return False

    @staticmethod
    def _exigir_pdf_o_error(rpa_data: dict, mensaje: str) -> None:
        if ConsultasDianService._respuesta_tiene_pdf(rpa_data):
            return
        raise ConsultasDianRpaAutomationError(message=mensaje)

    @staticmethod
    def _normalizar_respuesta_pdf(rpa_data: dict, mensaje: str) -> dict:
        """Normaliza respuesta RPA para endpoints que devuelven PDF."""
        pdfs_raw = rpa_data.get("pdfs", [])
        pdfs = [
            {
                "pdf_base64": p.get("pdfBase64") or p.get("pdf_base64") or "",
                "file_name": p.get("fileName") or p.get("file_name") or "",
                "concepto": p.get("concepto", ""),
                "numero_documento": p.get("numeroDocumento")
                or p.get("numero_documento", ""),
                "anio": p.get("anio", ""),
                "periodo": p.get("periodo", ""),
                "fecha_limite": p.get("fechaLimite") or p.get("fecha_limite", ""),
                "total_pagar": p.get("totalPagar") or p.get("total_pagar", ""),
            }
            for p in pdfs_raw
        ]
        pdf_base64 = rpa_data.get("pdfBase64") or rpa_data.get("pdf_base64") or ""
        file_name = rpa_data.get("fileName") or rpa_data.get("file_name") or ""
        if not pdf_base64 and pdfs:
            pdf_base64 = pdfs[0]["pdf_base64"]
            file_name = pdfs[0]["file_name"] or file_name
        return {
            "message": mensaje,
            "data": {
                "tipo_respuesta": TIPO_RESPUESTA_PDF,
                "pdf_base64": pdf_base64,
                "file_name": file_name,
                "pdfs": pdfs,
                "cantidad": rpa_data.get("cantidad", 1 if not pdfs else len(pdfs)),
            },
        }

    @staticmethod
    def _normalizar_respuesta_json(
        rpa_data: dict, mensaje: str, campo_lista: str
    ) -> dict:
        """Normaliza respuesta RPA para endpoints que devuelven JSON (obligaciones/vencimientos)."""
        registros = rpa_data.get(campo_lista, [])
        return {
            "message": mensaje,
            "data": {
                "tipo_respuesta": TIPO_RESPUESTA_JSON,
                "registros": registros,
                "total_registros": rpa_data.get("totalRegistros", len(registros)),
            },
        }

    @staticmethod
    def _correo_destino(params: dict, config) -> str:
        """Correo del request o, si no viene, el de la configuración."""
        return (params.get("correo_electronico") or "").strip() or (
            config.correo_electronico or ""
        ).strip()

    @staticmethod
    def _adjuntos_correo_desde_data_pdf(data: dict) -> list[dict] | None:
        """Construye adjuntos SES desde pdf_base64 o lista pdfs[] de la respuesta."""
        import base64

        adjuntos: list[dict] = []
        for item in data.get("pdfs") or []:
            b64 = (item.get("pdf_base64") or "").strip()
            if not b64:
                continue
            nombre = (item.get("file_name") or "documento.pdf").strip()
            if not nombre.lower().endswith(".pdf"):
                nombre = f"{nombre}.pdf"
            adjuntos.append(
                {
                    "filename": nombre,
                    "content_type": "application/pdf",
                    "content_base64": b64,
                }
            )

        if adjuntos:
            return adjuntos

        b64 = (data.get("pdf_base64") or "").strip()
        if not b64:
            return None
        nombre = (data.get("file_name") or "documento.pdf").strip()
        if not nombre.lower().endswith(".pdf"):
            nombre = f"{nombre}.pdf"
        return [
            {
                "filename": nombre,
                "content_type": "application/pdf",
                "content_base64": b64,
            }
        ]

    @staticmethod
    def _enviar_por_correo(
        *,
        correo: str,
        adjuntos: list[dict] | None,
        contexto_correo: dict,
    ) -> None:
        """Envía correo DIAN con plantilla consultas_dian."""
        from ewoa.common.services.correo_transaccional import (
            enviar_correo_transaccional,
        )

        asunto = contexto_correo["asunto"]
        try:
            enviar_correo_transaccional(
                destinatarios=[correo],
                asunto=asunto,
                cuerpo="",
                titulo_cabecera=contexto_correo.get("titulo_cabecera", asunto),
                adjuntos=adjuntos,
                usar_plantilla_consultas_dian=True,
                contexto_consultas_dian=contexto_correo,
            )
        except Exception as exc:
            registrar_fallo_envio_correo(
                logger,
                contexto="consultas_dian",
                destinatario=correo,
                exc=exc,
            )
            raise ConsultasDianEmailError() from exc

    @classmethod
    def _aplicar_envio_correo_si_corresponde(
        cls,
        *,
        resultado: dict,
        params: dict,
        config,
        contexto_correo: dict,
    ) -> dict:
        """Envía correo si se pidió. Si falla el envío, conserva el resultado de la consulta."""
        if not params.get("enviar_por_correo"):
            return resultado

        correo = cls._correo_destino(params, config)
        if not correo:
            raise ConsultasDianDatosInvalidosError(
                "Indique un correo electrónico para el envío.",
                field="correo_electronico",
            )

        data = resultado["data"]
        adjuntos = None
        if data.get("tipo_respuesta") == TIPO_RESPUESTA_PDF:
            adjuntos = cls._adjuntos_correo_desde_data_pdf(data)

        try:
            cls._enviar_por_correo(
                correo=correo,
                adjuntos=adjuntos,
                contexto_correo=contexto_correo,
            )
            resultado["data"]["enviado_por_correo"] = True
            resultado["message"] = MENSAJE_CORREO_ENVIADO
        except ConsultasDianEmailError:
            resultado["data"]["enviado_por_correo"] = False
            resultado["data"]["advertencia_correo"] = MENSAJE_CORREO_CONSULTA_OK
        return resultado

    @classmethod
    def _ejecutar_rpa(
        cls, user, tipo_consulta: str, rpa_fn: Callable[[], dict]
    ) -> tuple[dict, int]:
        """Valida cupo, invoca RPA y audita fallos sin descontar consumo."""
        ConsultasDianQuotaService.assert_cupo_disponible(user)
        inicio = time.perf_counter()
        try:
            rpa_data = rpa_fn()
            tiempo_ms = int((time.perf_counter() - inicio) * 1000)
            return rpa_data, tiempo_ms
        except ConsultasDianRpaConnectionError:
            tiempo_ms = int((time.perf_counter() - inicio) * 1000)
            ConsultasDianQuotaService.registrar_auditoria(
                user,
                tipo_consulta,
                exito=False,
                tiempo_respuesta_ms=tiempo_ms,
            )
            raise
        except Exception:
            tiempo_ms = int((time.perf_counter() - inicio) * 1000)
            ConsultasDianQuotaService.registrar_auditoria(
                user,
                tipo_consulta,
                exito=False,
                tiempo_respuesta_ms=tiempo_ms,
            )
            raise

    @classmethod
    def _exigir_pdf_con_auditoria(
        cls,
        user,
        tipo_consulta: str,
        tiempo_ms: int,
        rpa_data: dict,
        mensaje: str,
    ) -> None:
        try:
            cls._exigir_pdf_o_error(rpa_data, mensaje)
        except ConsultasDianRpaAutomationError:
            ConsultasDianQuotaService.registrar_auditoria(
                user,
                tipo_consulta,
                exito=False,
                tiempo_respuesta_ms=tiempo_ms,
            )
            raise

    @classmethod
    def _entregar_consulta_exitosa(
        cls,
        user,
        tipo_consulta: str,
        tiempo_ms: int,
        resultado: dict,
    ) -> dict:
        ConsultasDianQuotaService.registrar_consumo(
            user,
            tipo_consulta,
            tiempo_respuesta_ms=tiempo_ms,
        )
        if resultado.get("message") != MENSAJE_CORREO_ENVIADO:
            resultado["message"] = MENSAJE_CONSULTA_EXITOSA
        return cls._respuesta_con_cupo(user, resultado)

    @classmethod
    def _respuesta_con_cupo(cls, user, resultado: dict) -> dict:
        estado = ConsultasDianQuotaService.obtener_estado(user=user)
        resultado["cupo"] = ConsultasDianQuotaService.estado_a_dict(estado)
        return resultado

    # ──────────────────────────────────────────────────────────────────
    # Métodos públicos
    # ──────────────────────────────────────────────────────────────────

    @classmethod
    def consultar_rut(cls, user, data: dict) -> dict:
        cls._validar_permiso(user)
        config = ConsultasDianConfigService.obtener_credenciales()
        nit = cls._resolver_nit(user, config)
        params = cls._deserializar(ConsultasDianRutSerializer, data)
        rpa = RPAConsultasDianService()

        rpa_data, tiempo_ms = cls._ejecutar_rpa(
            user,
            "rut",
            lambda: rpa.consultar_rut(
                nit=nit,
                cedula=config.cedula_representante,
                password=config.obtener_contrasena(),
            ),
        )
        cls._exigir_pdf_con_auditoria(
            user, "rut", tiempo_ms, rpa_data, MENSAJE_PDF_NO_ENCONTRADO_RUT
        )
        resultado = cls._normalizar_respuesta_pdf(rpa_data, MENSAJE_CONSULTA_EXITOSA)
        return cls._entregar_consulta_exitosa(
            user,
            "rut",
            tiempo_ms,
            cls._aplicar_envio_correo_si_corresponde(
                resultado=resultado,
                params=params,
                config=config,
                contexto_correo=ConsultasDianCorreoService.contexto_rut(),
            ),
        )

    @classmethod
    def consultar_formulario(cls, user, data: dict) -> dict:
        cls._validar_permiso(user)
        config = ConsultasDianConfigService.obtener_credenciales()
        nit = cls._resolver_nit(user, config)
        params = cls._deserializar(ConsultasDianFormulariosSerializer, data)
        rpa = RPAConsultasDianService()

        rpa_data, tiempo_ms = cls._ejecutar_rpa(
            user,
            "formularios",
            lambda: rpa.consultar_formulario(
                nit=nit,
                cedula=config.cedula_representante,
                password=config.obtener_contrasena(),
                formulario=params["formulario"],
                ano=params["ano"],
                periodo=params["periodo"],
            ),
        )
        cls._exigir_pdf_con_auditoria(
            user,
            "formularios",
            tiempo_ms,
            rpa_data,
            mensaje_pdf_no_encontrado_formulario(
                params["formulario"],
                params["ano"],
                params["periodo"],
            ),
        )
        resultado = cls._normalizar_respuesta_pdf(rpa_data, MENSAJE_CONSULTA_EXITOSA)
        return cls._entregar_consulta_exitosa(
            user,
            "formularios",
            tiempo_ms,
            cls._aplicar_envio_correo_si_corresponde(
                resultado=resultado,
                params=params,
                config=config,
                contexto_correo=ConsultasDianCorreoService.contexto_formulario(
                    params["formulario"]
                ),
            ),
        )

    @classmethod
    def consultar_recibo_pago(cls, user, data: dict) -> dict:
        cls._validar_permiso(user)
        config = ConsultasDianConfigService.obtener_credenciales()
        nit = cls._resolver_nit(user, config)
        params = cls._deserializar(ConsultasDianReciboPagoSerializer, data)
        rpa = RPAConsultasDianService()

        rpa_data, tiempo_ms = cls._ejecutar_rpa(
            user,
            "recibo_pago",
            lambda: rpa.consultar_recibo_pago(
                nit=nit,
                cedula=config.cedula_representante,
                password=config.obtener_contrasena(),
                ano=params["ano"],
                periodo=params["periodo"],
                estado=params["estado"],
            ),
        )
        cls._exigir_pdf_con_auditoria(
            user,
            "recibo_pago",
            tiempo_ms,
            rpa_data,
            mensaje_pdf_no_encontrado_recibo_pago(params["ano"], params["periodo"]),
        )
        resultado = cls._normalizar_respuesta_pdf(rpa_data, MENSAJE_CONSULTA_EXITOSA)
        return cls._entregar_consulta_exitosa(
            user,
            "recibo_pago",
            tiempo_ms,
            cls._aplicar_envio_correo_si_corresponde(
                resultado=resultado,
                params=params,
                config=config,
                contexto_correo=ConsultasDianCorreoService.contexto_recibo_pago(),
            ),
        )

    @classmethod
    def consultar_renta(cls, user, data: dict) -> dict:
        """Renta natural: login propio (sin NIT), form 210 interno al RPA."""
        cls._validar_permiso(user)
        params = cls._deserializar(ConsultasDianRentaSerializer, data)
        config = ConsultasDianConfigService.obtener_credenciales()
        rpa = RPAConsultasDianService()

        rpa_data, tiempo_ms = cls._ejecutar_rpa(
            user,
            "renta",
            lambda: rpa.consultar_renta(
                cedula=config.cedula_representante,
                password=config.obtener_contrasena(),
                ano=params["ano"],
            ),
        )
        cls._exigir_pdf_con_auditoria(
            user,
            "renta",
            tiempo_ms,
            rpa_data,
            mensaje_pdf_no_encontrado_renta(params["ano"]),
        )
        resultado = cls._normalizar_respuesta_pdf(rpa_data, MENSAJE_CONSULTA_EXITOSA)
        return cls._entregar_consulta_exitosa(
            user,
            "renta",
            tiempo_ms,
            cls._aplicar_envio_correo_si_corresponde(
                resultado=resultado,
                params=params,
                config=config,
                contexto_correo=ConsultasDianCorreoService.contexto_renta_natural(
                    params["ano"]
                ),
            ),
        )

    @classmethod
    def consultar_obligaciones(cls, user, data: dict) -> dict:
        cls._validar_permiso(user)
        config = ConsultasDianConfigService.obtener_credenciales()
        nit = cls._resolver_nit(user, config)
        params = cls._deserializar(ConsultasDianObligacionesSerializer, data)
        rpa = RPAConsultasDianService()

        rpa_data, tiempo_ms = cls._ejecutar_rpa(
            user,
            "obligaciones",
            lambda: rpa.consultar_obligaciones(
                nit=nit,
                cedula=config.cedula_representante,
                password=config.obtener_contrasena(),
            ),
        )
        resultado = cls._normalizar_respuesta_json(
            rpa_data,
            MENSAJE_CONSULTA_EXITOSA,
            campo_lista="obligaciones",
        )
        return cls._entregar_consulta_exitosa(
            user,
            "obligaciones",
            tiempo_ms,
            cls._aplicar_envio_correo_si_corresponde(
                resultado=resultado,
                params=params,
                config=config,
                contexto_correo=ConsultasDianCorreoService.contexto_obligaciones(
                    resultado["data"]["registros"]
                ),
            ),
        )

    @classmethod
    def consultar_vencimientos(cls, user, data: dict) -> dict:
        cls._validar_permiso(user)
        config = ConsultasDianConfigService.obtener_credenciales()
        nit = cls._resolver_nit(user, config)
        params = cls._deserializar(ConsultasDianVencimientosSerializer, data)
        rpa = RPAConsultasDianService()

        rpa_data, tiempo_ms = cls._ejecutar_rpa(
            user,
            "vencimientos",
            lambda: rpa.consultar_vencimientos(
                nit=nit,
                cedula=config.cedula_representante,
                password=config.obtener_contrasena(),
            ),
        )
        resultado = cls._normalizar_respuesta_json(
            rpa_data,
            MENSAJE_CONSULTA_EXITOSA,
            campo_lista="vencimientos",
        )
        return cls._entregar_consulta_exitosa(
            user,
            "vencimientos",
            tiempo_ms,
            cls._aplicar_envio_correo_si_corresponde(
                resultado=resultado,
                params=params,
                config=config,
                contexto_correo=ConsultasDianCorreoService.contexto_vencimientos(
                    resultado["data"]["registros"]
                ),
            ),
        )
