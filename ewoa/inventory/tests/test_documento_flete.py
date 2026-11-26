"""Tests del flujo de flete (mismo modelo que bolsas: suma a tot_gran_total)."""

from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.contrib.auth.models import Permission
from rest_framework import status
from rest_framework.test import APIClient

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import PeriodoFactory, TerceroFactory
from ewoa.inventory.errors.errores_documento import (
    DocumentoCreateError,
    DocumentoDatosNoCuadranError,
)
from ewoa.inventory.models.documentos import EstadoEdicionChoices, EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import CabReqTipoDocumentoChoices
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def _user_with_doc_perms(*, codenames=("change_documento", "view_documento")):
    user = UserFactory()
    perms = Permission.objects.filter(
        codename__in=codenames,
        content_type__app_label="inventory",
    )
    user.user_permissions.set(perms)
    return user


def _user_pagar(*, incluir_update=False):
    codenames = ["add_documentopago", "delete_documentopago"]
    if incluir_update:
        codenames.append("change_documento")
    user = UserFactory()
    perms = Permission.objects.filter(
        codename__in=codenames,
        content_type__app_label="inventory",
    )
    user.user_permissions.set(perms)
    return user


def _documento(cab_req_flete=CabReqTipoDocumentoChoices.SI_OPCIONAL):
    periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(
        codigo="FV",
        activo=True,
        cab_req_flete=cab_req_flete,
        es_documento_electronico=False,
    )
    tercero = TerceroFactory(activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        estado_edicion=EstadoEdicionChoices.EN_EDICION,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        anulado=False,
        fecha=date(periodo.anio, periodo.mes, 1),
        tot_gran_total=Decimal("100000.00"),
        valor_flete=Decimal("0"),
    )
    DocumentoItemFactory(
        documento=doc,
        numero_item=1,
        bodega=BodegaFactory(activo=True),
        producto=ProductoFactory(activo=True),
        centro_costo=CentroDeCostoFactory(activo=True),
        tercero=tercero,
        cantidad=10,
        costo_unitario=10000.0,
        precio_unitario=10000.0,
        tot_gran_total=Decimal("100000.00"),
    )
    doc.refresh_from_db()
    return doc


