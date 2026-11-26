"""Filtros de día operativo (fecha_cierre) usados por informes POS."""

from __future__ import annotations

from datetime import date

import pytest
from django.db.models import Q

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import Documento, EstadoEdicionChoices
from ewoa.inventory.models.tipo_documento import CabReqFormaPagoChoices
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory
from ewoa.pos.utils.fecha_operativa import (
    asignar_fecha_cierre_pos_si_falta,
    fecha_operativa_de_documento,
    q_fecha_documento_rango_historial,
    q_fecha_operativa_documento,
    q_fecha_operativa_documento_gte,
    q_fecha_operativa_documento_lte,
    q_fecha_operativa_documento_rango,
    resolver_fecha_cierre_para_documento_pos,
)


@pytest.mark.unit
class TestQFechaOperativaDocumento:
    def test_dia_exacto_devuelve_q(self):
        q = q_fecha_operativa_documento(date(2026, 8, 14))
        assert isinstance(q, Q)
        assert len(q.children) == 2

    def test_rango_incluye_turno_cruzando_medianoche(self):
        """Doc con fecha_cierre=14 y fecha=15 debe entrar en rango del 14."""
        q = q_fecha_operativa_documento_rango(date(2026, 8, 14), date(2026, 8, 14))
        assert ("fecha_cierre__gte", date(2026, 8, 14)) in q.children[0].children
        assert ("fecha_cierre__lte", date(2026, 8, 14)) in q.children[0].children

    def test_gte_lte_helpers(self):
        assert isinstance(q_fecha_operativa_documento_gte(date(2026, 8, 14)), Q)
        assert isinstance(q_fecha_operativa_documento_lte(date(2026, 8, 15)), Q)

    def test_fecha_operativa_de_documento_fallback(self):
        class _Doc:
            fecha_cierre = None
            fecha = date(2026, 8, 15)

        class _DocCierre:
            fecha_cierre = date(2026, 8, 14)
            fecha = date(2026, 8, 15)

        assert fecha_operativa_de_documento(_Doc()) == date(2026, 8, 15)
        assert fecha_operativa_de_documento(_DocCierre()) == date(2026, 8, 14)
        assert fecha_operativa_de_documento(None) is None


@pytest.mark.django_db
@pytest.mark.business
class TestDocumentoTurnoNocturnoFechaCierre:
    """Escenario 14→15: fecha_cierre=14, fecha calendario=15."""

    def test_q_dia_opera_por_fecha_cierre_no_por_fecha(self):
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo="FV",
            fecha=date(2026, 8, 15),
            fecha_cierre=date(2026, 8, 14),
            anulado=False,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )

        assert Documento.objects.filter(
            q_fecha_operativa_documento(date(2026, 8, 14)), pk=doc.pk
        ).exists()
        assert not Documento.objects.filter(
            q_fecha_operativa_documento(date(2026, 8, 15)), pk=doc.pk
        ).exists()

        assert Documento.objects.filter(
            q_fecha_operativa_documento_rango(date(2026, 8, 14), date(2026, 8, 14)),
            pk=doc.pk,
        ).exists()
        assert not Documento.objects.filter(
            q_fecha_operativa_documento_rango(date(2026, 8, 15), date(2026, 8, 15)),
            pk=doc.pk,
        ).exists()

    def test_historial_incluye_fecha_calendario_aunque_cierre_sea_otro_dia(self):
        """
        Historial UI muestra ``fecha``: doc con fecha=14 y fecha_cierre=13
        debe aparecer al filtrar solo el 14.
        """
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo="FV",
            fecha=date(2026, 8, 14),
            fecha_cierre=date(2026, 8, 13),
            anulado=False,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        )

        assert Documento.objects.filter(
            q_fecha_documento_rango_historial(date(2026, 8, 14), date(2026, 8, 14)),
            pk=doc.pk,
        ).exists()
        assert Documento.objects.filter(
            q_fecha_documento_rango_historial(date(2026, 8, 13), date(2026, 8, 13)),
            pk=doc.pk,
        ).exists()
        # El filtro solo-operativo sigue excluyendo el 14 (día operativo = 13).
        assert not Documento.objects.filter(
            q_fecha_operativa_documento_rango(date(2026, 8, 14), date(2026, 8, 14)),
            pk=doc.pk,
        ).exists()


@pytest.mark.unit
class TestResolverFechaCierreNuncaVacia:
    def test_sin_dia_aperturado_usa_misma_fecha(self):
        class _Tipo:
            cab_req_forma_pago = CabReqFormaPagoChoices.NO
            clase_documento = TipoDocumentoConstants.CLASE_FACTURA_COMPRA

        class _Doc:
            fecha_cierre = None
            fecha = date(2026, 8, 14)
            tipo_de_documento = _Tipo()
            prefijo = "FC"
            factura_origen = None

        assert resolver_fecha_cierre_para_documento_pos(_Doc()) == date(2026, 8, 14)

    @pytest.mark.django_db
    def test_pos_sin_control_usa_misma_fecha(self):
        class _Tipo:
            cab_req_forma_pago = CabReqFormaPagoChoices.SI_MULTIPLE
            clase_documento = TipoDocumentoConstants.CLASE_FACTURA_VENTA

        class _Doc:
            fecha_cierre = None
            fecha = date(2026, 8, 18)
            tipo_de_documento = _Tipo()
            prefijo = "POS"
            factura_origen = None

        assert resolver_fecha_cierre_para_documento_pos(_Doc()) == date(2026, 8, 18)

    def test_asignar_rellena_si_falta_con_fecha(self):
        class _Tipo:
            cab_req_forma_pago = CabReqFormaPagoChoices.NO
            clase_documento = TipoDocumentoConstants.CLASE_FACTURA_COMPRA

        class _Doc:
            fecha_cierre = None
            fecha = date(2026, 8, 18)
            tipo_de_documento = _Tipo()
            prefijo = "FC"
            factura_origen = None

        doc = _Doc()
        assert asignar_fecha_cierre_pos_si_falta(doc, save=False) is True
        assert doc.fecha_cierre == date(2026, 8, 18)


@pytest.mark.django_db
@pytest.mark.business
class TestDocumentoSaveFechaCierre:
    def test_al_guardar_sin_cierre_copia_fecha(self):
        tipo = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
            activo=True,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            prefijo="FC",
            fecha=date(2026, 8, 18),
            fecha_cierre=None,
        )
        doc.refresh_from_db()
        assert doc.fecha_cierre == date(2026, 8, 18)
