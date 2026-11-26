# pylint: disable=redefined-outer-name
"""
Importación Excel de novedades.
"""

from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from ewoa.importer.utils.s3_error_reports import create_error_excel
from ewoa.nomina.models import NominaConcepto, NominaNovedad
from ewoa.nomina.services.novedad_service import MSG_INCAPACIDAD_EN_PILA
from ewoa.nomina.tests.conftest import (
    crear_contrato,
    crear_empleado,
    grant_nomina_permissions,
)
from ewoa.nomina.tests.factories import TipoNominaFactory
from ewoa.nomina.tests.helpers_liquidacion import seed_catalogos_liquidacion

URL_IMPORTAR = "/api/nomina/novedades/importar/"
HEADERS = (
    "identificacion",
    "codigo_concepto",
    "fecha_inicio",
    "fecha_fin",
    "cantidad",
    "valor",
    "observacion",
)


@pytest.fixture
def catalogos_mensual(contrato_catalogos):
    contrato_catalogos["tipo_nomina"] = TipoNominaFactory(
        descripcion="Import test",
        numero_periodos_mes=1,
    )
    return contrato_catalogos


@pytest.fixture
def usuario_import(nomina_user):
    return grant_nomina_permissions(
        nomina_user,
        "add_nominanovedad",
        "view_nominanovedad",
    )


def _excel_bytes(filas_datos):
    wb = Workbook()
    ws = wb.active
    ws.append(list(HEADERS))
    for fila in filas_datos:
        ws.append(fila)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


