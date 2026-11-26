"""Pruebas del informe movimiento consulta (contabilidad)."""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Permission

from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.common.tests.factories import PeriodoFactory
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    TipoComprobanteFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informe/movimiento-consulta/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _params_base(**extra):
    base = {
        "fecha_inicial": "2026-01-01",
        "fecha_final": "2026-01-31",
    }
    base.update(extra)
    return base


def _crear_periodo(anio=2026, mes=1):
    return PeriodoFactory(anio=anio, mes=mes)


def _crear_tercero(*, identificacion="900123456", descripcion="Tercero movimiento CT"):
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(descripcion="Tipo identificación CT")
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=identificacion,
        descripcion=descripcion,
        activo=True,
    )


def _grant_view_documentoct(user):
    perm = Permission.objects.get(
        codename="view_documentoct",
        content_type__app_label="contabilidad",
        content_type__model="documentoct",
    )
    user.user_permissions.add(perm)


@pytest.mark.django_db
class TestMovimientoConsultaPermisos:
    def test_sin_permiso(self, api_client):
        user = UserFactory()
        api_client.force_authenticate(user=user)
        _crear_periodo()

        response = api_client.get(URL, _params_base())

        assert response.status_code == 403
        assert _error_code(response) == "INFCTMVTO_001"


@pytest.mark.django_db
class TestMovimientoConsultaValidaciones:
    def test_fecha_requerida(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(URL, {})

        assert response.status_code == 400
        assert _error_code(response) == "INFCTMVTO_004"

    def test_fecha_inicial_mayor_que_final(self, api_client, admin):
        api_client.force_authenticate(user=admin)

        response = api_client.get(
            URL,
            _params_base(
                fecha_inicial="2026-02-01",
                fecha_final="2026-01-31",
            ),
        )

        assert response.status_code == 400
        assert _error_code(response) == "INFCTMVTO_006"

    def test_cuenta_no_existe(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        _crear_periodo()

        response = api_client.get(URL, _params_base(cuenta_contable=999999))

        assert response.status_code == 404
        assert _error_code(response) == "PUC_003"


@pytest.mark.django_db
class TestMovimientoConsultaOk:
    def test_consulta_basica_excluye_anulados(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        _crear_periodo()
        tipo = TipoComprobanteFactory(codigo="001", descripcion="Nota contable")
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="11050501",
            descripcion="Caja general",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        )
        tercero = _crear_tercero()

        doc = DocumentoCtFactory(
            tipo_comprobante=tipo,
            prefijo="B01",
            numero_documento=100,
            anio=2026,
            mes=1,
            dia=10,
            fecha_texto="2026-01-10",
            anulado=False,
            usuario=admin,
            observaciones="Obs cabecera",
        )
        item = DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=Decimal("1500000"),
            debito_credito=DebitoCreditoChoices.DEBITO,
            observaciones="Obs ítem",
        )

        doc_anulado = DocumentoCtFactory(
            tipo_comprobante=tipo,
            prefijo="B01",
            numero_documento=101,
            anio=2026,
            mes=1,
            dia=11,
            fecha_texto="2026-01-11",
            anulado=True,
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc_anulado,
            numero_item=1,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("500"),
            debito_credito=DebitoCreditoChoices.CREDITO,
        )

        response = api_client.get(URL, _params_base())

        assert response.status_code == 200
        assert response.data["message"] == "Movimiento contable"
        assert len(response.data["data"]) == 1
        row = response.data["data"][0]
        assert row["prefijo"] == "B01"
        assert row["numero_documento"] == "100"
        assert row["item"] == item.numero_item
        assert row["debito_credito"] == "D"
        assert row["valor"] == 1500000.0
        assert row["observacion"] == "Obs ítem"
        assert row["tipo_documento"] == "001"
        assert row["cuenta"] == "11050501"
        assert row["nit"] == 900123456
        assert row["nit_descripcion"] == "Tercero movimiento CT"

    def test_retorna_debitos_y_creditos(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        _crear_periodo()
        tipo = TipoComprobanteFactory()
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)

        doc = DocumentoCtFactory(
            tipo_comprobante=tipo,
            anio=2026,
            mes=1,
            dia=5,
            fecha_texto="2026-01-05",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=cuenta,
            debito_credito=DebitoCreditoChoices.DEBITO,
            valor_movimiento=Decimal("100"),
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=2,
            cuenta_contable=cuenta,
            debito_credito=DebitoCreditoChoices.CREDITO,
            valor_movimiento=Decimal("100"),
        )

        response = api_client.get(URL, _params_base())

        assert response.status_code == 200
        assert len(response.data["data"]) == 2
        naturalezas = {row["debito_credito"] for row in response.data["data"]}
        assert naturalezas == {"D", "C"}

    def test_condicion_valor_mayor_igual(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        _crear_periodo()
        tipo = TipoComprobanteFactory()
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)

        doc = DocumentoCtFactory(
            tipo_comprobante=tipo,
            anio=2026,
            mes=1,
            dia=5,
            fecha_texto="2026-01-05",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("500"),
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=2,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("2000"),
        )

        response = api_client.get(
            URL,
            _params_base(
                **{
                    "condicion_valor[condicional]": ">=",
                    "condicion_valor[valor_minimo]": "1000",
                }
            ),
        )

        assert response.status_code == 200
        assert len(response.data["data"]) == 1
        assert response.data["data"][0]["valor"] == 2000.0

    def test_usuario_con_permiso_explicito(self, api_client):
        user = UserFactory()
        _grant_view_documentoct(user)
        _crear_periodo()
        api_client.force_authenticate(user=user)

        response = api_client.get(URL, _params_base())

        assert response.status_code == 200
        assert response.data["data"] == []

    def test_formato_invalido(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        _crear_periodo()

        response = api_client.get(URL, _params_base(formato="csv"))

        assert response.status_code == 400
        assert _error_code(response) == "INFCTMVTO_006"

    def test_export_pdf(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        _crear_periodo()
        tipo = TipoComprobanteFactory(codigo="001", descripcion="Nota contable")
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="11050501",
            descripcion="Caja general",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        )
        tercero = _crear_tercero()
        doc = DocumentoCtFactory(
            tipo_comprobante=tipo,
            prefijo="B01",
            numero_documento=100,
            anio=2026,
            mes=1,
            dia=10,
            fecha_texto="2026-01-10",
            anulado=False,
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=Decimal("1500000"),
            debito_credito=DebitoCreditoChoices.DEBITO,
        )

        response = api_client.get(URL, _params_base(formato="pdf"))

        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        contenido = b"".join(response.streaming_content)
        assert contenido[:4] == b"%PDF"
        assert (
            "movimiento_consulta_20260101_20260131.pdf"
            in response["Content-Disposition"]
        )

    def test_export_excel(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        _crear_periodo()
        tipo = TipoComprobanteFactory(codigo="001", descripcion="Nota contable")
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="11050501",
            descripcion="Caja general",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        )
        tercero = _crear_tercero()
        doc = DocumentoCtFactory(
            tipo_comprobante=tipo,
            prefijo="B01",
            numero_documento=100,
            anio=2026,
            mes=1,
            dia=10,
            fecha_texto="2026-01-10",
            anulado=False,
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=Decimal("1500000"),
            debito_credito=DebitoCreditoChoices.DEBITO,
        )

        response = api_client.get(URL, _params_base(formato="excel"))

        assert response.status_code == 200
        assert (
            response["Content-Type"]
            == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert response.content[:2] == b"PK"
        assert (
            "movimiento_consulta_20260101_20260131.xlsx"
            in response["Content-Disposition"]
        )

    def test_export_excel_credito_en_rojo(self, api_client, admin):
        from io import BytesIO

        from openpyxl import load_workbook

        api_client.force_authenticate(user=admin)
        _crear_periodo()
        tipo = TipoComprobanteFactory()
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        doc = DocumentoCtFactory(
            tipo_comprobante=tipo,
            anio=2026,
            mes=1,
            dia=5,
            fecha_texto="2026-01-05",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=1,
            cuenta_contable=cuenta,
            debito_credito=DebitoCreditoChoices.DEBITO,
            valor_movimiento=Decimal("1000"),
        )
        DocumentoCtItemFactory(
            documento=doc,
            numero_item=2,
            cuenta_contable=cuenta,
            debito_credito=DebitoCreditoChoices.CREDITO,
            valor_movimiento=Decimal("400"),
        )

        response = api_client.get(URL, _params_base(formato="excel"))

        assert response.status_code == 200
        wb = load_workbook(BytesIO(response.content))
        ws = wb.active
        colores_credito = []
        for row in ws.iter_rows(min_row=1, max_col=8):
            credito = row[7].value
            if not isinstance(credito, (int, float)) or credito == 0:
                continue
            rgb = row[7].font.color.rgb if row[7].font and row[7].font.color else ""
            colores_credito.append((credito, str(rgb).upper()))

        assert (400.0, "00DC2626") in colores_credito or any(
            v == 400.0 and c.endswith("DC2626") for v, c in colores_credito
        )
        assert all(c.endswith("DC2626") for _, c in colores_credito)
