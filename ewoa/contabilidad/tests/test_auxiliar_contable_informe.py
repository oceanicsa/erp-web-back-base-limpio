"""Pruebas del informe auxiliar contable."""

import os
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from django.conf import settings

from ewoa.common.models.periodo import Periodo
from ewoa.common.models.tercero import Tercero, TipoDeIdentificacion
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.services.auxiliar_contable_service import PresentacionAuxiliar
from ewoa.contabilidad.tests.factories import (
    DocumentoCtFactory,
    DocumentoCtItemFactory,
    PlanDeCuentasFactory,
    SaldoContableFactory,
    TipoComprobanteFactory,
)
from ewoa.users.tests.factories import UserFactory

URL = "/api/contabilidad/informe/auxiliar-contable/"
MUESTRAS_DIR = (
    Path(settings.ROOT_DIR) / "tmp" / "informes_muestra" / "auxiliar_contable"
)


def _guardar_muestras() -> bool:
    return os.environ.get("GUARDAR_INFORMES_MUESTRA", "").strip() in (
        "1",
        "true",
        "yes",
    )


def _escribir_muestra(nombre: str, contenido: bytes) -> Path:
    MUESTRAS_DIR.mkdir(parents=True, exist_ok=True)
    destino = MUESTRAS_DIR / nombre
    destino.write_bytes(contenido)
    return destino


def _response_bytes(response) -> bytes:
    if hasattr(response, "content"):
        return response.content
    return b"".join(response.streaming_content)


def _error_code(response):
    return response.data["errors"][0]["code"]


def _params_base(cuenta=None, **extra):
    base = {
        "fecha_inicial": "2026-01-01",
        "fecha_final": "2026-01-31",
        "presentacion": PresentacionAuxiliar.CUENTA,
    }
    if cuenta is not None:
        base["cuenta_contable"] = cuenta.pk if hasattr(cuenta, "pk") else cuenta
    base.update(extra)
    return base


def _crear_periodo(anio=2026, mes=1):
    periodo, _ = Periodo.objects.get_or_create(
        anio=anio,
        mes=mes,
        defaults={"estado": 1, "activo": True},
    )
    return periodo


def _crear_tercero(sufijo: str = "A") -> Tercero:
    tipo = TipoDeIdentificacion.objects.first()
    if tipo is None:
        tipo = TipoDeIdentificacion.objects.create(descripcion="CC auxiliar CT")
    return Tercero.objects.create(
        tipo_identificacion=tipo,
        identificacion=f"900{sufijo}{uuid4().hex[:8]}"[:15],
        descripcion=f"Tercero auxiliar {sufijo}",
        activo=True,
    )


@pytest.fixture
def datos_auxiliar_c(admin):
    _crear_periodo()
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="11050501",
        descripcion="Caja General",
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )
    SaldoContableFactory(
        anio=2026,
        mes=1,
        cuenta_contable=cuenta,
        saldo_anterior=Decimal("1000000"),
        total_debitos=Decimal("0"),
        total_creditos=Decimal("0"),
    )
    tipo = TipoComprobanteFactory(codigo="FV", activo=True)
    doc1 = DocumentoCtFactory(
        tipo_comprobante=tipo,
        prefijo="01",
        numero_documento=12345,
        anio=2026,
        mes=1,
        dia=15,
        fecha_texto="2026-01-15",
        observaciones="Venta repuestos",
        usuario=admin,
        anulado=False,
    )
    DocumentoCtItemFactory(
        documento=doc1,
        cuenta_contable=cuenta,
        valor_movimiento=Decimal("300000"),
        debito_credito="D",
        numero_item=1,
    )
    tipo_ce = TipoComprobanteFactory(codigo="CE", activo=True)
    doc2 = DocumentoCtFactory(
        tipo_comprobante=tipo_ce,
        prefijo="01",
        numero_documento=84,
        anio=2026,
        mes=1,
        dia=15,
        fecha_texto="2026-01-15",
        observaciones="Pago compra",
        usuario=admin,
        anulado=False,
    )
    DocumentoCtItemFactory(
        documento=doc2,
        cuenta_contable=cuenta,
        valor_movimiento=Decimal("200000"),
        debito_credito="C",
        numero_item=1,
    )
    return cuenta


