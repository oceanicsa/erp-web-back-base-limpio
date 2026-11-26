"""Pruebas — informe saldos por fecha y cuenta contable."""

import os
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4
from zipfile import ZipFile

import pytest
from django.http import QueryDict

from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.saldos_fecha_cuenta_service import (
    SaldosFechaCuentaService,
)
from ewoa.contabilidad.services.saldos_fecha_excel_service import (
    SaldosFechaExcelService,
)
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
    TipoComprobanteFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informe/saldos-fecha-cuenta/"


def _error_code(response):
    return response.data["errors"][0]["code"]


def _params(cuenta_id, **extra):
    base = {
        "fecha_inicial": "2024-06-01",
        "fecha_final": "2024-06-30",
        "cuenta_contable": cuenta_id,
        "presentacion": "CU",
    }
    base.update(extra)
    return base


def _request(admin, cuenta_id, **extra):
    qp = QueryDict(mutable=True)
    for key, value in _params(cuenta_id, **extra).items():
        qp[key] = str(value)
    return SimpleNamespace(user=admin, query_params=qp)


def _response_bytes(response) -> bytes:
    if hasattr(response, "streaming_content"):
        return b"".join(response.streaming_content)
    return response.content


def _crear_tercero(descripcion: str = "Proveedor ABC") -> Tercero:
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(descripcion="CC test saldos fecha")
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"TSDF{uuid4().hex[:10]}",
        descripcion=descripcion,
        activo=True,
    )


def _seed_cuenta_con_documentos(admin):
    """Cuenta con saldo anterior y un documento en el periodo (para CU-DO / impresión)."""
    cuenta = PlanDeCuentasFactory(
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        cuenta_contable="11050599",
        descripcion="Caja informe",
    )
    tipo = TipoComprobanteFactory(codigo="050", descripcion="Egreso banco")
    tercero = _crear_tercero("Proveedor ABC")

    doc_ant = DocumentoCtFactory(
        tipo_comprobante=tipo,
        fecha_texto="2024-05-20",
        anio=2024,
        mes=5,
        dia=20,
        usuario=admin,
        tercero=tercero,
        observaciones="Saldo inicial",
    )
    DocumentoCtItemFactory(
        documento=doc_ant,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("80"),
        debito_credito="D",
    )

    doc_per = DocumentoCtFactory(
        tipo_comprobante=tipo,
        prefijo="EG",
        numero_documento=1042,
        fecha_texto="2024-06-18",
        anio=2024,
        mes=6,
        dia=18,
        usuario=admin,
        tercero=tercero,
        observaciones="Pago proveedor XYZ",
    )
    DocumentoCtItemFactory(
        documento=doc_per,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("150"),
        debito_credito="D",
    )
    DocumentoCtItemFactory(
        documento=doc_per,
        cuenta_contable=cuenta,
        tercero=tercero,
        valor_movimiento=Decimal("25"),
        debito_credito="C",
    )
    return cuenta, doc_per, tercero


