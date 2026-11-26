"""Tests del flujo nuevo de domicilio (monto en documento, tipo bolsas)."""

from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.http import FileResponse

from ewoa.common.errors.errores_domiciliario import (
    DomiciliarioInactiveError,
    DomiciliarioNotFoundError,
)
from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.models.tercero import TerceroTelefono
from ewoa.common.tests.factories import (
    DomiciliarioFactory,
    PeriodoFactory,
    TerceroFactory,
)
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.inventory.errors.errores_documento import (
    DocumentoAnuladoError,
    DocumentoDatosNoCuadranError,
    DocumentoNotEditableError,
)
from ewoa.inventory.models.documentos import (
    DocumentoPago,
    EstadoEdicionChoices,
    EstadoPagoChoices,
)
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    CabReqTipoDocumentoChoices,
)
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
from ewoa.pos.services.pos_documento_services import PosDocumentoService
from ewoa.users.tests.factories import UserFactory

User = get_user_model()


def _user_pagar():
    user = User.objects.create_user(
        username=f"test_dom_pagar_{User.objects.count()}",
        email=f"dom_pagar_{User.objects.count()}@example.com",
        password="testpass123",
    )
    perms = Permission.objects.filter(
        codename__in=[
            "add_documentopago",
            "view_documentopago",
            "change_documento",
            "view_documento",
        ],
        content_type__app_label="inventory",
    )
    user.user_permissions.set(perms)
    return user


def _user_super():
    user = UserFactory()
    user.is_superuser = True
    user.save()
    return user