@pytest.mark.django_db
class TestAuxiliarContableConsulta:
    def test_presentacion_cuenta_con_saldos_y_movimientos(
        self, api_client, admin, datos_auxiliar_c
    ):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params_base(datos_auxiliar_c))

        assert response.status_code == 200
        assert response.data["presentacion"] == PresentacionAuxiliar.CUENTA
        assert len(response.data["cuentas"]) == 1
        cuenta = response.data["cuentas"][0]
        assert cuenta["codigo"] == "11050501"
        assert cuenta["saldo_inicial"] == Decimal("1000000")
        assert len(cuenta["movimientos"]) == 2
        assert cuenta["movimientos"][0]["saldo_final"] == Decimal("1300000")
        assert cuenta["movimientos"][1]["saldo_final"] == Decimal("1100000")

    def test_presentacion_nit_agrupa_por_tercero(self, api_client, admin):
        _crear_periodo()
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="11050502",
            descripcion="Caja NIT",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            activo=True,
        )
        tercero = _crear_tercero("N")
        SaldoContableFactory(
            anio=2026,
            mes=1,
            cuenta_contable=cuenta,
            tercero=tercero,
            saldo_anterior=Decimal("800000"),
        )
        tipo = TipoComprobanteFactory(codigo="FV", activo=True)
        doc = DocumentoCtFactory(
            tipo_comprobante=tipo,
            anio=2026,
            mes=1,
            dia=10,
            fecha_texto="2026-01-10",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc,
            cuenta_contable=cuenta,
            tercero=tercero,
            valor_movimiento=Decimal("100000"),
            debito_credito="D",
        )
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL, _params_base(cuenta, presentacion=PresentacionAuxiliar.TERCERO)
        )

        assert response.status_code == 200
        cuenta = response.data["cuentas"][0]
        assert len(cuenta["subgrupos"]) == 1
        assert cuenta["subgrupos"][0]["saldo_inicial"] == Decimal("800000")
        assert len(cuenta["subgrupos"][0]["movimientos"]) == 1

    def test_sin_cuenta_contable_opcional(self, api_client, admin, datos_auxiliar_c):
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            {
                "fecha_inicial": "2026-01-01",
                "fecha_final": "2026-01-31",
                "presentacion": PresentacionAuxiliar.CUENTA,
            },
        )
        assert response.status_code == 200
        assert len(response.data["cuentas"]) == 1
        assert response.data["cuentas"][0]["codigo"] == "11050501"

    def test_sin_cuenta_contable_sin_datos(self, api_client, admin):
        _crear_periodo()
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            {
                "fecha_inicial": "2026-01-01",
                "fecha_final": "2026-01-31",
                "presentacion": PresentacionAuxiliar.CUENTA,
            },
        )
        assert response.status_code == 200
        assert response.data["cuentas"] == []
        assert response.data["sin_datos"] is True

    def test_fecha_rango_invalido(self, api_client, admin, datos_auxiliar_c):
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            _params_base(
                datos_auxiliar_c,
                **{
                    "fecha_inicial": "2026-03-15",
                    "fecha_final": "2026-01-01",
                },
            ),
        )
        assert response.status_code == 400
        assert _error_code(response) == "INFCTAUX_006"

    def test_saldo_inicial_con_fecha_inicial_parcial(self, api_client, admin):
        _crear_periodo()
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="11050504",
            descripcion="Caja fecha parcial",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            activo=True,
        )
        SaldoContableFactory(
            anio=2026,
            mes=1,
            cuenta_contable=cuenta,
            saldo_anterior=Decimal("1000000"),
        )
        tipo = TipoComprobanteFactory(codigo="FV", activo=True)
        doc_antes = DocumentoCtFactory(
            tipo_comprobante=tipo,
            anio=2026,
            mes=1,
            dia=5,
            fecha_texto="2026-01-05",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc_antes,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("100000"),
            debito_credito="D",
        )
        doc_rango = DocumentoCtFactory(
            tipo_comprobante=tipo,
            anio=2026,
            mes=1,
            dia=20,
            fecha_texto="2026-01-20",
            usuario=admin,
        )
        DocumentoCtItemFactory(
            documento=doc_rango,
            cuenta_contable=cuenta,
            valor_movimiento=Decimal("50000"),
            debito_credito="D",
        )
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            _params_base(
                cuenta,
                fecha_inicial="2026-01-15",
                fecha_final="2026-01-31",
            ),
        )
        assert response.status_code == 200
        cuenta_data = response.data["cuentas"][0]
        assert cuenta_data["saldo_inicial"] == Decimal("1100000")
        assert len(cuenta_data["movimientos"]) == 1
        assert cuenta_data["movimientos"][0]["saldo_final"] == Decimal("1150000")

    def test_tercero_saldo_sin_movimientos(self, api_client, admin):
        _crear_periodo()
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="11050503",
            descripcion="Caja saldo solo",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            activo=True,
        )
        tercero = _crear_tercero("S")
        SaldoContableFactory(
            anio=2026,
            mes=1,
            cuenta_contable=cuenta,
            tercero=tercero,
            saldo_anterior=Decimal("500000"),
        )
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL, _params_base(cuenta, presentacion=PresentacionAuxiliar.TERCERO)
        )
        assert response.status_code == 200
        sub = response.data["cuentas"][0]["subgrupos"][0]
        assert sub["saldo_inicial"] == Decimal("500000")
        assert sub["movimientos"] == []

    def test_cuenta_contable_array_repetido(self, api_client, admin, datos_auxiliar_c):
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            {
                "fecha_inicial": "2026-01-01",
                "fecha_final": "2026-01-31",
                "presentacion": PresentacionAuxiliar.CUENTA,
                "cuenta_contable[]": datos_auxiliar_c.pk,
            },
        )
        assert response.status_code == 200
        assert len(response.data["cuentas"]) == 1

    def test_cuenta_no_existe(self, api_client, admin):
        _crear_periodo()
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            _params_base(cuenta=999999),
        )
        assert response.status_code == 404
        assert _error_code(response) == "PUC_003"

    def test_presentacion_invalida(self, api_client, admin, datos_auxiliar_c):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params_base(datos_auxiliar_c, presentacion="X"))
        assert response.status_code == 400
        assert _error_code(response) == "INFCTAUX_005"

    def test_sin_permiso(self, api_client, datos_auxiliar_c):
        user = UserFactory()
        api_client.force_authenticate(user=user)
        response = api_client.get(URL, _params_base(datos_auxiliar_c))
        assert response.status_code == 403
        assert _error_code(response) in ("INFCTAUX_001", "PERMISSION_DENIED")


