"""
Servicio de consulta y envío electrónico DIAN (vista API).
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from django.utils.translation import gettext as _

from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.nomina.errors.errores_nomina import NominaError, NominaNotFoundError
from ewoa.nomina.models import EstadoNominaChoices, NominaDetalle, NominaEncabezado
from ewoa.nomina.models.nomina_electronica import (
    EstadoEnvioNelChoices,
    NominaElectronica,
    TipoDocumentoNelChoices,
)
from ewoa.nomina.services.faclatam.consulta_service import NominaFaclatamConsultaService
from ewoa.nomina.services.faclatam.envio_service import NominaFaclatamEnvioService
from ewoa.nomina.services.faclatam.payload_builder import NominaFaclatamPayloadBuilder


def _periodo_desde_mes_anio(mes: int, anio: int) -> Tuple[date, date]:
    ultimo = calendar.monthrange(anio, mes)[1]
    return date(anio, mes, 1), date(anio, mes, ultimo)


def _filtrar_encabezados_periodo(mes: int, anio: int):
    inicio, fin = _periodo_desde_mes_anio(mes, anio)
    return NominaEncabezado.objects.filter(
        fecha_inicio__gte=inicio,
        fecha_fin__lte=fin,
    ).select_related("tipo_nomina")


def _ultimo_doc_por_detalle(detalle_id: int) -> Optional[NominaElectronica]:
    return (
        NominaElectronica.objects.filter(detalle_id=detalle_id).order_by("-id").first()
    )


def _estado_dian_etiqueta(doc: Optional[NominaElectronica]) -> str:
    if doc is None:
        return "pendiente"
    if doc.estado_envio == EstadoEnvioNelChoices.ENVIADO_OK:
        return "aceptada"
    if doc.estado_envio == EstadoEnvioNelChoices.PENDIENTE_AUTORIZACION:
        return "pendiente_autorizacion"
    if doc.estado_envio == EstadoEnvioNelChoices.ENVIADO_ERROR:
        return "rechazada"
    return "sin_enviar"


def _resumen_encabezado(enc: NominaEncabezado) -> Dict[str, Any]:
    detalles = NominaDetalle.objects.filter(encabezado=enc)
    liquidadas = detalles.filter(estado=EstadoNominaChoices.LIQUIDADA)
    en_edicion = detalles.exclude(estado=EstadoNominaChoices.LIQUIDADA).count()
    neto_pagar = sum((d.neto or Decimal("0")) for d in liquidadas)
    empleados = liquidadas.count()
    estados = []
    pendientes_envio = 0
    for det in liquidadas:
        doc = _ultimo_doc_por_detalle(det.id)
        est = _estado_dian_etiqueta(doc)
        estados.append(est)
        if doc is None or doc.estado_envio == EstadoEnvioNelChoices.SIN_ENVIAR:
            pendientes_envio += 1
    estado_grupo = "sin_enviar"
    if estados and all(e == "aceptada" for e in estados):
        estado_grupo = "aceptada"
    elif any(e == "rechazada" for e in estados):
        estado_grupo = "rechazada"
    elif any(e == "pendiente_autorizacion" for e in estados):
        estado_grupo = "pendiente_autorizacion"
    elif any(e == "aceptada" for e in estados):
        estado_grupo = "parcial"
    incluir = enc.estado == EstadoNominaChoices.LIQUIDADA and empleados > 0
    return {
        "encabezado_id": enc.id,
        "nombre": enc.nombre or str(enc),
        "tipo_nomina": enc.tipo_nomina.descripcion,
        "estado_encabezado": enc.estado,
        "empleados_liquidados": empleados,
        "empleados_en_edicion": en_edicion,
        "neto_a_pagar": str(neto_pagar),
        "estado_dian": estado_grupo,
        "pendientes_envio": pendientes_envio,
        "incluir_en_envio": incluir,
    }


class NominaElectronicaService:
    @staticmethod
    def preview_periodo(*, mes: int, anio: int) -> Dict[str, Any]:
        encabezados = _filtrar_encabezados_periodo(mes, anio).order_by("id")
        filas = [_resumen_encabezado(enc) for enc in encabezados]
        a_enviar = sum(1 for f in filas if f["incluir_en_envio"])
        return {
            "mes": mes,
            "anio": anio,
            "encabezados": filas,
            "resumen": {
                "total_encabezados": len(filas),
                "incluidos_envio": a_enviar,
                "excluidos": len(filas) - a_enviar,
            },
        }

    @staticmethod
    def listar_documentos_periodo(*, mes: int, anio: int) -> List[Dict[str, Any]]:
        inicio, fin = _periodo_desde_mes_anio(mes, anio)
        docs = (
            NominaElectronica.objects.filter(
                detalle__encabezado__fecha_inicio__gte=inicio,
                detalle__encabezado__fecha_fin__lte=fin,
            )
            .select_related(
                "detalle__encabezado__tipo_nomina",
                "detalle__empleado",
                "faclatam_peticion",
            )
            .order_by("-id")
        )
        out = []
        for doc in docs:
            emp = doc.detalle.empleado
            out.append(
                {
                    "id": doc.id,
                    "encabezado_id": doc.detalle.encabezado_id,
                    "encabezado_nombre": doc.detalle.encabezado.nombre,
                    "tipo_documento": int(doc.tipo_documento),
                    "empleado": emp.nombre_completo or emp.identificacion,
                    "identificacion": emp.identificacion,
                    "estado_envio": doc.estado_envio,
                    "estado_dian": _estado_dian_etiqueta(doc),
                    "cune": doc.cune,
                    "trackid": doc.trackid,
                    "prefijo": doc.prefijo,
                    "numero": doc.numero,
                    "response_mensaje": doc.response_mensaje,
                    "reglas_rechazo": doc.reglas_rechazo,
                    "faclatam_peticion_id": doc.faclatam_peticion_id,
                    "faclatam_peticion_estado": (
                        doc.faclatam_peticion.estado if doc.faclatam_peticion else None
                    ),
                    "proceso_uuid": str(doc.proceso_uuid),
                }
            )
        return out

    @staticmethod
    def enviar_periodo(
        *,
        company_id: int,
        mes: int,
        anio: int,
        encabezado_ids: Optional[List[int]],
        user,
    ) -> Dict[str, Any]:
        qs = _filtrar_encabezados_periodo(mes, anio).filter(
            estado=EstadoNominaChoices.LIQUIDADA,
        )
        if encabezado_ids:
            qs = qs.filter(id__in=encabezado_ids)
        ids = list(qs.values_list("id", flat=True))
        if not ids:
            raise NominaError(
                code="NEL_001",
                message=_("No hay nóminas liquidadas en el periodo para enviar"),
                solution=_("Liquide las nóminas del mes y vuelva a intentar"),
                field="mes",
            )
        proceso_uuid = uuid.uuid4()
        svc = NominaFaclatamEnvioService(company_id=company_id)
        creados = svc.materializar_desde_encabezados(ids, proceso_uuid=proceso_uuid)
        qs_pend = NominaElectronica.objects.using(svc.using_db).filter(
            detalle__encabezado_id__in=ids,
            estado_envio=EstadoEnvioNelChoices.SIN_ENVIAR,
        )
        if not creados and not qs_pend.exists():
            raise NominaError(
                code="NEL_002",
                message=_("No hay empleados pendientes de envío en el periodo"),
                solution=_("Verifique detalles liquidados sin envío DIAN"),
                field="encabezado_ids",
            )
        pendientes_en_lote = qs_pend.update(proceso_uuid=proceso_uuid)
        ok, fail = svc.enviar_lote(proceso_uuid, user=user)
        return {
            "proceso_uuid": str(proceso_uuid),
            "documentos_creados": len(creados),
            "pendientes_en_lote": pendientes_en_lote,
            "encolados_ok": ok,
            "encolados_error": fail,
        }

    @staticmethod
    def reintentar_documento(
        *,
        company_id: int,
        nomina_electronica_id: int,
        user,
    ) -> Dict[str, Any]:
        doc = NominaElectronica.objects.filter(pk=nomina_electronica_id).first()
        if doc is None:
            raise NominaNotFoundError(
                message=_("Documento de nómina electrónica no encontrado"),
                field="nomina_electronica_id",
            )
        if doc.estado_envio not in (
            EstadoEnvioNelChoices.ENVIADO_ERROR,
            EstadoEnvioNelChoices.SIN_ENVIAR,
        ):
            raise NominaError(
                code="NEL_003",
                message=_("Solo se puede reintentar un envío rechazado o sin enviar"),
                solution=_("Use reajuste si la DIAN ya aceptó el documento"),
                field="estado_envio",
            )
        doc.estado_envio = EstadoEnvioNelChoices.SIN_ENVIAR
        doc.save(update_fields=["estado_envio", "updated_at"])
        svc = NominaFaclatamEnvioService(company_id=company_id)
        return svc.encolar_documento(doc, user=user)

    @staticmethod
    def reajustar_documento(
        *,
        company_id: int,
        nomina_electronica_id: int,
        user,
    ) -> Dict[str, Any]:
        doc = NominaElectronica.objects.filter(pk=nomina_electronica_id).first()
        if doc is None:
            raise NominaNotFoundError(
                message=_("Documento de nómina electrónica no encontrado"),
                field="nomina_electronica_id",
            )
        if doc.tipo_documento != TipoDocumentoNelChoices.SOPORTE:
            raise NominaError(
                code="NEL_006",
                message=_("Solo se reajusta un documento soporte aceptado"),
                solution=_("Seleccione el soporte de pago enviado y aceptado"),
                field="nomina_electronica_id",
            )
        if doc.estado_envio != EstadoEnvioNelChoices.ENVIADO_OK:
            raise NominaError(
                code="NEL_006",
                message=_("Solo se reajusta un documento soporte aceptado"),
                solution=_(
                    "Espere autorización DIAN o use reintentar si fue rechazado"
                ),
                field="estado_envio",
            )
        svc = NominaFaclatamEnvioService(company_id=company_id)
        try:
            nota = svc.materializar_nota_reemplazo(doc)
        except ValueError as exc:
            raise NominaError(
                code="NEL_007",
                message=str(exc),
                solution=_("Verifique CUNE del soporte o notas previas del empleado"),
                field="nomina_electronica_id",
            ) from exc
        return svc.encolar_documento(nota, user=user)

    @staticmethod
    def nota_eliminacion_documento(
        *,
        company_id: int,
        nomina_electronica_id: int,
        user,
    ) -> Dict[str, Any]:
        doc = NominaElectronica.objects.filter(pk=nomina_electronica_id).first()
        if doc is None:
            raise NominaNotFoundError(
                message=_("Documento de nómina electrónica no encontrado"),
                field="nomina_electronica_id",
            )
        if doc.tipo_documento != TipoDocumentoNelChoices.SOPORTE:
            raise NominaError(
                code="NEL_008",
                message=_("Solo se elimina un documento soporte aceptado"),
                solution=_("Seleccione el soporte de pago enviado y aceptado"),
                field="nomina_electronica_id",
            )
        if doc.estado_envio != EstadoEnvioNelChoices.ENVIADO_OK:
            raise NominaError(
                code="NEL_008",
                message=_("Solo se elimina un documento soporte aceptado"),
                solution=_(
                    "Espere autorización DIAN o use reintentar si fue rechazado"
                ),
                field="estado_envio",
            )
        svc = NominaFaclatamEnvioService(company_id=company_id)
        try:
            nota = svc.materializar_nota_eliminacion(doc)
        except ValueError as exc:
            raise NominaError(
                code="NEL_007",
                message=str(exc),
                solution=_("Verifique CUNE del soporte o notas previas del empleado"),
                field="nomina_electronica_id",
            ) from exc
        return svc.encolar_documento(nota, user=user)

    @staticmethod
    def preview_payload(
        *,
        company_id: int,
        nomina_electronica_id: int,
    ) -> Dict[str, Any]:
        doc = NominaElectronica.objects.filter(pk=nomina_electronica_id).first()
        if doc is None:
            raise NominaNotFoundError(
                message=_("Documento de nómina electrónica no encontrado"),
                field="nomina_electronica_id",
            )
        using_db = get_company_db_name(company_id)
        builder = NominaFaclatamPayloadBuilder(
            company_id=company_id,
            using_db=using_db,
        )
        return builder.build(doc)

    @staticmethod
    def consultar_dian(
        *,
        company_id: int,
        nomina_electronica_id: int,
    ) -> Dict[str, Any]:
        doc = NominaElectronica.objects.filter(pk=nomina_electronica_id).first()
        if doc is None:
            raise NominaNotFoundError(
                message=_("Documento de nómina electrónica no encontrado"),
                field="nomina_electronica_id",
            )
        using_db = get_company_db_name(company_id)
        svc = NominaFaclatamConsultaService(
            company_id=company_id,
            using_db=using_db,
        )
        if doc.trackid:
            return svc.encolar_consulta_zipkey(doc, doc.trackid)
        if doc.cune:
            return svc.encolar_consulta_cune(doc, doc.cune)
        if doc.faclatam_peticion_id:
            return NominaFaclatamConsultaService.consultar_peticion(
                doc.faclatam_peticion_id
            )
        raise NominaError(
            code="NEL_004",
            message=_("El documento no tiene trackid ni CUNE para consultar"),
            solution=_("Espere el callback del envío o reintente el envío"),
            field="trackid",
        )

    @staticmethod
    def estado_peticion(*, peticion_id: int) -> Dict[str, Any]:
        return NominaFaclatamConsultaService.consultar_peticion(peticion_id)