@pytest.mark.django_db
def test_importar_dos_validas_una_invalida(
    api_client, usuario_import, catalogos_mensual, monkeypatch
):
    seed_catalogos_liquidacion()
    emp_a = crear_empleado(
        usuario_import, "920100301", nombre1="Import", apellido1="Uno"
    )
    emp_b = crear_empleado(
        usuario_import, "920100302", nombre1="Import", apellido1="Dos"
    )
    crear_contrato(
        usuario_import,
        emp_a,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    crear_contrato(
        usuario_import,
        emp_b,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    assert NominaConcepto.objects.filter(codigo="BONO_MANUAL").exists()
    contenido = _excel_bytes(
        [
            [
                "920100301",
                "BONO_MANUAL",
                date(2026, 9, 10),
                date(2026, 9, 12),
                "",
                50000,
                "Bono A",
            ],
            [
                "920100302",
                "BONO_MANUAL",
                "2026-09-01",
                "2026-09-30",
                "",
                75000,
                "Bono B",
            ],
            [
                "999999999",
                "BONO_MANUAL",
                "2026-09-01",
                "2026-09-30",
                "",
                1000,
                "Mal",
            ],
        ]
    )
    archivo = SimpleUploadedFile(
        "novedades.xlsx",
        contenido,
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    api_client.force_authenticate(user=usuario_import)
    monkeypatch.setattr(
        "ewoa.nomina.services.novedad_service.generate_error_report_s3",
        lambda errores, nombre: "https://example/errores.xlsx",
    )
    response = api_client.post(URL_IMPORTAR, {"file": archivo}, format="multipart")
    assert response.status_code == 200, response.data
    assert response.data["cant_creados"] == 2
    assert response.data["cant_procesados"] == 3
    assert response.data["cant_con_error"] == 1
    assert response.data["archivo_errores"] == "https://example/errores.xlsx"
    detalle = response.data["errores_detalle"][0]
    assert detalle["fila"] == 4
    libro = load_workbook(create_error_excel([detalle], "novedad de nómina"))
    hoja = libro.active
    assert hoja.cell(row=5, column=1).value == "Fila"
    assert hoja.cell(row=6, column=1).value == 4
    assert hoja.cell(row=6, column=3).value == detalle["error"]
    assert NominaNovedad.objects.count() == 2
    parcial = NominaNovedad.objects.get(empleado=emp_a)
    assert parcial.fecha_inicio == date(2026, 9, 10)
    assert parcial.fecha_fin == date(2026, 9, 12)


@pytest.mark.django_db
def test_importar_rechaza_xls(api_client, usuario_import, catalogos_mensual):
    archivo = SimpleUploadedFile(
        "novedades.xls",
        b"contenido",
        content_type="application/vnd.ms-excel",
    )
    api_client.force_authenticate(user=usuario_import)
    response = api_client.post(URL_IMPORTAR, {"file": archivo}, format="multipart")
    assert response.status_code == 400
    assert response.data["message"] == "Solo se admite .xlsx"


@pytest.mark.django_db
def test_importar_rechaza_concepto_empleador_o_provision(
    api_client, usuario_import, catalogos_mensual, monkeypatch
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(
        usuario_import, "920100303", nombre1="Import", apellido1="Clase"
    )
    crear_contrato(
        usuario_import,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    contenido = _excel_bytes(
        [
            [
                "920100303",
                "SALUD_PAT",
                "2026-09-01",
                "2026-09-30",
                "",
                1000,
                "Aporte empleador",
            ],
            [
                "920100303",
                "CESANTIAS",
                "2026-09-01",
                "2026-09-30",
                "",
                1000,
                "Provision",
            ],
        ]
    )
    archivo = SimpleUploadedFile(
        "novedades.xlsx",
        contenido,
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    api_client.force_authenticate(user=usuario_import)
    monkeypatch.setattr(
        "ewoa.nomina.services.novedad_service.generate_error_report_s3",
        lambda errores, nombre: None,
    )
    response = api_client.post(URL_IMPORTAR, {"file": archivo}, format="multipart")
    assert response.status_code == 200, response.data
    assert response.data["cant_creados"] == 0
    assert response.data["cant_con_error"] == 2
    for error in response.data["errores_detalle"]:
        assert error["error"] == "El concepto debe ser de clase empleado"
    assert NominaNovedad.objects.count() == 0


@pytest.mark.django_db
def test_importar_incapacidad_laboral_queda_en_el_error(
    api_client, usuario_import, catalogos_mensual, monkeypatch
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(
        usuario_import, "920100399", nombre1="Irene", apellido1="Import"
    )
    crear_contrato(
        usuario_import,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("1500000"),
    )
    NominaConcepto.objects.update_or_create(
        codigo="INCAPACIDAD_LABORAL",
        defaults={
            "nombre": "Incapacidad laboral",
            "descripcion": "Incapacidad laboral",
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
            "es_sistema": True,
            "activo": True,
        },
    )
    contenido = _excel_bytes(
        [
            [
                "920100399",
                "INCAPACIDAD_LABORAL",
                "2026-09-01",
                "2026-09-05",
                5,
                "",
                "Dias",
            ]
        ]
    )
    archivo = SimpleUploadedFile(
        "novedades.xlsx",
        contenido,
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    api_client.force_authenticate(user=usuario_import)
    monkeypatch.setattr(
        "ewoa.nomina.services.novedad_service.generate_error_report_s3",
        lambda errores, nombre: None,
    )
    response = api_client.post(URL_IMPORTAR, {"file": archivo}, format="multipart")
    assert response.status_code == 200, response.data
    assert response.data["cant_creados"] == 0
    assert MSG_INCAPACIDAD_EN_PILA in response.data["errores_detalle"][0]["error"]
    assert NominaNovedad.objects.count() == 0


@pytest.mark.django_db
def test_importar_hedf_en_martes_queda_en_el_error(
    api_client, usuario_import, catalogos_mensual, monkeypatch
):
    seed_catalogos_liquidacion()
    empleado = crear_empleado(
        usuario_import, "920100398", nombre1="Helena", apellido1="Festiva"
    )
    crear_contrato(
        usuario_import,
        empleado,
        catalogos_mensual,
        salario_basico=Decimal("2100000"),
    )
    NominaConcepto.objects.update_or_create(
        codigo="HEDF",
        defaults={
            "nombre": "Hora extra diurna festiva",
            "tipo": NominaConcepto.Tipo.DEVENGO,
            "clase": NominaConcepto.Clase.EMPLEADO,
            "salarial": True,
            "afecta_ibc": True,
            "tipo_valor": NominaConcepto.TipoValor.CANTIDAD,
            "recargo_pct": Decimal("75"),
            "es_sistema": True,
            "activo": True,
        },
    )
    contenido = _excel_bytes(
        [
            [
                "920100398",
                "HEDF",
                "2026-09-01",
                "2026-09-01",
                2,
                "",
                "Martes",
            ]
        ]
    )
    archivo = SimpleUploadedFile(
        "novedades.xlsx",
        contenido,
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    api_client.force_authenticate(user=usuario_import)
    monkeypatch.setattr(
        "ewoa.nomina.services.novedad_service.generate_error_report_s3",
        lambda errores, nombre: None,
    )
    response = api_client.post(URL_IMPORTAR, {"file": archivo}, format="multipart")
    assert response.status_code == 200, response.data
    assert response.data["cant_creados"] == 0
    assert "HEDF" in response.data["errores_detalle"][0]["error"]
    assert NominaNovedad.objects.count() == 0