def _documento(
    cab_req_domicilio=CabReqTipoDocumentoChoices.SI_OPCIONAL,
    *,
    tercero=None,
    tot_gran_total=Decimal("100000.00"),
    estado_edicion=EstadoEdicionChoices.EN_EDICION,
    anulado=False,
):
    periodo = PeriodoFactory(anio=2024, mes=1, estado=EstadoPeriodoChoices.ABIERTO)
    tipo = TipoDocumentoFactory(
        codigo="FV",
        activo=True,
        cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        cab_req_domicilio=cab_req_domicilio,
        es_documento_electronico=False,
    )
    if tercero is None:
        tercero = TerceroFactory(
            activo=True,
            nombre_1="Ana",
            apellido_1="Lopez",
            direccion="Carrera 7 #1-2",
        )
        TerceroTelefono.objects.create(tercero=tercero, telefono="300998877")
    doc = DocumentoFactory(
        tipo_de_documento=tipo,
        tercero=tercero,
        estado_edicion=estado_edicion,
        estado_pago=EstadoPagoChoices.SIN_PAGAR,
        anulado=anulado,
        fecha=date(periodo.anio, periodo.mes, 1),
        tot_gran_total=tot_gran_total,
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
    )
    doc.refresh_from_db()
    return doc


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestRegistrarDomicilio:
    def test_suma_al_total_y_persiste_campos(self):
        user = _user_pagar()
        doc = _documento()
        dom = DomiciliarioFactory(activo=True)
        total_antes = Decimal(str(doc.tot_gran_total))

        DocumentoService.registrar_domicilio(
            user,
            doc.id,
            {
                "activo": True,
                "nombre": "Cliente Test",
                "telefono": "3001112233",
                "direccion": "Calle 1",
                "domiciliario_id": dom.id,
                "observacion": "Timbre",
                "monto": 5000,
            },
        )
        doc.refresh_from_db()
        assert doc.domicilio_activo is True
        assert doc.domicilio_nombre == "Cliente Test"
        assert doc.domicilio_telefono == "3001112233"
        assert doc.domicilio_direccion == "Calle 1"
        assert doc.domicilio_observacion == "Timbre"
        assert doc.domicilio_monto == Decimal("5000")
        assert doc.domiciliario_id == dom.id
        assert doc.tot_gran_total == total_antes + Decimal("5000")

    def test_limpiar_domicilio_resta_del_total(self):
        user = _user_pagar()
        doc = _documento()
        DocumentoService.registrar_domicilio(
            user, doc.id, {"activo": True, "monto": 4000, "nombre": "X"}
        )
        doc.refresh_from_db()
        total_con_dom = Decimal(str(doc.tot_gran_total))

        DocumentoService.registrar_domicilio(
            user, doc.id, {"activo": False, "monto": 0}
        )
        doc.refresh_from_db()
        assert doc.domicilio_activo is False
        assert doc.domicilio_monto == Decimal("0")
        assert doc.domiciliario_id is None
        assert doc.domicilio_nombre is None
        assert doc.tot_gran_total == total_con_dom - Decimal("4000")

    def test_cambiar_monto_aplica_delta(self):
        user = _user_pagar()
        doc = _documento()
        base = Decimal(str(doc.tot_gran_total))
        DocumentoService.registrar_domicilio(
            user, doc.id, {"activo": True, "monto": 2000}
        )
        DocumentoService.registrar_domicilio(
            user, doc.id, {"activo": True, "monto": 7000, "nombre": "Y"}
        )
        doc.refresh_from_db()
        assert doc.domicilio_monto == Decimal("7000")
        assert doc.tot_gran_total == base + Decimal("7000")

    def test_tipo_no_admite_rechaza(self):
        user = _user_pagar()
        doc = _documento(cab_req_domicilio=CabReqTipoDocumentoChoices.NO)
        with pytest.raises(DocumentoDatosNoCuadranError):
            DocumentoService.registrar_domicilio(
                user, doc.id, {"activo": True, "monto": 1000}
            )

    def test_requerido_sin_monto_falla(self):
        user = _user_pagar()
        doc = _documento(cab_req_domicilio=CabReqTipoDocumentoChoices.SI_REQUERIDO)
        with pytest.raises(DocumentoDatosNoCuadranError):
            DocumentoService.registrar_domicilio(
                user, doc.id, {"activo": False, "monto": 0}
            )

    def test_requerido_activo_sin_monto_falla(self):
        user = _user_pagar()
        doc = _documento(cab_req_domicilio=CabReqTipoDocumentoChoices.SI_REQUERIDO)
        with pytest.raises(DocumentoDatosNoCuadranError):
            DocumentoService.registrar_domicilio(
                user, doc.id, {"activo": True, "monto": 0}
            )

    def test_domiciliario_inexistente(self):
        user = _user_pagar()
        doc = _documento()
        with pytest.raises(DomiciliarioNotFoundError):
            DocumentoService.registrar_domicilio(
                user,
                doc.id,
                {"activo": True, "monto": 1000, "domiciliario_id": 999999},
            )

    def test_domiciliario_inactivo(self):
        user = _user_pagar()
        doc = _documento()
        dom = DomiciliarioFactory(activo=False)
        with pytest.raises(DomiciliarioInactiveError):
            DocumentoService.registrar_domicilio(
                user,
                doc.id,
                {"activo": True, "monto": 1000, "domiciliario_id": dom.id},
            )

    def test_documento_anulado_rechaza(self):
        user = _user_pagar()
        doc = _documento(anulado=True)
        with pytest.raises(DocumentoAnuladoError):
            DocumentoService.registrar_domicilio(
                user, doc.id, {"activo": True, "monto": 1000}
            )

    def test_documento_cerrado_rechaza(self):
        user = _user_pagar()
        doc = _documento(estado_edicion=EstadoEdicionChoices.EDICION_CERRADA)
        with pytest.raises(DocumentoNotEditableError):
            DocumentoService.registrar_domicilio(
                user, doc.id, {"activo": True, "monto": 1000}
            )


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPagarConDomicilio:
    def test_pagar_nuevo_incluye_monto_sin_pago_legacy(self):
        user = _user_pagar()
        doc = _documento()
        forma = FormaDePagoFactory(activo=True)
        dom = DomiciliarioFactory(activo=True)
        monto_dom = Decimal("3500")
        total_esperado = Decimal(str(doc.tot_gran_total)) + monto_dom

        resultado = DocumentoService.pagar_documento(
            user,
            doc.id,
            {
                "pagos": [{"forma_pago": forma.id, "valor_pago": total_esperado}],
                "domicilio": {
                    "activo": True,
                    "nombre": "Juan",
                    "telefono": "300",
                    "direccion": "Dir",
                    "domiciliario_id": dom.id,
                    "observacion": "Obs",
                    "monto": monto_dom,
                },
            },
        )
        assert resultado["message"]
        doc.refresh_from_db()
        assert doc.domicilio_activo is True
        assert doc.domicilio_monto == monto_dom
        assert doc.domicilio_observacion == "Obs"
        assert doc.tot_gran_total == total_esperado
        assert not DocumentoPago.objects.filter(
            documento=doc, es_domicilio=True
        ).exists()

    def test_pagar_requerido_sin_domicilio_falla(self):
        user = _user_pagar()
        doc = _documento(cab_req_domicilio=CabReqTipoDocumentoChoices.SI_REQUERIDO)
        forma = FormaDePagoFactory(activo=True)
        with pytest.raises(DocumentoDatosNoCuadranError):
            DocumentoService.pagar_documento(
                user,
                doc.id,
                {
                    "pagos": [
                        {"forma_pago": forma.id, "valor_pago": doc.tot_gran_total}
                    ],
                    "domicilio": {"activo": False, "monto": 0},
                },
            )

    def test_pagar_opcional_sin_domicilio_ok(self):
        user = _user_pagar()
        doc = _documento(cab_req_domicilio=CabReqTipoDocumentoChoices.SI_OPCIONAL)
        forma = FormaDePagoFactory(activo=True)
        total = Decimal(str(doc.tot_gran_total))
        DocumentoService.pagar_documento(
            user,
            doc.id,
            {"pagos": [{"forma_pago": forma.id, "valor_pago": total}]},
        )
        doc.refresh_from_db()
        assert doc.estado_pago == EstadoPagoChoices.PAGADO
        assert doc.domicilio_activo is False

    def test_pagar_tipo_no_con_domicilio_falla(self):
        user = _user_pagar()
        doc = _documento(cab_req_domicilio=CabReqTipoDocumentoChoices.NO)
        forma = FormaDePagoFactory(activo=True)
        with pytest.raises(DocumentoDatosNoCuadranError):
            DocumentoService.pagar_documento(
                user,
                doc.id,
                {
                    "pagos": [
                        {
                            "forma_pago": forma.id,
                            "valor_pago": Decimal(str(doc.tot_gran_total)) + 1000,
                        }
                    ],
                    "domicilio": {"activo": True, "monto": 1000},
                },
            )

    def test_pagar_sin_cubrir_monto_domicilio_falla(self):
        user = _user_pagar()
        doc = _documento()
        forma = FormaDePagoFactory(activo=True)
        total_sin_dom = Decimal(str(doc.tot_gran_total))
        with pytest.raises(DocumentoDatosNoCuadranError):
            DocumentoService.pagar_documento(
                user,
                doc.id,
                {
                    "pagos": [{"forma_pago": forma.id, "valor_pago": total_sin_dom}],
                    "domicilio": {"activo": True, "monto": 5000},
                },
            )

    def test_legacy_crea_pago_es_domicilio_sin_sumar_total(self):
        user = _user_pagar()
        doc = _documento()
        forma = FormaDePagoFactory(activo=True)
        total = Decimal(str(doc.tot_gran_total))
        DocumentoService.pagar_documento(
            user,
            doc.id,
            {
                "pagos": [{"forma_pago": forma.id, "valor_pago": total}],
                "domicilio": {"forma_pago": forma.id, "valor": 2500},
            },
        )
        doc.refresh_from_db()
        assert doc.tot_gran_total == total
        assert DocumentoPago.objects.filter(documento=doc, es_domicilio=True).exists()

    def test_pagar_requerido_tras_registrar_sin_body_ok(self):
        """SI_REQUERIDO: registrar-domicilio y luego pagar sin objeto domicilio."""
        user = _user_pagar()
        doc = _documento(cab_req_domicilio=CabReqTipoDocumentoChoices.SI_REQUERIDO)
        forma = FormaDePagoFactory(activo=True)
        monto_dom = Decimal("4500")
        DocumentoService.registrar_domicilio(
            user, doc.id, {"activo": True, "monto": monto_dom, "nombre": "Ya"}
        )
        doc.refresh_from_db()
        total = Decimal(str(doc.tot_gran_total))
        DocumentoService.pagar_documento(
            user,
            doc.id,
            {"pagos": [{"forma_pago": forma.id, "valor_pago": total}]},
        )
        doc.refresh_from_db()
        assert doc.estado_pago == EstadoPagoChoices.PAGADO
        assert doc.domicilio_monto == monto_dom


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestTotalesConDomicilio:
    def test_recalculo_items_conserva_domicilio_en_total(self):
        from django.db.models import Sum

        from ewoa.inventory.models.documentos import DocumentoItem
        from ewoa.inventory.services.documento_item_services import DocumentoItemService

        user = _user_pagar()
        doc = _documento()
        DocumentoService.registrar_domicilio(
            user, doc.id, {"activo": True, "monto": 5000, "nombre": "X"}
        )
        doc.refresh_from_db()

        # Simula total corto (bug previo: recálculo omitía domicilio).
        doc.tot_gran_total = Decimal("1")
        doc.save(update_fields=["tot_gran_total"])

        DocumentoItemService._actualizar_totales_documento(doc.id)
        doc.refresh_from_db()
        items_sum = DocumentoItem.objects.filter(documento=doc).aggregate(
            s=Sum("tot_gran_total")
        )["s"] or Decimal("0")
        assert doc.domicilio_monto == Decimal("5000")
        assert doc.tot_gran_total == Decimal(str(items_sum)) + Decimal("5000")

    def test_sincronizar_domicilio_en_creacion_suma_total(self):
        doc = _documento(tot_gran_total=Decimal("100000"))
        doc.domicilio_activo = True
        doc.domicilio_monto = Decimal("3000")
        doc.tot_gran_total = Decimal("100000")
        doc.save(
            update_fields=["domicilio_activo", "domicilio_monto", "tot_gran_total"]
        )
        DocumentoService._sincronizar_domicilio_en_total_creacion(doc)
        doc.refresh_from_db()
        assert doc.tot_gran_total == Decimal("103000")

    def test_pagar_mismo_monto_tras_create_con_domicilio(self):
        """Create con domicilio_monto ya en total; pagar mismo monto no deja delta 0 corto."""
        user = _user_pagar()
        doc = _documento(tot_gran_total=Decimal("100000"))
        doc.domicilio_activo = True
        doc.domicilio_monto = Decimal("2000")
        doc.tot_gran_total = Decimal("100000")
        doc.save(
            update_fields=["domicilio_activo", "domicilio_monto", "tot_gran_total"]
        )
        DocumentoService._sincronizar_domicilio_en_total_creacion(doc)
        doc.refresh_from_db()
        forma = FormaDePagoFactory(activo=True)
        total = Decimal(str(doc.tot_gran_total))
        assert total == Decimal("102000")
        DocumentoService.pagar_documento(
            user,
            doc.id,
            {
                "pagos": [{"forma_pago": forma.id, "valor_pago": total}],
                "domicilio": {"activo": True, "monto": 2000, "nombre": "Mismo"},
            },
        )
        doc.refresh_from_db()
        assert doc.estado_pago == EstadoPagoChoices.PAGADO
        assert doc.tot_gran_total == Decimal("102000")
        assert doc.domicilio_monto == Decimal("2000")


