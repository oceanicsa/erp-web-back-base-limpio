"""Pruebas — generación y exportación local de Excel exógena (todos los formatos)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from xlrd import open_workbook

from ewoa.contabilidad.constants.dian_exogena_generar import FORMATOS_IMPLEMENTADOS
from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
    payload_generar_formato,
    payload_generar_todos,
    setup_formato_exogena,
    setup_todos_formatos_implementados,
)
from ewoa.contabilidad.tests.test_dian_exogena_generar_formato import (
    URL,
    _dar_permiso_generar,
)

OUTPUT_DIR = Path(__file__).resolve().parent / "output" / "exogena_generados"


URL_TODOS = "/api/contabilidad/informacion-exogena/generar-todos/"


@pytest.mark.django_db
def test_generar_todos_devuelve_excel_con_todas_las_hojas(api_client, admin):
    cuenta_anticipo = setup_todos_formatos_implementados(anio=2024)
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL_TODOS,
        payload_generar_todos(anio=2024, cuenta_anticipo=cuenta_anticipo),
        format="json",
    )

    assert (
        response.status_code == 200
    ), f"generar-todos: {getattr(response, 'data', response.content[:200])}"
    assert response["Content-Type"] == "application/vnd.ms-excel"
    assert 'filename="Anexos_dian_2024.xls"' in response["Content-Disposition"]
    assert response.content[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

    libro = open_workbook(file_contents=BytesIO(response.content).read())
    for codigo_formato in sorted(FORMATOS_IMPLEMENTADOS):
        assert str(codigo_formato) in libro.sheet_names()
        hoja = libro.sheet_by_name(str(codigo_formato))
        assert hoja.nrows >= 1


@pytest.mark.django_db
@pytest.mark.parametrize("codigo_formato", sorted(FORMATOS_IMPLEMENTADOS))
def test_generar_cada_formato_devuelve_excel(api_client, admin, codigo_formato):
    formato, extra = setup_formato_exogena(codigo_formato)
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL,
        payload_generar_formato(formato, **extra),
        format="json",
    )

    assert (
        response.status_code == 200
    ), f"Formato {codigo_formato}: {getattr(response, 'data', response.content[:200])}"
    assert response["Content-Type"] == "application/vnd.ms-excel"
    assert response.content[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

    libro = open_workbook(file_contents=BytesIO(response.content).read())
    assert str(codigo_formato) in libro.sheet_names()
    hoja = libro.sheet_by_name(str(codigo_formato))
    assert hoja.nrows >= 1
    if codigo_formato == 1647:
        assert hoja.cell_value(1, 0) == float(codigo_formato)
        assert hoja.cell_value(1, 10) > 0
        assert hoja.cell_value(1, 11) > 0


@pytest.mark.django_db
def test_generar_excel_guardar_archivos_en_proyecto(api_client, admin):
    """
    Genera un .xls por cada formato implementado y lo guarda en:
    ewoa/contabilidad/tests/output/exogena_generados/
    Abre esos archivos con Excel/LibreOffice para revisión visual.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    generados: list[Path] = []
    for codigo_formato in sorted(FORMATOS_IMPLEMENTADOS):
        formato, extra = setup_formato_exogena(codigo_formato)
        response = api_client.post(
            URL,
            payload_generar_formato(formato, anio=2024, **extra),
            format="json",
        )
        assert response.status_code == 200, f"Formato {codigo_formato} falló"

        ruta = OUTPUT_DIR / f"Anexos_dian_2024_{codigo_formato}.xls"
        ruta.write_bytes(response.content)
        generados.append(ruta)

        libro = open_workbook(file_contents=response.content)
        assert str(codigo_formato) in libro.sheet_names()

    assert len(generados) == len(FORMATOS_IMPLEMENTADOS)
    readme = OUTPUT_DIR / "README.txt"
    readme.write_text(
        "Archivos generados por test_generar_excel_guardar_archivos_en_proyecto.\n"
        f"Total: {len(generados)} formatos.\n"
        "Formatos: " + ", ".join(str(f) for f in sorted(FORMATOS_IMPLEMENTADOS)) + "\n",
        encoding="utf-8",
    )

    print(f"\n>>> Excel exógena guardados en: {OUTPUT_DIR}")
    for ruta in generados:
        print(f"    {ruta.name} ({ruta.stat().st_size} bytes)")


@pytest.mark.django_db
def test_generar_todos_guardar_archivo_en_proyecto(api_client, admin):
    """
    Genera el .xls de generar-todos (todas las hojas llenas) y lo guarda en:
    ewoa/contabilidad/tests/output/exogena_generados/Anexos_dian_2024.xls
    Abre ese archivo con Excel/LibreOffice para revisión visual.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    cuenta_anticipo = setup_todos_formatos_implementados(anio=2024)
    _dar_permiso_generar(admin)
    api_client.force_authenticate(user=admin)

    response = api_client.post(
        URL_TODOS,
        payload_generar_todos(anio=2024, cuenta_anticipo=cuenta_anticipo),
        format="json",
    )
    assert (
        response.status_code == 200
    ), f"generar-todos: {getattr(response, 'data', response.content[:200])}"

    ruta = OUTPUT_DIR / "Anexos_dian_2024.xls"
    ruta.write_bytes(response.content)

    libro = open_workbook(file_contents=response.content)
    for codigo_formato in sorted(FORMATOS_IMPLEMENTADOS):
        assert str(codigo_formato) in libro.sheet_names()
        hoja = libro.sheet_by_name(str(codigo_formato))
        if codigo_formato == 1647:
            assert hoja.cell_value(1, 0) == float(codigo_formato)
            assert hoja.cell_value(1, 10) > 0
            assert hoja.cell_value(1, 11) > 0

    print(
        f"\n>>> Excel generar-todos guardado en: {ruta} ({ruta.stat().st_size} bytes)"
    )
