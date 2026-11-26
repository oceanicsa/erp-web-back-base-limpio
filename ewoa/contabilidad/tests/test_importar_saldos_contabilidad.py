"""
Tests — importación masiva de saldos de cuentas contables.
"""

# pylint: disable=redefined-outer-name

from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.test import APIClient

from ewoa.common.models.periodo import EstadoPeriodoChoices
from ewoa.common.tests.factories import (
    CentroDeCostoFactory,
    PeriodoFactory,
    TerceroFactory,
)
from ewoa.contabilidad.constants.saldos_contabilidad_importacion_constants import (
    OBSERVACION_SALDOS_CUENTAS_CONTABLES,
)
from ewoa.contabilidad.models.cuenta_base_retencion import (
    TipoCuentaBaseRetencionChoices,
)
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.models.documento_ct_item import DocumentoCtItem
from ewoa.contabilidad.models.importacion_saldos_contabilidad import (
    ImportacionSaldosContabilidadEjecucion,
)
from ewoa.contabilidad.models.plan_de_cuentas import TipoCuentaChoices
from ewoa.contabilidad.models.tipo_comprobante import ClaseDocumentoComprobanteChoices
from ewoa.contabilidad.tests.factories import (
    CuentaBaseRetencionFactory,
    PlanDeCuentasFactory,
    TipoComprobanteConsecutivoFactory,
    TipoComprobanteFactory,
)
from ewoa.inventory.tests.factories import BodegaFactory
from ewoa.users.tests.factories import UserFactory

pytest_plugins = ["ewoa.contabilidad.tests.importar_saldos_fixtures"]

URL_IMPORTAR = "/api/contabilidad/importar-saldos/importar/"
URL_CAMPOS = "/api/contabilidad/importar-saldos/obtener-campos-importar/"
URL_PLANTILLA = "/api/contabilidad/importar-saldos/obtener-excel-base-importar/"


