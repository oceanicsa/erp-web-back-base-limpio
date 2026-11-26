"""Consulta de obligaciones con saldo en CxP."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from django.db.models import ExpressionWrapper, F, IntegerField, QuerySet
from django.utils import timezone

from ewoa.common.models.tercero import Tercero
from ewoa.cxp.errors.errores_cxp import CxpError
from ewoa.cxp.models import DocumentoCxp, SaldoAnticipoTerceroCxp
from ewoa.inventory.services.notas_cartera_origen import (
    ajuste_saldo_notas_hijas,
    notas_hijas_por_origen,
    payload_notas,
    se_lista_como_fila_cartera,
)
from ewoa.inventory.utils.cartera_importacion_externo import (
    extraer_referencia_importacion,
)
from ewoa.utils.date_utils import safe_parse_date


def _hoy() -> date:
    return timezone.localdate()


class ObligacionesConSaldoService:
    """Obligaciones (documento CxP) con saldo para un tercero y fecha de corte."""

    @staticmethod
    def _validate_permissions(user) -> None:
        if (
            not user
            or not user.is_authenticated
            or not user.has_perm("cxp.view_documentocxp")
        ):
            raise CxpError(
                code="DOCINV_001",
                message="No tienes permiso para consultar obligaciones con saldo.",
                solution="Solicita acceso al administrador para continuar.",
                field="obligaciones_con_saldo",
                status_code=403,
            )

    @staticmethod
    def _parse_tercero_id(tercero: Any) -> Optional[int]:
        if tercero in (None, ""):
            return None
        try:
            return int(tercero)
        except (TypeError, ValueError):
            raise CxpError(
                code="TER_003",
                message="El proveedor enviado no tiene un formato válido.",
                solution="Selecciona un proveedor válido e inténtalo nuevamente.",
                field="tercero",
            )

    @staticmethod
    def _validar_tercero(tercero_id: Optional[int]) -> Tercero:
        if tercero_id is None:
            raise CxpError(
                code="TER_003",
                message="Debes seleccionar un proveedor.",
                solution="Elige un proveedor para consultar sus obligaciones.",
                field="tercero",
            )
        if tercero_id == 0:
            raise CxpError(
                code="TER_003",
                message="El proveedor seleccionado no existe.",
                solution="Actualiza la pantalla y selecciona un proveedor válido.",
                field="tercero",
            )
        tercero = Tercero.objects.filter(id=tercero_id).first()
        if not tercero:
            raise CxpError(
                code="TER_003",
                message="El proveedor seleccionado no existe.",
                solution="Actualiza la pantalla y selecciona un proveedor válido.",
                field="tercero",
            )
        if not getattr(tercero, "activo", False):
            raise CxpError(
                code="TER_007",
                message="El proveedor seleccionado está inactivo.",
                solution="Selecciona un proveedor activo para continuar.",
                field="tercero",
            )
        return tercero

    @classmethod
    def _ref_periodo_expr(cls) -> ExpressionWrapper:
        return ExpressionWrapper(
            F("documento__anio") * 12 + F("documento__mes"),
            output_field=IntegerField(),
        )

    @classmethod
    def _validar_fecha_corte(cls, fecha: Any) -> date:
        if fecha is None or (isinstance(fecha, str) and fecha.strip() == ""):
            raise CxpError(
                code="DOCINV_006",
                message="Debes indicar la fecha de corte.",
                solution="Selecciona la fecha de corte para consultar las obligaciones.",
                field="fecha",
            )
        try:
            return safe_parse_date(fecha)
        except (ValueError, TypeError) as exc:
            raise CxpError(
                code="DOCINV_006",
                message="La fecha de corte no tiene un formato válido.",
                solution="Ingresa la fecha en formato YYYY-MM-DD.",
                field="fecha",
            ) from exc

    @staticmethod
    def _build_row(documento_cxp: DocumentoCxp, hoy: date, *, saldo, notas) -> Dict:
        documento = documento_cxp.documento
        venc = documento_cxp.fecha_vencimiento
        dias_vencidos = 0
        vence_en_dias = 0
        if venc < hoy:
            dias_vencidos = (hoy - venc).days
        else:
            vence_en_dias = (venc - hoy).days
        tercero = getattr(documento, "tercero", None)
        documento_externo = (documento.documento_externo or "").strip() or None
        return {
            "id": documento_cxp.id,
            "documento_id": documento.id,
            "prefijo": documento.prefijo,
            "numero_documento": documento.numero_documento,
            "documento_externo": documento_externo,
            "referencia_importacion": extraer_referencia_importacion(documento_externo),
            "fecha": documento.fecha,
            "fecha_vencimiento": venc,
            "dias_vencidos": dias_vencidos,
            "vence_en_dias": vence_en_dias,
            "tercero": tercero.id if tercero else None,
            "tercero_desc": tercero.descripcion if tercero else "",
            "valor_total": documento_cxp.valor_obligacion
            or documento_cxp.valor_notas_debito,
            "saldo": saldo,
            "notas": notas,
            "created_at": documento_cxp.created_at,
            "updated_at": documento_cxp.updated_at,
        }

    @classmethod
    def _base_queryset(
        cls, *, tercero_id: Optional[int], fecha_corte: date, ref_periodo: int
    ) -> QuerySet[DocumentoCxp]:
        filtros = {
            "documento__anulado": False,
            "documento__fecha__lte": fecha_corte,
            "saldo__gt": 0,
        }
        if tercero_id is not None:
            filtros["documento__tercero_id"] = tercero_id
        return (
            DocumentoCxp.objects.select_related(
                "documento__tercero", "documento__tipo_de_documento"
            )
            .filter(**filtros)
            .annotate(periodo_doc=cls._ref_periodo_expr())
            .filter(periodo_doc__lte=ref_periodo)
            .order_by(
                "documento__fecha",
                "documento__prefijo",
                "documento__numero_documento",
            )
        )

    @classmethod
    def consultar(cls, user, *, fecha: Any, tercero: Any) -> Dict[str, object]:
        cls._validate_permissions(user)
        fecha_corte = cls._validar_fecha_corte(fecha)
        tercero_id = cls._parse_tercero_id(tercero)
        tercero_pk: Optional[int] = None
        if tercero_id is not None:
            tercero_obj = cls._validar_tercero(tercero_id)
            tercero_pk = tercero_obj.id

        ref_periodo = fecha_corte.year * 12 + fecha_corte.month
        hoy = _hoy()
        qs = cls._base_queryset(
            tercero_id=tercero_pk, fecha_corte=fecha_corte, ref_periodo=ref_periodo
        )
        items = list(qs)
        notas_map = notas_hijas_por_origen(
            [item.documento_id for item in items],
            "cxp_documento",
            fecha_hasta=fecha_corte,
        )
        data: List[Dict] = []
        for item in items:
            doc = item.documento
            clase = doc.tipo_de_documento.clase_documento
            if not se_lista_como_fila_cartera(clase, doc.factura_origen_id):
                continue
            hijas = notas_map.get(doc.id, [])
            saldo = item.saldo + ajuste_saldo_notas_hijas(hijas, "cxp_documento")
            if saldo <= 0:
                continue
            data.append(
                cls._build_row(
                    item,
                    hoy,
                    saldo=saldo,
                    notas=payload_notas(hijas, "cxp_documento"),
                )
            )

        saldo_anticipo = 0.0
        if tercero_pk is not None:
            # Saldo de anticipo disponible del proveedor: suma de todos los registros
            # hasta el periodo de la fecha de corte (inclusive). El anticipo se acumula
            # mes a mes y puede haberse generado en periodos anteriores.
            from django.db.models import Sum

            ant_qs = SaldoAnticipoTerceroCxp.objects.filter(
                tercero_id=tercero_pk,
                anio__lte=fecha_corte.year,
            ).exclude(anio=fecha_corte.year, mes__gt=fecha_corte.month)
            saldo_anticipo = float(ant_qs.aggregate(total=Sum("saldo"))["total"] or 0.0)

        return {
            "message": "Obligaciones con saldo",
            "saldo_anticipo_disponible": saldo_anticipo,
            "data": data,
        }