@pytest.mark.django_db
@pytest.mark.unit
@pytest.mark.service
class TestPosDomicilio:
    def test_precuenta_incluye_cab_req_y_defaults_tercero(self):
        user = _user_super()
        tercero = TerceroFactory(
            activo=True,
            nombre_1="Pedro",
            apellido_1="Ruiz",
            direccion="Calle 99",
        )
        TerceroTelefono.objects.create(tercero=tercero, telefono="311000111")
        doc = _documento(
            cab_req_domicilio=CabReqTipoDocumentoChoices.SI_OPCIONAL,
            tercero=tercero,
        )
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="pos_domicilio_valor",
            defaults={"valor_numero": 4500},
        )

        payload = PosDocumentoService.generar_precuenta_pos(
            user, doc.id, imprimir=False
        )
        totales = payload["data"]["totales"]
        assert totales["cab_req_domicilio"] == CabReqTipoDocumentoChoices.SI_OPCIONAL
        assert float(totales["domicilio_valor"]) == 4500.0
        assert totales["domicilio_activo"] is False
        assert "Pedro" in (totales["domicilio_nombre"] or "")
        assert totales["domicilio_telefono"] == "311000111"
        assert totales["domicilio_direccion"] == "Calle 99"

    def test_precuenta_tipo_no_domicilio_valor_cero(self):
        user = _user_super()
        doc = _documento(cab_req_domicilio=CabReqTipoDocumentoChoices.NO)
        ConfiguracionGeneral.objects.update_or_create(
            configuracion="pos_domicilio_valor",
            defaults={"valor_numero": 4500},
        )
        payload = PosDocumentoService.generar_precuenta_pos(
            user, doc.id, imprimir=False
        )
        totales = payload["data"]["totales"]
        assert totales["cab_req_domicilio"] == 0
        assert float(totales["domicilio_valor"]) == 0.0

    @patch(
        "ewoa.pos.services.pos_documento_services.DocumentoImpresionService.imprimir_documento"
    )
    def test_pagar_pos_con_domicilio_objeto(self, mock_imp):
        mock_imp.return_value = FileResponse(
            BytesIO(b"x"), as_attachment=False, filename="x.pdf"
        )
        user = _user_super()
        doc = _documento(tot_gran_total=Decimal("100"))
        # Asegurar items/total alineados
        doc.tot_gran_total = Decimal("100")
        doc.save(update_fields=["tot_gran_total"])
        forma = FormaDePagoFactory(activo=True)
        dom = DomiciliarioFactory(activo=True)

        PosDocumentoService.pagar_documento_pos(
            user,
            doc.id,
            {
                "documento": doc.id,
                "pagos": [
                    {
                        "forma_pago": forma.id,
                        "valor_pago": 150,
                        "valor_recibido": 150,
                    }
                ],
                "domicilio": {
                    "activo": True,
                    "nombre": "Cliente POS",
                    "telefono": "300",
                    "direccion": "Dir",
                    "domiciliario_id": dom.id,
                    "monto": 50,
                },
            },
        )
        doc.refresh_from_db()
        assert doc.domicilio_activo is True
        assert doc.domicilio_monto == Decimal("50")
        assert doc.tot_gran_total == Decimal("150")

    @patch(
        "ewoa.pos.services.pos_documento_services.DocumentoImpresionService.imprimir_documento"
    )
    def test_pagar_pos_normaliza_campos_top_level(self, mock_imp):
        mock_imp.return_value = FileResponse(
            BytesIO(b"x"), as_attachment=False, filename="x.pdf"
        )
        user = _user_super()
        doc = _documento(tot_gran_total=Decimal("100"))
        doc.tot_gran_total = Decimal("100")
        doc.save(update_fields=["tot_gran_total"])
        forma = FormaDePagoFactory(activo=True)
        dom = DomiciliarioFactory(activo=True)

        PosDocumentoService.pagar_documento_pos(
            user,
            doc.id,
            {
                "documento": doc.id,
                "pagos": [
                    {
                        "forma_pago": forma.id,
                        "valor_pago": 130,
                        "valor_recibido": 130,
                    }
                ],
                "domicilio_activo": True,
                "domicilio_nombre": "Top Level",
                "domicilio_telefono": "301",
                "domicilio_direccion": "Calle Top",
                "domiciliario_id": dom.id,
                "domicilio_monto": 30,
            },
        )
        doc.refresh_from_db()
        assert doc.domicilio_nombre == "Top Level"
        assert doc.domicilio_monto == Decimal("30")
        assert doc.tot_gran_total == Decimal("130")