def _excel_saldos(filas) -> SimpleUploadedFile:
    wb = Workbook()
    ws = wb.active
    ws.append(
        [
            "Cuenta contable *",
            "Saldo *",
            "Naturaleza (D/C) *",
            "NIT tercero",
            "Centro de costo",
            "Tarifa",
        ]
    )
    for fila in filas:
        ws.append(fila)
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return SimpleUploadedFile(
        "saldos.xlsx",
        buffer.read(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )


@pytest.mark.django_db
class TestImportarSaldosContabilidadApi:
    def test_obtener_campos_importar(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL_CAMPOS)
        assert response.status_code == 200
        assert "Cuenta contable *" in response.data["fields"]

    def test_obtener_plantilla_excel(self, api_client, admin):
        api_client.force_authenticate(user=admin)
        response = api_client.get(URL_PLANTILLA)
        assert response.status_code == 200
        assert (
            response["Content-Type"]
            == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    def test_importar_crea_documento_cuadrado(
        self, api_client, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        excel = _excel_saldos(
            [
                ["11050501", "1500000", "D", "", "", ""],
                ["31050501", "1500000", "C", "", "", ""],
            ]
        )
        api_client = APIClient()
        api_client.force_authenticate(user=usuario_import_saldos)

        before_docs = DocumentoCt.objects.count()
        response = api_client.post(
            URL_IMPORTAR,
            {
                "file": excel,
                "periodo": ctx["periodo"].id,
                "bodega": ctx["bodega"].id,
            },
            format="multipart",
        )

        assert response.status_code == 200
        data = response.data["data"]
        assert data["cant_con_error"] == 0
        assert data["cant_creados"] == 2
        assert data["documento_id"] is not None
        assert DocumentoCt.objects.count() == before_docs + 1

        documento = DocumentoCt.objects.get(pk=data["documento_id"])
        assert documento.observaciones == OBSERVACION_SALDOS_CUENTAS_CONTABLES
        assert documento.estado_edicion == EstadoEdicionDocumentoCtChoices.CERRADO
        assert documento.tipo_comprobante.clase_documento == (
            ClaseDocumentoComprobanteChoices.SALDOS_INICIALES
        )
        assert documento.anio == 2024
        assert documento.mes == 6
        assert documento.dia == 30
        assert documento.total_debitos == Decimal("1500000")
        assert documento.total_creditos == Decimal("1500000")
        assert DocumentoCtItem.objects.filter(documento=documento).count() == 2
        assert ImportacionSaldosContabilidadEjecucion.objects.filter(
            documento=documento, cant_creados=2
        ).exists()

    def test_importar_con_errores_no_crea_documento(
        self, api_client, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        cuenta_mayor = PlanDeCuentasFactory(
            cuenta_contable="119999",
            tipo_cuenta=TipoCuentaChoices.MAYOR,
            activo=True,
        )
        excel = _excel_saldos(
            [
                [cuenta_mayor.cuenta_contable, "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        api_client = APIClient()
        api_client.force_authenticate(user=usuario_import_saldos)

        before_docs = DocumentoCt.objects.count()
        response = api_client.post(
            URL_IMPORTAR,
            {
                "file": excel,
                "periodo": ctx["periodo"].id,
            },
            format="multipart",
        )

        assert response.status_code == 200
        data = response.data["data"]
        assert data["cant_con_error"] >= 1
        assert data["documento_id"] is None
        assert DocumentoCt.objects.count() == before_docs
        assert len(data["errores_detalle"]) >= 1

    def test_importar_descuadrado_pide_confirmacion(
        self, api_client, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        excel = _excel_saldos(
            [
                ["11050501", "1500000", "D", "", "", ""],
                ["31050501", "1000000", "C", "", "", ""],
            ]
        )
        api_client = APIClient()
        api_client.force_authenticate(user=usuario_import_saldos)

        response = api_client.post(
            URL_IMPORTAR,
            {
                "file": excel,
                "periodo": ctx["periodo"].id,
            },
            format="multipart",
        )

        assert response.status_code == 200
        data = response.data["data"]
        assert data["requiere_confirmacion_descuadrado"] is True
        assert data["documento_id"] is None
        assert data["cant_creados"] == 0
        assert data.get("cant_filas_validas") == 2

    def test_importar_descuadrado_confirmado_crea_documento(
        self, api_client, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        excel = _excel_saldos(
            [
                ["11050501", "1500000", "D", "", "", ""],
                ["31050501", "1000000", "C", "", "", ""],
            ]
        )
        api_client = APIClient()
        api_client.force_authenticate(user=usuario_import_saldos)

        response = api_client.post(
            URL_IMPORTAR,
            {
                "file": excel,
                "periodo": ctx["periodo"].id,
                "confirmar_descuadrado": "true",
            },
            format="multipart",
        )

        assert response.status_code == 200
        data = response.data["data"]
        assert data["documento_id"] is not None
        documento = DocumentoCt.objects.get(pk=data["documento_id"])
        assert documento.esta_descuadrado() is True
        assert documento.estado_edicion == EstadoEdicionDocumentoCtChoices.EN_EDICION

    def test_cuenta_requiere_tercero_y_centro(
        self, api_client, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        tercero = TerceroFactory(activo=True)
        centro = CentroDeCostoFactory(activo=True, descripcion="Centro Migración")
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="23650501",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            requiere_nit=True,
            requiere_centro_costo=True,
            activo=True,
        )
        excel = _excel_saldos(
            [
                [
                    cuenta.cuenta_contable,
                    "500000",
                    "C",
                    tercero.identificacion,
                    centro.descripcion,
                    "",
                ],
                ["11050501", "500000", "D", "", "", ""],
            ]
        )
        api_client = APIClient()
        api_client.force_authenticate(user=usuario_import_saldos)

        response = api_client.post(
            URL_IMPORTAR,
            {
                "file": excel,
                "periodo": ctx["periodo"].id,
            },
            format="multipart",
        )

        assert response.status_code == 200
        data = response.data["data"]
        assert data["cant_con_error"] == 0
        assert data["documento_id"] is not None
        item = DocumentoCtItem.objects.filter(
            documento_id=data["documento_id"],
            cuenta_contable=cuenta,
        ).first()
        assert item is not None
        assert item.tercero_id == tercero.id
        assert item.centro_costo_id == centro.id


def _post_importar(client, excel, **payload):
    data = {"file": excel, **payload}
    return client.post(URL_IMPORTAR, data, format="multipart")


def _assert_error_global(response, code: str, status_code: int = 400):
    assert response.status_code == status_code
    assert response.data["errors"][0]["code"] == code
    assert response.data["message"]
    assert response.data["errors"][0]["solution"]


def _assert_errores_detalle_coherentes(errores: list):
    assert errores
    for err in errores:
        assert err["fila"] >= 2
        assert err["columna"]
        assert "valor" in err
        assert err["error"]
        assert err["tipo_error"]
        assert err["solution"]


@pytest.mark.django_db
class TestImportarSaldosErroresGlobales:
    def test_sin_permiso_403(self, setup_import_saldos):
        ctx = setup_import_saldos
        user = UserFactory()
        client = APIClient()
        client.force_authenticate(user=user)
        excel = _excel_saldos([["11050501", "1000", "D", "", "", ""]])
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        assert response.status_code == 403
        assert response.data["errors"][0]["code"] in {"IMPSAL_001", "PERMISSION_DENIED"}
        assert response.data["message"]

    def test_sin_periodo(self, usuario_import_saldos, setup_import_saldos):
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos([["11050501", "1000", "D", "", "", ""]])
        response = _post_importar(client, excel)
        _assert_error_global(response, "IMPSAL_002")

    def test_periodo_inexistente(self, usuario_import_saldos, setup_import_saldos):
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos([["11050501", "1000", "D", "", "", ""]])
        response = _post_importar(client, excel, periodo=999999999)
        _assert_error_global(response, "IMPSAL_003")

    def test_periodo_cerrado(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        ctx["periodo"].estado = EstadoPeriodoChoices.CERRADO
        ctx["periodo"].save(update_fields=["estado"])
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos([["11050501", "1000", "D", "", "", ""]])
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        _assert_error_global(response, "IMPSAL_004")

    def test_bodega_inexistente(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos([["11050501", "1000", "D", "", "", ""]])
        response = _post_importar(
            client, excel, periodo=ctx["periodo"].id, bodega=999999999
        )
        _assert_error_global(response, "IMPSAL_005")

    def test_sin_archivo(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        response = client.post(
            URL_IMPORTAR, {"periodo": ctx["periodo"].id}, format="multipart"
        )
        _assert_error_global(response, "IMPSAL_009")

    def test_archivo_no_excel(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        archivo = SimpleUploadedFile(
            "saldos.txt", b"no-excel", content_type="text/plain"
        )
        response = _post_importar(client, archivo, periodo=ctx["periodo"].id)
        _assert_error_global(response, "IMPSAL_010")

    def test_sin_tipo_comprobante_saldos_iniciales(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        ctx["tipo"].delete()
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        _assert_error_global(response, "IMPSAL_007")


@pytest.mark.django_db
class TestImportarSaldosValidacionFilas:
    def test_cuenta_no_existe_ofrece_crear(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["99999999", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        assert response.status_code == 200
        data = response.data["data"]
        assert data["documento_id"] is None
        assert data["cant_creados"] == 0
        assert data["requiere_crear_cuentas"] is True
        assert data["cuentas_faltantes"][0]["cuenta_contable"] == "99999999"

    def test_cuenta_inactiva(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="11059999",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            activo=False,
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                [cuenta.cuenta_contable, "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        assert data["documento_id"] is None
        err = data["errores_detalle"][0]
        assert "no está activa" in err["error"].lower()

    def test_saldo_cero_o_negativo(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "0", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        err = next(e for e in data["errores_detalle"] if e["columna"] == "Saldo")
        assert "mayor a cero" in err["error"].lower()

    def test_naturaleza_invalida(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "X", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        err = next(
            e for e in data["errores_detalle"] if e["columna"] == "Naturaleza (D/C)"
        )
        assert "d (débito) o c (crédito)" in err["error"].lower()

    def test_tercero_inexistente(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "D", "NIT-INEXISTENTE-999", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        err = next(e for e in data["errores_detalle"] if e["columna"] == "NIT tercero")
        assert "no existe tercero" in err["error"].lower()
        assert err["valor"] == "NIT-INEXISTENTE-999"

    def test_tercero_inactivo(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        tercero = TerceroFactory(activo=False)
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "D", tercero.identificacion, "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        err = next(e for e in data["errores_detalle"] if e["columna"] == "NIT tercero")
        assert "no está activo" in err["error"].lower()

    def test_cuenta_requiere_nit_sin_nit(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="13050599",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            requiere_nit=True,
            activo=True,
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                [cuenta.cuenta_contable, "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        err = next(
            e for e in data["errores_detalle"] if "requiere nit" in e["error"].lower()
        )
        assert err["columna"] == "NIT tercero"

    def test_centro_costo_no_existe(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        cuenta = PlanDeCuentasFactory(
            cuenta_contable="51959599",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            requiere_centro_costo=True,
            activo=True,
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                [cuenta.cuenta_contable, "1000", "D", "", "Centro Fantasma", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        err = next(
            e for e in data["errores_detalle"] if e["columna"] == "Centro de costo"
        )
        assert "no existe centro de costo" in err["error"].lower()

    def test_campo_obligatorio_vacio(self, usuario_import_saldos, setup_import_saldos):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        err = next(
            e for e in data["errores_detalle"] if e["tipo_error"] == "Campo requerido"
        )
        assert err["columna"] == "Cuenta contable"
        assert err["valor"] == "(vacío)"

    def test_todo_o_nada_una_fila_mala_no_crea_documento(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        before = DocumentoCt.objects.count()
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
                ["99999999", "500", "D", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        assert data["documento_id"] is None
        assert data["cant_creados"] == 0
        assert DocumentoCt.objects.count() == before

    def test_genera_archivo_errores(
        self, usuario_import_saldos, setup_import_saldos, monkeypatch
    ):
        ctx = setup_import_saldos
        monkeypatch.setattr(
            "ewoa.importer.utils.s3_error_reports.generate_error_report_s3",
            lambda errores, nombre: "https://s3.example/saldos-errores.xlsx",
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "0", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        assert data["archivo_errores"] == "https://s3.example/saldos-errores.xlsx"


@pytest.mark.django_db
class TestImportarSaldosReglasNegocio:
    def test_periodo_mes_13_rechazado(self, usuario_import_saldos, setup_import_saldos):
        periodo_13 = PeriodoFactory(
            anio=2024, mes=13, estado=EstadoPeriodoChoices.ABIERTO
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=periodo_13.id)
        _assert_error_global(response, "IMPSAL_015")
        assert DocumentoCt.objects.count() == 0

    def test_naturaleza_deb_cre_aceptada(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "DEB", "", "", ""],
                ["31050501", "1000", "CRE", "", "", ""],
            ]
        )
        response = _post_importar(
            client, excel, periodo=ctx["periodo"].id, bodega=ctx["bodega"].id
        )
        assert response.status_code == 200
        data = response.data["data"]
        items = DocumentoCtItem.objects.filter(documento_id=data["documento_id"])
        assert (
            items.get(cuenta_contable__cuenta_contable="11050501").debito_credito == "D"
        )
        assert (
            items.get(cuenta_contable__cuenta_contable="31050501").debito_credito == "C"
        )

    def test_cuenta_con_base_calcula_tarifa_desde_config(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        cuenta_ret = PlanDeCuentasFactory(
            cuenta_contable="23654001",
            tipo_cuenta=TipoCuentaChoices.DETALLE,
            activo=True,
        )
        CuentaBaseRetencionFactory(
            cuenta_contable=cuenta_ret,
            tipo=TipoCuentaBaseRetencionChoices.RETENCION_FUENTE,
            fecha=date(2024, 1, 1),
            porcentaje=Decimal("2.5"),
        )
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "2500", "D", "", "", ""],
                [cuenta_ret.cuenta_contable, "2500", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        data = response.data["data"]
        item = DocumentoCtItem.objects.get(
            documento_id=data["documento_id"],
            cuenta_contable=cuenta_ret,
        )
        assert item.tarifa_origen == Decimal("2.5")
        assert item.valor_tarifa_origen == Decimal("2500")
        assert item.base_tarifa_origen == Decimal("100000.000000")

    def test_reimportar_mismo_periodo_rechazada(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        payload = {"periodo": ctx["periodo"].id, "bodega": ctx["bodega"].id}
        primera = _post_importar(client, excel, **payload)
        assert primera.status_code == 200
        assert primera.data["data"]["documento_id"] is not None

        excel2 = _excel_saldos(
            [
                ["11050501", "2000", "D", "", "", ""],
                ["31050501", "2000", "C", "", "", ""],
            ]
        )
        segunda = _post_importar(client, excel2, **payload)
        _assert_error_global(segunda, "IMPSAL_013")
        assert DocumentoCt.objects.filter(anulado=False).count() == 1

    def test_varias_bodegas_exige_seleccion(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        BodegaFactory(activo=True, prefijo="B02")
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "D", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        _assert_error_global(response, "IMPSAL_014")

    def test_tarifa_en_excel_sin_cuenta_base_rechazada(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "D", "", "", "2.5"],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(
            client, excel, periodo=ctx["periodo"].id, bodega=ctx["bodega"].id
        )
        data = response.data["data"]
        err = next(e for e in data["errores_detalle"] if e["columna"] == "Tarifa")
        assert "no está configurada" in err["error"].lower()

    def test_trazabilidad_ejecucion_con_errores(
        self, usuario_import_saldos, setup_import_saldos
    ):
        ctx = setup_import_saldos
        client = APIClient()
        client.force_authenticate(user=usuario_import_saldos)
        excel = _excel_saldos(
            [
                ["11050501", "1000", "X", "", "", ""],
                ["31050501", "1000", "C", "", "", ""],
            ]
        )
        response = _post_importar(client, excel, periodo=ctx["periodo"].id)
        assert response.status_code == 200
        assert ImportacionSaldosContabilidadEjecucion.objects.filter(
            usuario=usuario_import_saldos,
            periodo=ctx["periodo"],
            cant_con_error__gte=1,
            documento__isnull=True,
        ).exists()