@pytest.mark.django_db
class TestAuxiliarContableExport:
    def test_pdf_inline(self, api_client, admin, datos_auxiliar_c):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params_base(datos_auxiliar_c, imprimir="true"))
        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert "auxiliar_contable_" in response["Content-Disposition"]

    def test_excel_attachment(self, api_client, admin, datos_auxiliar_c):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL, _params_base(datos_auxiliar_c, excel="true"))
        assert response.status_code == 200
        assert (
            response["Content-Type"]
            == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert response["Content-Disposition"].endswith('.xlsx"')
        assert len(response.content) > 100


@pytest.mark.django_db
@pytest.mark.informe_muestra
class TestAuxiliarContableExportMuestras:
    """
    Genera PDF y Excel en disco para revisión visual.

    Ejecutar:
        GUARDAR_INFORMES_MUESTRA=1 docker exec ewoa_testing_local_django \\
            python -m pytest ewoa/contabilidad/tests/test_auxiliar_contable_informe.py::TestAuxiliarContableExportMuestras -q

    Archivos en: erp-web-back/tmp/informes_muestra/auxiliar_contable/
    """

    @pytest.fixture(autouse=True)
    def _requiere_guardar_muestras(self):
        if not _guardar_muestras():
            pytest.skip(
                "Defina GUARDAR_INFORMES_MUESTRA=1 para escribir PDF/Excel de muestra."
            )

    @pytest.mark.parametrize(
        "presentacion",
        [
            PresentacionAuxiliar.CUENTA,
            PresentacionAuxiliar.TERCERO,
            PresentacionAuxiliar.CENTRO_COSTO,
            PresentacionAuxiliar.TERCERO_CENTRO_COSTO,
            PresentacionAuxiliar.CENTRO_COSTO_TERCERO,
        ],
    )
    def test_genera_pdf_por_presentacion(
        self, api_client, admin, datos_auxiliar_c, presentacion
    ):
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            _params_base(datos_auxiliar_c, presentacion=presentacion, imprimir="true"),
        )
        assert response.status_code == 200
        contenido = _response_bytes(response)
        assert contenido[:4] == b"%PDF"
        destino = _escribir_muestra(f"auxiliar_contable_{presentacion}.pdf", contenido)
        assert destino.is_file()
        assert destino.stat().st_size > 500

    @pytest.mark.parametrize(
        "presentacion",
        [PresentacionAuxiliar.CUENTA, PresentacionAuxiliar.TERCERO],
    )
    def test_genera_excel_por_presentacion(
        self, api_client, admin, datos_auxiliar_c, presentacion
    ):
        api_client.force_authenticate(user=admin)
        response = api_client.get(
            URL,
            _params_base(datos_auxiliar_c, presentacion=presentacion, excel="true"),
        )
        assert response.status_code == 200
        contenido = _response_bytes(response)
        assert contenido[:2] == b"PK"
        destino = _escribir_muestra(f"auxiliar_contable_{presentacion}.xlsx", contenido)
        assert destino.is_file()
        assert destino.stat().st_size > 500