@pytest.mark.django_db
class TestSaldosFechaCuentaInforme:
    def test_cu_saldos_calculados(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11050501",
            descripcion="Caja general",
        )
        tipo = TipoComprobanteFactory(codigo="001", descripcion="Nota contable")

        doc_ant = DocumentoCtFactory(
            tipo_comprobante=tipo,
            fecha_texto="2024-05-15",
            anio=2024,
            mes=5,
            dia=15,
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc_ant,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("100"),
            debito_credito="D",
        )
        DocumentoCtItemFactory(
            documento=doc_ant,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("30"),
            debito_credito="C",
        )

        doc_per = DocumentoCtFactory(
            tipo_comprobante=tipo,
            fecha_texto="2024-06-10",
            anio=2024,
            mes=6,
            dia=10,
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc_per,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("50"),
            debito_credito="D",
        )
        DocumentoCtItemFactory(
            documento=doc_per,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("20"),
            debito_credito="C",
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(cuenta.id))

        assert response.status_code == 200
        data = response.data["data"]
        assert data["fecha_inicial"] == "2024-06-01"
        assert data["fecha_final"] == "2024-06-30"
        assert data["presentacion"] == "CU"
        assert len(data["filas"]) == 1
        fila = data["filas"][0]
        assert fila["cuenta_contable"] == "11050501"
        assert fila["saldo_anterior"] == 70.0  # 100 - 30
        assert fila["debitos"] == 50.0
        assert fila["creditos"] == 20.0
        assert fila["saldo_final"] == 100.0  # 70 + 50 - 20

    def test_expande_cuenta_mayor(self, api_client, admin):
        mayor = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            cuenta_contable="11",
            descripcion="Disponible",
        )
        detalle = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11050502",
            descripcion="Caja sucursal",
            cuenta_padre=mayor,
        )
        doc = DocumentoCtFactory(fecha_texto="2024-06-05", usuario=admin)
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=detalle,
            valor_movimiento=Decimal("200"),
            debito_credito="D",
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(mayor.id))

        assert response.status_code == 200
        filas = response.data["data"]["filas"]
        assert len(filas) == 1
        assert filas[0]["cuenta_contable"] == "11050502"

    def test_cu_ti_agrupa_por_tipo(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="21050501",
        )
        tipo_a = TipoComprobanteFactory(codigo="010", descripcion="Ajuste")
        tipo_b = TipoComprobanteFactory(codigo="020", descripcion="Banco")

        for tipo, valor in ((tipo_a, "40"), (tipo_b, "60")):
            doc = DocumentoCtFactory(
                tipo_comprobante=tipo, fecha_texto="2024-06-12", usuario=admin
            )
            DocumentoCtItemFactory(
                documento=doc,
                cuenta_contable=cuenta,
                valor_movimiento=Decimal(valor),
                debito_credito="D",
            )

        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(cuenta.id, presentacion="CU-TI"))

        assert response.status_code == 200
        grupo = response.data["data"]["grupos"][0]
        assert len(grupo["tipos"]) == 2
        assert grupo["total_debitos"] == 100.0

    def test_permiso_requerido(self, api_client):
        user = UserFactory()
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        api_client.force_authenticate(user=user)

        response = api_client.get(URL, _params(cuenta.id))

        assert response.status_code == 403
        assert _error_code(response) == "INFCTSFC_001"

    def test_cuenta_no_existe(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(999999))

        assert response.status_code == 404
        assert _error_code(response) == "PUC_003"

    def test_presentacion_requerida(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        api_client.force_authenticate(user=admin)
        params = _params(cuenta.id)
        del params["presentacion"]

        response = api_client.get(URL, params)

        assert response.status_code == 400
        assert _error_code(response) == "INFCTSFC_004"

    def test_excluye_documentos_anulados(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        doc = DocumentoCtFactory(
            fecha_texto="2024-06-08",
            anulado=True,
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("500"),
            debito_credito="D",
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(cuenta.id))

        assert response.status_code == 200
        # Documento anulado no aporta movimiento; sin saldo anterior la cuenta no sale
        assert response.data["data"]["filas"] == []
        assert response.data["data"]["sin_datos"] is True

    def test_sin_filtro_cuenta_incluye_todas_con_movimiento(self, api_client, admin):
        c1 = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11050521",
        )
        c2 = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11050522",
        )
        for cuenta, valor in ((c1, "40"), (c2, "60")):
            doc = DocumentoCtFactory(fecha_texto="2024-06-10", usuario=admin)
            DocumentoCtItemFactory(
                documento=doc,
                cuenta_contable=cuenta,
                valor_movimiento=Decimal(valor),
                debito_credito="D",
            )

        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            {
                "fecha_inicial": "2024-06-01",
                "fecha_final": "2024-06-30",
                "presentacion": "CU",
            },
        )

        assert response.status_code == 200
        codigos = {f["cuenta_contable"] for f in response.data["data"]["filas"]}
        assert codigos == {"11050521", "11050522"}
        assert response.data["data"]["sin_datos"] is False

    def test_excluye_movimiento_con_documento_inventario_anulado(
        self, api_client, admin
    ):
        from ewoa.inventory.tests.factories import DocumentoFactory

        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        doc_inv = DocumentoFactory(anulado=True)
        doc_ct = DocumentoCtFactory(
            fecha_texto="2024-06-12",
            usuario=admin,
            documento_inv_origen=doc_inv,
        )
        DocumentoCtItemFactory(
            documento=doc_ct,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("900"),
            debito_credito="D",
        )

        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(cuenta.id))

        assert response.status_code == 200
        assert response.data["data"]["sin_datos"] is True
        filas = response.data["data"]["filas"]
        if filas:
            assert filas[0]["debitos"] == 0.0
        else:
            assert filas == []

    def test_cu_do_detalle_documentos(self, api_client, admin):
        cuenta, doc_per, tercero = _seed_cuenta_con_documentos(admin)

        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(cuenta.id, presentacion="CU-DO"))

        assert response.status_code == 200
        data = response.data["data"]
        assert data["presentacion"] == "CU-DO"
        grupo = data["grupos"][0]
        assert grupo["saldo_anterior"] == 80.0
        assert len(grupo["documentos"]) == 1
        doc = grupo["documentos"][0]
        assert doc["fecha"] == "2024-06-18"
        assert doc["tipo_codigo"] == "050"
        assert doc["prefijo"] == "EG"
        assert doc["numero"] == "1042"
        assert doc["tercero_descripcion"] == tercero.descripcion
        assert doc["observacion"] == "Pago proveedor XYZ"
        assert doc["debitos"] == 150.0
        assert doc["creditos"] == 25.0
        assert grupo["total_debitos"] == 150.0
        assert grupo["total_creditos"] == 25.0
        assert grupo["saldo_final"] == 205.0  # 80 + 150 - 25
        assert doc_per.prefijo in str(doc["prefijo"])

    def test_saldo_anterior_desde_saldo_contable(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11050510",
        )
        SaldoContableFactory(
            cuenta_contable=cuenta,
            anio=2024,
            mes=6,
            saldo_anterior=Decimal("500"),
            total_debitos=Decimal("0"),
            total_creditos=Decimal("0"),
        )
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            _params(
                cuenta.id,
                fecha_inicial="2024-06-01",
                fecha_final="2024-06-30",
            ),
        )
        assert response.status_code == 200
        fila = response.data["data"]["filas"][0]
        assert fila["saldo_anterior"] == 500.0
        assert fila["debitos"] == 0.0

    def test_filtro_tercero(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        tercero_a = _crear_tercero("Cliente A")
        tercero_b = _crear_tercero("Cliente B")
        for tercero, valor in ((tercero_a, "100"), (tercero_b, "200")):
            doc = DocumentoCtFactory(fecha_texto="2024-06-10", usuario=admin)
            DocumentoCtItemFactory(
                documento=doc,
                cuenta_contable=cuenta,
                tercero=tercero,
                valor_movimiento=Decimal(valor),
                debito_credito="D",
            )
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(cuenta.id, tercero=tercero_a.id))
        assert response.status_code == 200
        assert response.data["data"]["filas"][0]["debitos"] == 100.0

    def test_fecha_invalida(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(cuenta.id, fecha_inicial="2024-02-30"))
        assert response.status_code == 400
        assert _error_code(response) == "INFCTSFC_006"

    def test_rango_fechas_invalido(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            _params(
                cuenta.id,
                fecha_inicial="2024-06-30",
                fecha_final="2024-06-01",
            ),
        )
        assert response.status_code == 400
        assert _error_code(response) == "INFCTSFC_006"

    def test_formato_invalido(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(cuenta.id, formato="xml"))
        assert response.status_code == 400
        assert _error_code(response) == "INFCTSFC_006"

    def test_multiples_cuentas_contables(self, api_client, admin):
        c1 = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11050511",
        )
        c2 = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11050512",
        )
        for cuenta, valor in ((c1, "50"), (c2, "75")):
            doc = DocumentoCtFactory(fecha_texto="2024-06-10", usuario=admin)
            DocumentoCtItemFactory(
                documento=doc,
                cuenta_contable=cuenta,
                valor_movimiento=Decimal(valor),
                debito_credito="D",
            )
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            {
                "fecha_inicial": "2024-06-01",
                "fecha_final": "2024-06-30",
                "cuenta_contable": [c1.id, c2.id],
                "presentacion": "CU",
            },
        )
        assert response.status_code == 200
        codigos = {f["cuenta_contable"] for f in response.data["data"]["filas"]}
        assert codigos == {"11050511", "11050512"}

    def test_sin_datos_sin_movimientos(self, api_client, admin):
        cuenta = PlanDeCuentasFactory(tipo_cuenta=TipoCuentaChoices.DETALLE)
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params(cuenta.id))
        assert response.status_code == 200
        assert response.data["data"]["sin_datos"] is True

    def test_omite_cuentas_en_cero(self, api_client, admin):
        con_mov = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11050901",
        )
        sin_mov = PlanDeCuentasFactory(
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            cuenta_contable="11050902",
        )
        doc = DocumentoCtFactory(fecha_texto="2024-06-05", usuario=admin)
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=con_mov,
            valor_movimiento=Decimal("10"),
            debito_credito="D",
        )
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            {
                "fecha_inicial": "2024-06-01",
                "fecha_final": "2024-06-30",
                "cuenta_contable": [con_mov.id, sin_mov.id],
                "presentacion": "CU",
            },
        )
        assert response.status_code == 200
        filas = response.data["data"]["filas"]
        assert len(filas) == 1
        assert filas[0]["cuenta_contable"] == "11050901"