@pytest.mark.unit
@pytest.mark.service
class TestRegistrarFlete:
    def test_suma_al_total(self):
        user = _user_with_doc_perms()
        doc = _documento()
        total_antes = Decimal(str(doc.tot_gran_total))

        DocumentoService.registrar_flete(user, doc.id, 7500)
        doc.refresh_from_db()
        assert doc.valor_flete == Decimal("7500")
        assert doc.tot_gran_total == total_antes + Decimal("7500")

    def test_cambiar_monto_aplica_delta(self):
        user = _user_with_doc_perms()
        doc = _documento()
        base = Decimal(str(doc.tot_gran_total))
        DocumentoService.registrar_flete(user, doc.id, 2000)
        DocumentoService.registrar_flete(user, doc.id, 5000)
        doc.refresh_from_db()
        assert doc.valor_flete == Decimal("5000")
        assert doc.tot_gran_total == base + Decimal("5000")

    def test_limpiar_flete_resta_del_total(self):
        user = _user_with_doc_perms()
        doc = _documento()
        DocumentoService.registrar_flete(user, doc.id, 3000)
        doc.refresh_from_db()
        total_con = Decimal(str(doc.tot_gran_total))
        DocumentoService.registrar_flete(user, doc.id, 0)
        doc.refresh_from_db()
        assert doc.valor_flete == Decimal("0")
        assert doc.tot_gran_total == total_con - Decimal("3000")

    def test_tipo_no_admite_rechaza(self):
        user = _user_with_doc_perms()
        doc = _documento(cab_req_flete=CabReqTipoDocumentoChoices.NO)
        with pytest.raises(DocumentoDatosNoCuadranError):
            DocumentoService.registrar_flete(user, doc.id, 1000)

    def test_si_requerido_rechaza_cero(self):
        user = _user_with_doc_perms()
        doc = _documento(cab_req_flete=CabReqTipoDocumentoChoices.SI_REQUERIDO)
        with pytest.raises(DocumentoDatosNoCuadranError):
            DocumentoService.registrar_flete(user, doc.id, 0)

    def test_si_requerido_rechaza_negativo(self):
        user = _user_with_doc_perms()
        doc = _documento(cab_req_flete=CabReqTipoDocumentoChoices.SI_REQUERIDO)
        with pytest.raises(DocumentoCreateError):
            DocumentoService.registrar_flete(user, doc.id, -100)

    def test_recalculo_items_conserva_flete(self):
        from django.db.models import Sum

        from ewoa.inventory.models.documentos import DocumentoItem

        user = _user_with_doc_perms()
        doc = _documento()
        DocumentoService.registrar_flete(user, doc.id, 4000)
        doc.refresh_from_db()
        doc.tot_gran_total = Decimal("1")
        doc.save(update_fields=["tot_gran_total"])

        DocumentoItemService._actualizar_totales_documento(doc.id)
        doc.refresh_from_db()
        items_sum = DocumentoItem.objects.filter(documento=doc).aggregate(
            s=Sum("tot_gran_total")
        )["s"] or Decimal("0")
        assert doc.valor_flete == Decimal("4000")
        assert doc.tot_gran_total == Decimal(str(items_sum)) + Decimal("4000")

    def test_impresion_resuelve_flete(self):
        from ewoa.inventory.services.documento_impresion_service import (
            DocumentoImpresionService,
        )

        user = _user_with_doc_perms()
        doc = _documento()
        DocumentoService.registrar_flete(user, doc.id, 1200)
        doc.refresh_from_db()
        info = DocumentoImpresionService._resolver_flete_tirilla(doc)
        assert info["activo"] is True
        assert info["etiqueta"] == "Flete"
        assert info["valor"] == Decimal("1200")

    def test_preparar_contexto_incluye_flete_tirilla(self):
        from ewoa.inventory.services.documento_impresion_service import (
            DocumentoImpresionService,
        )

        user = _user_with_doc_perms()
        doc = _documento()
        DocumentoService.registrar_flete(user, doc.id, 2500)
        doc.refresh_from_db()
        contexto = DocumentoImpresionService._preparar_contexto(
            doc,
            type("Req", (), {"user": user, "GET": {"formato": "tirilla_pdf"}})(),
        )
        flete = contexto["flete_tirilla"]
        assert flete["activo"] is True
        assert flete["valor"] == Decimal("2500")
        assert flete["valor_fmt"] is not None

    def test_precuenta_total_con_propina_no_duplica_flete(self, monkeypatch):
        """
        Con impuestos NO incluidos la base de propina es tot_gran_total (ya con
        flete). El total a pagar debe ser tot_gran_total + propina, sin sumar
        cargos otra vez.
        """
        from ewoa.inventory.services.documento_impresion_service import (
            DocumentoImpresionService,
        )
        from ewoa.utils.formatters import formato_colombiano

        user = _user_with_doc_perms()
        doc = _documento()
        DocumentoService.registrar_flete(user, doc.id, 5000)
        doc.refresh_from_db()
        total_con_flete = Decimal(str(doc.tot_gran_total))

        monkeypatch.setattr(
            "ewoa.pos.utils.propina_precuenta.calcular_propina_precuenta",
            lambda _documento, **_kwargs: {
                "porcentaje": 10,
                "valor": Decimal("10500"),
                "base": total_con_flete,
            },
        )
        contexto = DocumentoImpresionService._preparar_contexto(
            doc,
            type("Req", (), {"user": user, "GET": {"formato": "precuenta_pdf"}})(),
        )
        propina = contexto["precuenta_propina"]
        assert propina["activo"] is True
        esperado = total_con_flete + Decimal("10500")
        assert propina["total_con_propina_fmt"] == formato_colombiano(esperado)

    def test_pagar_sin_flete_si_requerido_falla(self):
        user = _user_pagar()
        doc = _documento(cab_req_flete=CabReqTipoDocumentoChoices.SI_REQUERIDO)
        forma_pago = FormaDePagoFactory(activo=True)
        with pytest.raises(DocumentoDatosNoCuadranError):
            DocumentoService.pagar_documento(
                user,
                doc.id,
                {
                    "pagos": [
                        {
                            "forma_pago": forma_pago.id,
                            "valor_pago": str(doc.tot_gran_total),
                        }
                    ]
                },
            )

    def test_revertir_pago_limpia_flete(self):
        user = _user_pagar(incluir_update=True)
        doc = _documento()
        DocumentoService.registrar_flete(user, doc.id, 5000)
        doc.refresh_from_db()
        total_con_flete = Decimal(str(doc.tot_gran_total))
        forma_pago = FormaDePagoFactory(activo=True)
        DocumentoService.pagar_documento(
            user,
            doc.id,
            {
                "pagos": [
                    {
                        "forma_pago": forma_pago.id,
                        "valor_pago": str(total_con_flete),
                    }
                ]
            },
        )
        DocumentoService.revertir_pago(user, doc.id)
        doc.refresh_from_db()
        assert doc.valor_flete == Decimal("0")
        assert doc.tot_gran_total == total_con_flete - Decimal("5000")


@pytest.mark.unit
class TestRegistrarFleteEndpoint:
    @patch(
        "ewoa.inventory.views.documentos.DocumentoViewSet.get_permissions",
        return_value=[],
    )
    def test_registrar_flete_http_ok(self, _mock_perms):
        user = _user_with_doc_perms()
        doc = _documento()
        client = APIClient()
        client.force_authenticate(user=user)
        response = client.post(
            f"/api/inventario/documentos-inv/{doc.id}/registrar-flete/",
            {"valor_flete": 3200},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        doc.refresh_from_db()
        assert doc.valor_flete == Decimal("3200")
