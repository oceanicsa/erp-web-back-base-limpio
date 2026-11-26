"""Pruebas de hallazgos PDF: columnas parciales, campos nuevos y mensajes claros."""

from io import BytesIO

import pytest
from openpyxl import Workbook

from ewoa.common.models.pais import Pais
from ewoa.importer.models.core import ImportarCorePais, ImportarCoreTipoDeInventario
from ewoa.importer.models.inventory import (
    ImportarInventoryFormaDePago,
    ImportarInventoryTipoDocumento,
)
from ewoa.importer.utils import get_import_instances_from_excel
from ewoa.importer.validacion_importacion import (
    validar_campos_obligatorios_forma_pago,
    validar_campos_obligatorios_pais,
    validar_campos_obligatorios_tercero,
    validar_campos_obligatorios_tipo_documento,
    validar_fila_importacion,
)
from ewoa.inventory.models.forma_pago import FormaDePago

pytestmark = pytest.mark.django_db


def _excel_con_filas(encabezados, filas):
    wb = Workbook()
    ws = wb.active
    ws.append(encabezados)
    for fila in filas:
        ws.append(fila)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


class TestFormaDePagoImportacion:
    def test_acepta_solo_columna_descripcion_obligatoria(self):
        buf = _excel_con_filas(["Descripción"], [["Efectivo QA"]])

        instances, errores = get_import_instances_from_excel(
            buf, ImportarInventoryFormaDePago, None
        )

        assert not errores
        assert len(instances) == 1
        assert instances[0].descripcion == "Efectivo QA"

    def test_modelo_importador_incluye_campos_plantilla(self):
        instancia = ImportarInventoryFormaDePago(
            descripcion="Transferencia",
            para_compras=True,
            para_ventas=False,
            es_efectivo=False,
        )
        campos = instancia.obtener_campos_con_valor()
        assert campos["para_compras"] is True
        assert campos["para_ventas"] is False
        assert campos["es_efectivo"] is False

    def test_validar_obligatorios_forma_pago(self):
        errores = validar_campos_obligatorios_forma_pago({})
        assert any(t == "Descripción" for t, _ in errores)


class TestTipoDocumentoImportacion:
    def test_modelo_importador_incluye_modo_interfaz_cxp(self):
        instancia = ImportarInventoryTipoDocumento(
            codigo="FV",
            descripcion="Factura venta",
            naturaleza="S",
            modo_interfaz_cxp=1,
        )
        campos = instancia.obtener_campos_con_valor()
        assert campos["modo_interfaz_cxp"] == 1

    def test_validar_obligatorios_tipo_documento(self):
        errores = validar_campos_obligatorios_tipo_documento({"descripcion": "Factura"})
        titulos = {t for t, _ in errores}
        assert "Naturaleza" in titulos
        assert "Código" not in titulos

    def test_operador_crediticio_acepta_1_como_si_opcional(self):
        campos = (
            ImportarInventoryTipoDocumento()
            .destination_model()
            .obtener_campos_importar()
        )
        errores = validar_fila_importacion(
            campos,
            {
                "descripcion": "Factura venta",
                "naturaleza": "S",
                "cab_req_operador_crediticio": 1,
            },
        )
        assert not any(
            titulo == "Cabecera requiere operador crediticio"
            for titulo, _, _ in errores
        )

    def test_mensaje_opciones_invalidas_con_etiquetas_traducidas(self):
        campos = (
            ImportarInventoryTipoDocumento()
            .destination_model()
            .obtener_campos_importar()
        )
        errores = validar_fila_importacion(
            campos,
            {
                "descripcion": "Factura venta",
                "naturaleza": "S",
                "modo_interfaz_cxc": "invalido",
            },
        )
        assert errores
        titulo, _, mensaje = errores[-1]
        assert titulo == "Modo interfaz CxC"
        assert "no es válido" in mensaje
        assert "Sin interfaz" in mensaje

    def test_acepta_solo_columnas_requeridas(self):
        buf = _excel_con_filas(
            ["Descripción", "Naturaleza"],
            [["Nota crédito", "E"]],
        )

        instances, errores = get_import_instances_from_excel(
            buf, ImportarInventoryTipoDocumento, None
        )

        assert not errores
        assert len(instances) == 1
        assert instances[0].descripcion == "Nota crédito"
        assert instances[0].naturaleza == "E"
        # Código de staging es placeholder auto; no viene del Excel.
        assert str(instances[0].codigo).startswith("tmp")


class TestPaisImportacion:
    def test_validar_faclatam_id_invalido(self):
        campos = Pais.obtener_campos_importar()
        errores = validar_fila_importacion(
            campos,
            {
                "descripcion": "País Test",
                "codigo_dane": "170",
                "codigo_iso": "CO",
                "faclatam_id": 0,
            },
        )
        assert any(
            "Faclatam" in col or "faclatam" in err.lower() for col, _, err in errores
        )

    def test_validar_descripcion_obligatoria(self):
        errores = validar_campos_obligatorios_pais({})
        assert any(t == "Descripción" for t, _ in errores)

    def test_add_or_create_omite_faclatam_vacio(self):
        instancia = ImportarCorePais(descripcion="País Sin Faclatam")
        instancia.add_or_create(save_import_instance=False)
        pais = Pais.objects.get(descripcion="País Sin Faclatam")
        assert pais.faclatam_id is None


class TestTipoInventarioImportacion:
    def test_acepta_solo_descripcion(self):
        from ewoa.inventory.models.tipo_inventario import TipoDeInventario

        campos = TipoDeInventario.obtener_campos_importar()
        buf = _excel_con_filas(["Descripción"], [["Servicio QA"]])

        instances, errores = get_import_instances_from_excel(
            buf, ImportarCoreTipoDeInventario, None
        )

        assert not errores
        assert len(instances) == 1
        assert instances[0].descripcion == "Servicio QA"

    def test_importa_tipo_inventario_servicio(self):
        from ewoa.inventory.models.tipo_inventario import (
            TipoDeInventario,
            TipoInventarioClasificacionChoices,
        )

        campos = TipoDeInventario.obtener_campos_importar()
        buf = _excel_con_filas(
            ["Descripción", "Tipo inventario"],
            [["Mercadería QA", TipoInventarioClasificacionChoices.MERCANCIA]],
        )

        instances, errores = get_import_instances_from_excel(
            buf, ImportarCoreTipoDeInventario, None
        )

        assert not errores
        assert len(instances) == 1
        instances[0].add_or_create(save_import_instance=False)
        tipo = TipoDeInventario.objects.get(descripcion="Mercadería QA")
        assert tipo.tipo_inventario == TipoInventarioClasificacionChoices.MERCANCIA


class TestTerceroValidacionObligatoria:
    def test_exige_tipo_identificacion_e_identificacion(self):
        errores = validar_campos_obligatorios_tercero({})
        titulos = {t for t, _ in errores}
        assert "Tipo De Identificación" in titulos
        assert "Identificación" in titulos

    def test_tipo_identificacion_inexistente_mensaje_claro(self):
        errores = validar_campos_obligatorios_tercero(
            {
                "tipo_identificacion_codigo": "99999",
                "identificacion": "123",
            }
        )
        assert any(
            "No se encontró el tipo de identificación" in msg for _, msg in errores
        )