@pytest.mark.django_db
class TestSaldosFechaCuentaImpresion:
    """PDF y Excel con datos de documentos (no solo respuesta vacía)."""

    @pytest.mark.parametrize("presentacion", ["CU", "CU-TI", "CU-DO"])
    @patch("ewoa.contabilidad.services.saldos_fecha_cuenta_service.HTML")
    def test_pdf_incluye_datos_del_informe(
        self, mock_html_cls, presentacion, api_client, admin
    ):
        cuenta, doc_per, tercero = _seed_cuenta_con_documentos(admin)
        captured: dict = {}

        def _capture_html(string, **_kwargs):
            captured["html"] = string
            inst = MagicMock()
            inst.write_pdf.return_value = b"%PDF-1.4 mock saldos fecha"
            return inst

        mock_html_cls.side_effect = _capture_html
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            {**_params(cuenta.id, presentacion=presentacion), "formato": "pdf"},
        )

        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        body = _response_bytes(response)
        assert body.startswith(b"%PDF")
        mock_html_cls.assert_called_once()
        html = captured.get("html", "")
        assert "Saldos por fecha" in html
        assert cuenta.cuenta_contable in html
        assert cuenta.descripcion in html
        if presentacion == "CU-DO":
            assert doc_per.prefijo in html
            assert str(doc_per.numero_documento) in html
            assert "Pago proveedor XYZ" in html
            assert tercero.descripcion in html
        if presentacion == "CU-TI":
            assert "Egreso banco" in html

    @pytest.mark.parametrize("presentacion", ["CU", "CU-TI", "CU-DO"])
    def test_excel_genera_archivo_con_datos(self, presentacion, api_client, admin):
        cuenta, doc_per, _tercero = _seed_cuenta_con_documentos(admin)
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            {**_params(cuenta.id, presentacion=presentacion), "formato": "excel"},
        )

        assert response.status_code == 200
        assert "spreadsheetml" in response["Content-Type"]
        assert f"saldos_fecha_{presentacion}_" in response["Content-Disposition"]
        content = _response_bytes(response)
        assert content[:2] == b"PK"
        assert len(content) > 2000

    @patch("ewoa.contabilidad.services.saldos_fecha_cuenta_service.HTML")
    def test_servicio_pdf_cu_do_renderiza_documento(self, mock_html_cls, admin):
        cuenta, doc_per, tercero = _seed_cuenta_con_documentos(admin)
        captured: dict = {}

        def _capture_html(string, **_kwargs):
            captured["html"] = string
            inst = MagicMock()
            inst.write_pdf.return_value = b"%PDF-1.4"
            return inst

        mock_html_cls.side_effect = _capture_html
        request = _request(admin, cuenta.id, presentacion="CU-DO")
        response = SaldosFechaCuentaService.generar_pdf(request)

        assert response.status_code == 200
        html = captured["html"]
        assert doc_per.prefijo in html
        assert str(doc_per.numero_documento) in html
        assert tercero.descripcion in html

    def test_servicio_excel_cu_do_genera_xlsx(self, admin):
        cuenta, doc_per, tercero = _seed_cuenta_con_documentos(admin)
        request = _request(admin, cuenta.id, presentacion="CU-DO")
        response = SaldosFechaExcelService.export_excel(request)

        assert response.status_code == 200
        assert "spreadsheetml" in response["Content-Type"]
        content = _response_bytes(response)
        assert content[:2] == b"PK"
        with ZipFile(BytesIO(content)) as zf:
            shared = zf.read("xl/sharedStrings.xml").decode("utf-8")
            sheet = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert cuenta.cuenta_contable in shared or cuenta.cuenta_contable in sheet
        assert doc_per.prefijo in shared or doc_per.prefijo in sheet
        assert tercero.descripcion in shared


