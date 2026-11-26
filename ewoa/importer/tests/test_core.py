import os
from io import BytesIO

import pytest
from openpyxl import Workbook, load_workbook

from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.importer.models.contabilidad import ImportarContabilidadPlanDeCuentas
from ewoa.importer.utils import (
    _build_excel_column_map,
    _fila_excel_importacion,
    _row_values_by_campos,
    get_import_instances_from_excel,
)

pytestmark = pytest.mark.django_db


CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))


def test_get_import_instances_plantilla_unno_datos_desde_fila_6():
    """
    Cabecera Unno: encabezados fila 5, datos fila 6+ (como legacy fila 2).
    """
    from ewoa.core.models.mixins import obtener_excel_base_de_campos

    campos = PlanDeCuentas.obtener_campos_importar()
    response = obtener_excel_base_de_campos(
        campos,
        PlanDeCuentas._meta.verbose_name,
        modelo_cls=PlanDeCuentas,
    )
    wb = load_workbook(BytesIO(response.content))
    ws = wb.active
    ws.cell(row=6, column=1, value="88")
    ws.cell(row=6, column=2, value="Cuenta prueba Unno")
    ws.cell(row=6, column=3, value="M")
    ws.cell(row=6, column=4, value="D")
    ws.cell(row=6, column=5, value="N")
    ws.cell(row=6, column=6, value="N")
    ws.cell(row=6, column=7, value="")

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    instances, errores = get_import_instances_from_excel(
        buf, ImportarContabilidadPlanDeCuentas, None
    )

    assert not errores
    assert len(instances) == 1
    assert instances[0].cuenta_contable == "88"
    assert instances[0]._fila_excel == 6

    # Sin autofiltro en plantilla
    assert ws.auto_filter.ref is None


def test_build_excel_column_map_reconoce_encabezados_plantilla_puc():
    """La plantilla oficial usa títulos con opciones, p.

    ej. 'Tipo cuenta (M: Mayor, D: Detalle)'.
    """
    campos = PlanDeCuentas.obtener_campos_importar()
    header_row = tuple(str(c) for c in campos)
    column_map = _build_excel_column_map(header_row, campos)

    assert column_map is not None
    assert set(column_map.values()) == {c.llave for c in campos}


def test_row_values_by_campos_lee_tipo_cuenta_desde_plantilla_oficial():
    campos = PlanDeCuentas.obtener_campos_importar()
    header_row = tuple(str(c) for c in campos)
    column_map = _build_excel_column_map(header_row, campos)
    row = ("1110", "BANCOS", "M", "D", "N", "N", "11")

    values = _row_values_by_campos(row, campos, column_map)

    assert values[2] == "M"
    assert values[3] == "D"


def test_get_import_instances_guarda_fila_excel_original():
    campos = PlanDeCuentas.obtener_campos_importar()
    wb = Workbook()
    ws = wb.active
    ws.append([str(c) for c in campos])
    ws.append(["99", "Cuenta larga", "M", "D", "N", "N", ""])
    ws.append(["1", "Clase", "M", "D", "N", "N", ""])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    instances, _ = get_import_instances_from_excel(
        buf, ImportarContabilidadPlanDeCuentas, None
    )

    filas_por_cuenta = {inst.cuenta_contable: inst._fila_excel for inst in instances}
    assert filas_por_cuenta == {"99": 2, "1": 3}


def test_build_excel_column_map_incompleto_usa_lectura_posicional():
    """
    Si faltan encabezados, no usar mapeo parcial (evita columnas en None).
    """
    campos = PlanDeCuentas.obtener_campos_importar()
    header_row = ("Cuenta contable", "Descripción")
    column_map = _build_excel_column_map(
        header_row,
        campos,
        import_model=ImportarContabilidadPlanDeCuentas,
    )
    assert column_map is None


def test_get_import_instances_archivo_exportado_con_columnas_extra():
    """
    Un Excel exportado (con Activo y fechas) no debe desalinear el PUC.
    """
    wb = Workbook()
    ws = wb.active
    ws.append(
        [
            "Cuenta contable",
            "Descripción",
            "Tipo cuenta",
            "Naturaleza",
            "Requiere NIT",
            "Requiere centro de costo",
            "Cuenta padre",
            "Activo",
            "Fecha creación",
            "Fecha actualización",
        ]
    )
    ws.append(["11", "Bancos", "M", "D", "No", "No", "1", "Sí", "", ""])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    instances, errores = get_import_instances_from_excel(
        buf, ImportarContabilidadPlanDeCuentas, None
    )

    assert not errores
    assert len(instances) == 1
    inst = instances[0]
    assert inst.cuenta_contable == "11"
    assert inst.descripcion == "Bancos"
    assert inst.cuenta_padre_contable in (None, "", "1")


def test_cuenta_padre_ignora_valores_booleanos():
    inst = ImportarContabilidadPlanDeCuentas(
        cuenta_contable="1",
        descripcion="Clase",
        tipo_cuenta="M",
        naturaleza="D",
        cuenta_padre_contable="No",
    )
    assert inst._normalizar_cuenta_padre_contable("No") == ""
    assert inst._normalizar_cuenta_padre_contable("N") == ""


def test_fila_excel_importacion_no_usa_orden_de_procesamiento():
    inst = ImportarContabilidadPlanDeCuentas(cuenta_contable="2305")
    inst._fila_excel = 191
    assert _fila_excel_importacion(inst, fallback=2) == 191


def test_create_error_excel_diseno_unno():
    from ewoa.importer.utils.s3_error_reports import create_error_excel

    detalle = {"fila": 6, "columna": "Descripción", "error": "Campo obligatorio"}
    libro = load_workbook(
        create_error_excel([detalle], "plan de cuentas"),
    )
    hoja = libro.active
    assert hoja.title == "Errores de Importación"
    assert hoja.cell(row=1, column=1).value == "Unno"
    assert hoja.cell(row=5, column=1).value == "Fila"
    assert hoja.cell(row=6, column=1).value == 6
    assert hoja.cell(row=6, column=3).value == "Campo obligatorio"
