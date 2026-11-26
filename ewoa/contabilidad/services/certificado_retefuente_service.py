"""Servicio — certificado de retención en la fuente."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db.models import Prefetch
from django.template.loader import render_to_string

from ewoa.common.errors.errores_periodo import PeriodoNotFoundError
from ewoa.common.models.periodo import Periodo
from ewoa.common.models.tercero import Tercero, TerceroEmail
from ewoa.common.services.periodo_services import MES_CIERRE_CONTABLE
from ewoa.contabilidad.errors.errores_informe_certificado_retefuente import (
    CertificadoRetefuenteDatoRequeridoError,
    CertificadoRetefuenteDatosInvalidosError,
    CertificadoRetefuentePermissionError,
)
from ewoa.contabilidad.errors.errores_informe_comparativo import (
    ComparativoDatoRequeridoError,
    ComparativoDatosInvalidosError,
)
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.certificado_retefuente_constants import (
    MENSAJES_LEGALES,
    TITULO_INFORME,
)
from ewoa.contabilidad.services.comparativo_contable_base import ComparativoContableBase
from ewoa.contabilidad.utils.puc_cuenta import (
    expandir_cuentas_detalle,
    ids_detalle_para_saldos,
)
from ewoa.inventory.mensajes_informes import MENSAJE_INFORME_SIN_DATOS
from ewoa.utils.date_utils import safe_parse_date
from ewoa.utils.formatters import formato_nit_colombiano
from ewoa.utils.request_parsers import (
    parse_bool_param,
    parse_int_param,
    parse_str_param,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CertificadoRetefuenteParams:
    anio: int
    fecha_expedicion: date
    ciudad: str
    cuenta_retencion_ids: tuple[int, ...]
    cuenta_excluir_ids: tuple[int, ...]
    tercero_ids: tuple[int, ...]
    observacion: str
    enviar_por_email: bool


class CertificadoRetefuenteService(ComparativoContableBase):
    """Generación del certificado de retención en la fuente (JSON / PDF)."""

    @classmethod
    def validar_permiso(cls, user) -> None:
        if not user or not user.is_authenticated:
            raise CertificadoRetefuentePermissionError()
        if not user.has_perm("contabilidad.certificado_retefuente_generate"):
            raise CertificadoRetefuentePermissionError()

    @classmethod
    def parse_int_list(
        cls, query_params, field: str, *, required: bool = False
    ) -> list[int]:
        """Listas enteras con códigos de error del certificado."""
        try:
            return ComparativoContableBase.parse_int_list(
                query_params, field, required=required
            )
        except ComparativoDatoRequeridoError as exc:
            raise CertificadoRetefuenteDatoRequeridoError(field) from exc
        except ComparativoDatosInvalidosError as exc:
            err = exc.detail["errors"][0]
            raise CertificadoRetefuenteDatosInvalidosError(
                err["message"], field=err.get("field", field)
            ) from exc

    @classmethod
    def _parse_fecha(cls, query_params, field: str) -> date:
        raw = parse_str_param(query_params, field)
        if not raw:
            raise CertificadoRetefuenteDatoRequeridoError(field)
        try:
            return safe_parse_date(raw)
        except (TypeError, ValueError):
            raise CertificadoRetefuenteDatosInvalidosError(
                f"La fecha «{field}» no es válida.",
                field=field,
            ) from None

    @classmethod
    def params_desde_query(cls, query_params) -> CertificadoRetefuenteParams:
        anio = parse_int_param(query_params, "anio")
        if anio is None:
            raise CertificadoRetefuenteDatoRequeridoError("anio")

        ciudad = (parse_str_param(query_params, "ciudad") or "").strip()
        if not ciudad:
            raise CertificadoRetefuenteDatoRequeridoError("ciudad")

        cuenta_retencion_ids = tuple(
            cls.parse_int_list(
                query_params,
                "cuentas_contables_retencion",
                required=True,
            )
        )
        cuenta_excluir_ids = tuple(
            cls.parse_int_list(query_params, "cuentas_contables_excluir")
        )
        tercero_ids = tuple(cls.parse_int_list(query_params, "tercero"))
        observacion = (parse_str_param(query_params, "observacion") or "").strip()
        enviar_por_email = parse_bool_param(
            query_params, "enviar_por_email", default=False
        )

        return CertificadoRetefuenteParams(
            anio=anio,
            fecha_expedicion=cls._parse_fecha(query_params, "fecha_expedicion"),
            ciudad=ciudad,
            cuenta_retencion_ids=cuenta_retencion_ids,
            cuenta_excluir_ids=cuenta_excluir_ids,
            tercero_ids=tercero_ids,
            observacion=observacion,
            enviar_por_email=enviar_por_email,
        )

    @classmethod
    def _validar_anio_con_periodo(cls, anio: int) -> None:
        if not Periodo.objects.filter(anio=anio).exists():
            raise PeriodoNotFoundError()

    @classmethod
    def _validar_envio_email(cls, params: CertificadoRetefuenteParams) -> None:
        if params.enviar_por_email and not params.tercero_ids:
            raise CertificadoRetefuenteDatosInvalidosError(
                "Debe indicar al menos un tercero para enviar el certificado por correo.",
                field="tercero",
            )

    @classmethod
    def _validar_reglas_negocio(
        cls, params: CertificadoRetefuenteParams
    ) -> list[PlanDeCuentas]:
        cls._validar_envio_email(params)
        cls._validar_anio_con_periodo(params.anio)
        cuentas = cls.validar_cuentas(list(params.cuenta_retencion_ids))
        if params.cuenta_excluir_ids:
            cls.validar_cuentas(list(params.cuenta_excluir_ids))
        if params.tercero_ids:
            cls.validar_terceros(list(params.tercero_ids))
        return cuentas

    @classmethod
    def _ids_cuentas_consulta(cls, params: CertificadoRetefuenteParams) -> set[int]:
        incluir = ids_detalle_para_saldos(params.cuenta_retencion_ids)
        if params.cuenta_excluir_ids:
            excluir = ids_detalle_para_saldos(params.cuenta_excluir_ids)
            incluir -= excluir
        return incluir

    @classmethod
    def _map_detalle_a_raiz(cls, cuentas: list[PlanDeCuentas]) -> dict[int, int]:
        det_to_raiz: dict[int, int] = {}
        for cuenta in cuentas:
            for det in expandir_cuentas_detalle([cuenta.id]):
                prev = det_to_raiz.get(det.id)
                if prev is not None and prev != cuenta.id:
                    raise CertificadoRetefuenteDatosInvalidosError(
                        "Las cuentas de retención indicadas se solapan en cuentas de detalle.",
                        field="cuentas_contables_retencion",
                    )
                det_to_raiz[det.id] = cuenta.id
        return det_to_raiz

    @classmethod
    def _signo_movimiento(cls, item: DocumentoCtItem) -> Decimal:
        if item.debito_credito == DebitoCreditoChoices.CREDITO:
            return Decimal("1")
        return Decimal("-1")

    @classmethod
    def _acumular_movimientos(
        cls,
        params: CertificadoRetefuenteParams,
        cuentas: list[PlanDeCuentas],
    ) -> dict[tuple[int, int, Decimal], dict[str, Decimal]]:
        """Acumula por (cuenta_raíz, tercero, tarifa). Crédito suma; débito resta."""
        cuenta_ids = cls._ids_cuentas_consulta(params)
        if not cuenta_ids:
            return {}

        det_to_raiz = cls._map_detalle_a_raiz(cuentas)
        qs = (
            DocumentoCtItem.objects.filter(
                documento__anio=params.anio,
                documento__anulado=False,
                cuenta_contable_id__in=cuenta_ids,
                tercero__isnull=False,
            )
            .exclude(
                documento__mes=MES_CIERRE_CONTABLE,
            )
            .select_related("cuenta_contable", "tercero", "documento")
        )

        if params.tercero_ids:
            qs = qs.filter(tercero_id__in=params.tercero_ids)

        acumulado: dict[tuple[int, int, Decimal], dict[str, Decimal]] = {}
        for item in qs.iterator():
            raiz_id = det_to_raiz.get(item.cuenta_contable_id)
            if raiz_id is None:
                continue
            tarifa = Decimal(str(item.tarifa_origen or 0))
            clave = (raiz_id, item.tercero_id, tarifa)
            bucket = acumulado.setdefault(
                clave,
                {"valor": Decimal("0"), "base": Decimal("0")},
            )
            signo = cls._signo_movimiento(item)
            bucket["valor"] += signo * Decimal(str(item.valor_movimiento or 0))
            bucket["base"] += signo * Decimal(str(item.base_tarifa_origen or 0))
        return acumulado

    @classmethod
    def _mensajes_legales(cls, ciudad: str) -> list[str]:
        return [msg.format(ciudad=ciudad) for msg in MENSAJES_LEGALES]

    @classmethod
    def _obtener_correo_tercero(cls, tercero: Tercero) -> str:
        emails = list(tercero.emails_tercero.all())
        if emails and emails[0].email:
            return emails[0].email.strip()
        return ""

    @classmethod
    def _cargar_terceros_map(cls, tercero_ids: set[int]) -> dict[int, Tercero]:
        if not tercero_ids:
            return {}
        qs = Tercero.objects.filter(id__in=tercero_ids).prefetch_related(
            Prefetch(
                "emails_tercero",
                queryset=TerceroEmail.objects.order_by("-id"),
            ),
        )
        return {t.id: t for t in qs}

    @classmethod
    def _serializar_tercero(cls, tercero: Tercero) -> dict[str, Any]:
        return {
            "id": tercero.id,
            "nit": str(tercero.identificacion or ""),
            "nit_formateado": formato_nit_colombiano(str(tercero.identificacion or "")),
            "descripcion": tercero.descripcion or "",
            "correo_electronico": cls._obtener_correo_tercero(tercero),
        }

    @classmethod
    def _construir_certificados(
        cls,
        params: CertificadoRetefuenteParams,
        cuentas: list[PlanDeCuentas],
        acumulado: dict[tuple[int, int, Decimal], dict[str, Decimal]],
    ) -> list[dict[str, Any]]:
        por_cuenta_tercero: dict[
            tuple[int, int], list[tuple[Decimal, dict[str, Decimal]]]
        ] = {}

        for (cuenta_id, tercero_id, tarifa), valores in acumulado.items():
            if valores["valor"] == 0 and valores["base"] == 0:
                continue
            por_cuenta_tercero.setdefault((cuenta_id, tercero_id), []).append(
                (tarifa, valores)
            )

        tercero_ids = {tid for (_, tid) in por_cuenta_tercero}
        terceros_map = cls._cargar_terceros_map(tercero_ids)

        certificados: list[dict[str, Any]] = []
        for cuenta in sorted(cuentas, key=lambda c: c.cuenta_contable):
            terceros_en_cuenta = sorted(
                {tid for (cid, tid) in por_cuenta_tercero if cid == cuenta.id},
                key=lambda tid: (
                    terceros_map.get(tid).descripcion if terceros_map.get(tid) else ""
                ),
            )
            for tercero_id in terceros_en_cuenta:
                lineas_raw = por_cuenta_tercero.get((cuenta.id, tercero_id), [])
                lineas = []
                total_valor = Decimal("0")
                total_base = Decimal("0")
                for tarifa, vals in sorted(lineas_raw, key=lambda x: x[0]):
                    if vals["valor"] == 0 and vals["base"] == 0:
                        continue
                    lineas.append(
                        {
                            "descripcion": cuenta.descripcion,
                            "tarifa": float(tarifa),
                            "base": float(vals["base"]),
                            "valor": float(vals["valor"]),
                        }
                    )
                    total_valor += vals["valor"]
                    total_base += vals["base"]

                if total_valor < 0 or not lineas:
                    continue

                tercero = terceros_map.get(tercero_id)
                certificados.append(
                    {
                        "cuenta_contable": cuenta.cuenta_contable,
                        "cuenta_descripcion": cuenta.descripcion,
                        "tercero": cls._serializar_tercero(tercero) if tercero else {},
                        "lineas": lineas,
                        "total_base": float(total_base),
                        "total_valor": float(total_valor),
                        "mensajes_legales": cls._mensajes_legales(params.ciudad),
                    }
                )
        return certificados

    @classmethod
    def calcular_datos(
        cls, user, params: CertificadoRetefuenteParams
    ) -> dict[str, Any]:
        cls.validar_permiso(user)
        cuentas = cls._validar_reglas_negocio(params)
        acumulado = cls._acumular_movimientos(params, cuentas)
        certificados = cls._construir_certificados(params, cuentas, acumulado)
        return {
            "anio": params.anio,
            "fecha_expedicion": params.fecha_expedicion.isoformat(),
            "ciudad": params.ciudad,
            "observacion": params.observacion,
            "certificados": certificados,
            "total_certificados": len(certificados),
            "enviado_por_email": False,
            "correos_enviados": 0,
            "advertencias_correo": [],
        }

    @classmethod
    def build_report_context(
        cls,
        user,
        query_params,
        request=None,
        *,
        params: CertificadoRetefuenteParams | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if params is None:
            params = cls.params_desde_query(query_params)
        if data is None:
            data = cls.calcular_datos(user, params)
        return {
            **data,
            **cls.empresa_context(request),
            "titulo_informe": TITULO_INFORME,
            "subtitulo_informe": f"Año gravable {params.anio}",
            "fecha_expedicion_fmt": params.fecha_expedicion.strftime("%d/%m/%Y"),
            "fecha_generacion": datetime.now(),
            "sin_datos": not data["certificados"],
            "mensaje_sin_datos": MENSAJE_INFORME_SIN_DATOS,
            "params": params,
        }

    @classmethod
    def generar_json(cls, user, query_params, request=None) -> dict[str, Any]:
        params = cls.params_desde_query(query_params)
        data = cls.calcular_datos(user, params)
        if params.enviar_por_email:
            cls._aplicar_envio_correo(params, data, request=request)
        return {
            "message": "Certificados de retención en la fuente generados exitosamente",
            "data": data,
        }

    @classmethod
    def generar_pdf(cls, user, query_params, request=None):
        params = cls.params_desde_query(query_params)
        data = cls.calcular_datos(user, params)
        if params.enviar_por_email:
            cls._aplicar_envio_correo(params, data, request=request)
        ctx = cls.build_report_context(
            user, query_params, request=request, params=params, data=data
        )
        html = render_to_string("pdf_templates/certificado_retefuente.html", ctx)
        nombre = f"certificado_retefuente_{params.anio}.pdf"
        return cls.generar_pdf_response(html, nombre, request=request)

    @classmethod
    def _aplicar_envio_correo(
        cls,
        params: CertificadoRetefuenteParams,
        data: dict[str, Any],
        *,
        request,
    ) -> None:
        from weasyprint import HTML

        from ewoa.common.services.correo_transaccional import (
            enviar_correo_transaccional,
        )

        enviados = 0
        advertencias: list[str] = []
        for cert in data.get("certificados", []):
            tercero = cert.get("tercero") or {}
            correo = (tercero.get("correo_electronico") or "").strip()
            nit = tercero.get("nit") or "tercero"
            if not correo:
                advertencias.append(
                    f"Tercero {nit}: sin correo electrónico registrado."
                )
                continue
            ctx = {
                "certificados": [cert],
                "anio": data["anio"],
                "fecha_expedicion": data["fecha_expedicion"],
                "fecha_expedicion_fmt": datetime.strptime(
                    data["fecha_expedicion"], "%Y-%m-%d"
                ).strftime("%d/%m/%Y"),
                "ciudad": data["ciudad"],
                "observacion": data.get("observacion", ""),
                "titulo_informe": TITULO_INFORME,
                "subtitulo_informe": f"Año gravable {data['anio']}",
                "sin_datos": False,
                **cls.empresa_context(request),
            }
            html = render_to_string("pdf_templates/certificado_retefuente.html", ctx)
            pdf_bytes = HTML(
                string=html,
                base_url=request.build_absolute_uri("/") if request else None,
            ).write_pdf()
            try:
                enviar_correo_transaccional(
                    destinatarios=[correo],
                    asunto=(
                        f"Certificado de retención en la fuente — "
                        f"{data['anio']} — {tercero.get('descripcion', nit)}"
                    ),
                    cuerpo="",
                    titulo_cabecera=TITULO_INFORME,
                    pdf_bytes=pdf_bytes,
                    nombre_archivo=f"certificado_retefuente_{nit}_{data['anio']}.pdf",
                )
                enviados += 1
            except Exception as exc:
                logger.warning(
                    "Fallo envío certificado retefuente a %s: %s", correo, exc
                )
                advertencias.append(f"Tercero {nit}: no se pudo enviar el correo.")

        data["enviado_por_email"] = enviados > 0
        data["correos_enviados"] = enviados
        data["advertencias_correo"] = advertencias