@pytest.mark.skipif(
    os.environ.get("GUARDAR_INFORMES_MUESTRA") != "1",
    reason="Solo genera muestras con GUARDAR_INFORMES_MUESTRA=1",
)
@pytest.mark.django_db
def test_saldos_fecha_export_muestra(api_client, admin):
    cuenta, _doc_per, _tercero = _seed_cuenta_con_documentos(admin)
    api_client.force_authenticate(user=admin)
    destino = Path("tmp/informes_muestra/saldos-fecha")
    destino.mkdir(parents=True, exist_ok=True)

    base_params = {
        "fecha_inicial": "2024-06-01",
        "fecha_final": "2024-06-30",
        "cuenta_contable": cuenta.id,
    }
    for presentacion in ("CU", "CU-TI", "CU-DO"):
        slug = presentacion.lower().replace("-", "_")
        params = {**base_params, "presentacion": presentacion}
        pdf = api_client.get(URL, {**params, "formato": "pdf"})
        assert pdf.status_code == 200
        (destino / f"saldos_fecha_{slug}.pdf").write_bytes(_response_bytes(pdf))
        xlsx = api_client.get(URL, {**params, "formato": "excel"})
        assert xlsx.status_code == 200
        (destino / f"saldos_fecha_{slug}.xlsx").write_bytes(_response_bytes(xlsx))

    assert (destino / "saldos_fecha_cu.pdf").stat().st_size > 0
    assert (destino / "saldos_fecha_cu_do.xlsx").stat().st_size > 0
