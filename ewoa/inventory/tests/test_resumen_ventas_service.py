"""
Pruebas para ResumenVentasService — columna Precio (precio unitario).
"""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.inventory.services.resumen_ventas_service import (
    ResumenVentasParamsDTO,
    ResumenVentasService,
)
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    ProductoFactory,
    SubgrupoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
class TestResumenVentasPrecioUnitario:
    def test_columna_precio_muestra_precio_unitario_ponderado(self) -> None:
        tipo_doc = TipoDocumentoFactory(activo=True)
        producto = ProductoFactory(codigo="P001", descripcion="Producto prueba")
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 10),
            estado_edicion=1,
            anulado=False,
        )

        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=Decimal("2"),
            precio_unitario=Decimal("10000"),
            precio_total=Decimal("20000"),
            tot_valor_total=Decimal("18000"),
            tot_gran_total=Decimal("22000"),
            tot_valor_iva=Decimal("2000"),
            tot_descuento=Decimal("2000"),
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=Decimal("3"),
            precio_unitario=Decimal("20000"),
            precio_total=Decimal("60000"),
            tot_valor_total=Decimal("55000"),
            tot_gran_total=Decimal("65000"),
            tot_valor_iva=Decimal("5000"),
            tot_descuento=Decimal("5000"),
        )

        params = ResumenVentasParamsDTO(
            fecha_desde="2026-06-01",
            fecha_hasta="2026-06-30",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
            incluir_impuestos=True,
        )

        datos = ResumenVentasService.calcular_datos_reporte(params)

        assert len(datos.ventas_dto) == 1
        venta = datos.ventas_dto[0]

        # Precio unitario ponderado: (20000 + 60000) / 5 = 16000
        assert venta.precio_total == Decimal("16000.00")
        assert venta.subtotal_precio == Decimal("80000")
        assert venta.cantidad == Decimal("5")
        # Total con impuestos (tot_gran_total)
        assert venta.total == Decimal("87000")
        assert venta.precio_total != venta.total

        assert datos.totales.total_precio == Decimal("80000")


@pytest.mark.django_db
class TestResumenVentasFiltroFormasPago:
    def test_incluye_documento_pagado_por_documento_pago_no_solo_cabecera(self) -> None:
        tipo_doc = TipoDocumentoFactory(activo=True)
        producto = ProductoFactory(codigo="PFP", descripcion="Producto forma pago")
        forma_efectivo = FormaDePagoFactory(activo=True, descripcion="Efectivo test")
        forma_credito = FormaDePagoFactory(activo=True, descripcion="Credito test")

        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 17),
            estado_edicion=1,
            anulado=False,
            forma_de_pago=forma_credito,
            tot_gran_total=Decimal("50000"),
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("50000"),
            precio_total=Decimal("50000"),
            tot_valor_total=Decimal("50000"),
            tot_gran_total=Decimal("50000"),
        )
        DocumentoPagoFactory(
            documento=documento,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("50000"),
            valor_propina=Decimal("0"),
            usuario=UserFactory(),
        )

        params_sin_filtro = ResumenVentasParamsDTO(
            fecha_desde="2026-06-17",
            fecha_hasta="2026-06-17",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
        )
        assert (
            len(
                ResumenVentasService.calcular_datos_reporte(
                    params_sin_filtro
                ).ventas_dto
            )
            == 1
        )

        # Con pagos registrados, la cabecera ya no decide: crédito no tiene pago.
        params_solo_cabecera = ResumenVentasParamsDTO(
            fecha_desde="2026-06-17",
            fecha_hasta="2026-06-17",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
            forma_pago_ids=[forma_credito.id],
        )
        assert (
            len(
                ResumenVentasService.calcular_datos_reporte(
                    params_solo_cabecera
                ).ventas_dto
            )
            == 0
        )

        params_solo_pago = ResumenVentasParamsDTO(
            fecha_desde="2026-06-17",
            fecha_hasta="2026-06-17",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
            forma_pago_ids=[forma_efectivo.id],
        )
        datos = ResumenVentasService.calcular_datos_reporte(params_solo_pago)
        assert len(datos.ventas_dto) == 1
        assert datos.ventas_dto[0].total == Decimal("50000")

        params_otra_forma = ResumenVentasParamsDTO(
            fecha_desde="2026-06-17",
            fecha_hasta="2026-06-17",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
            forma_pago_ids=[FormaDePagoFactory(activo=True).id],
        )
        assert (
            len(
                ResumenVentasService.calcular_datos_reporte(
                    params_otra_forma
                ).ventas_dto
            )
            == 0
        )

    def test_pago_multiple_prorratea_monto_por_forma_pago(self) -> None:
        """Venta 100 = 50 efectivo + 50 tarjeta → filtro efectivo reporta 50."""
        tipo_doc = TipoDocumentoFactory(activo=True)
        producto = ProductoFactory(codigo="PSPLIT", descripcion="Producto split")
        forma_efectivo = FormaDePagoFactory(activo=True, descripcion="Efectivo")
        forma_tarjeta = FormaDePagoFactory(activo=True, descripcion="Tarjeta")

        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 18),
            estado_edicion=1,
            anulado=False,
            forma_de_pago=forma_efectivo,
            tot_gran_total=Decimal("100"),
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("100"),
            precio_total=Decimal("100"),
            tot_valor_total=Decimal("100"),
            tot_gran_total=Decimal("100"),
        )
        usuario = UserFactory()
        DocumentoPagoFactory(
            documento=documento,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("50"),
            valor_propina=Decimal("0"),
            usuario=usuario,
        )
        DocumentoPagoFactory(
            documento=documento,
            forma_pago=forma_tarjeta,
            valor_pago=Decimal("50"),
            valor_propina=Decimal("0"),
            usuario=usuario,
        )

        params_general = ResumenVentasParamsDTO(
            fecha_desde="2026-06-18",
            fecha_hasta="2026-06-18",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
        )
        assert ResumenVentasService.calcular_datos_reporte(params_general).ventas_dto[
            0
        ].total == Decimal("100")

        params_efectivo = ResumenVentasParamsDTO(
            fecha_desde="2026-06-18",
            fecha_hasta="2026-06-18",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
            forma_pago_ids=[forma_efectivo.id],
        )
        datos_efectivo = ResumenVentasService.calcular_datos_reporte(params_efectivo)
        assert len(datos_efectivo.ventas_dto) == 1
        assert datos_efectivo.ventas_dto[0].total == Decimal("50.000000")
        assert datos_efectivo.totales.total_general == Decimal("50.000000")

        params_tarjeta = ResumenVentasParamsDTO(
            fecha_desde="2026-06-18",
            fecha_hasta="2026-06-18",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
            forma_pago_ids=[forma_tarjeta.id],
        )
        assert ResumenVentasService.calcular_datos_reporte(params_tarjeta).ventas_dto[
            0
        ].total == Decimal("50.000000")

    def test_sin_documento_pago_usa_cabecera_forma_pago_completa(self) -> None:
        """
        Documentos solo con forma en cabecera siguen reportando el 100%.
        """
        tipo_doc = TipoDocumentoFactory(activo=True)
        producto = ProductoFactory(codigo="PCAB", descripcion="Solo cabecera")
        forma_efectivo = FormaDePagoFactory(activo=True, descripcion="Efectivo cab")

        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 19),
            estado_edicion=1,
            anulado=False,
            forma_de_pago=forma_efectivo,
            tot_gran_total=Decimal("80"),
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=Decimal("1"),
            precio_total=Decimal("80"),
            tot_valor_total=Decimal("80"),
            tot_gran_total=Decimal("80"),
        )

        params = ResumenVentasParamsDTO(
            fecha_desde="2026-06-19",
            fecha_hasta="2026-06-19",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
            forma_pago_ids=[forma_efectivo.id],
        )
        datos = ResumenVentasService.calcular_datos_reporte(params)
        assert len(datos.ventas_dto) == 1
        assert datos.ventas_dto[0].total == Decimal("80")


@pytest.mark.django_db
class TestResumenVentasTotalesFormasPago:
    def test_sin_filtro_muestra_todas_las_formas_de_pago(self) -> None:
        tipo_doc = TipoDocumentoFactory(activo=True)
        producto = ProductoFactory(codigo="PTFP", descripcion="Producto totales fp")
        forma_efectivo = FormaDePagoFactory(activo=True, descripcion="Efectivo total")
        forma_tarjeta = FormaDePagoFactory(activo=True, descripcion="Tarjeta total")
        usuario = UserFactory()

        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 20),
            estado_edicion=1,
            anulado=False,
            forma_de_pago=forma_efectivo,
            tot_gran_total=Decimal("100"),
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=Decimal("1"),
            precio_total=Decimal("100"),
            tot_valor_total=Decimal("100"),
            tot_gran_total=Decimal("100"),
        )
        DocumentoPagoFactory(
            documento=documento,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("60"),
            valor_propina=Decimal("0"),
            usuario=usuario,
        )
        DocumentoPagoFactory(
            documento=documento,
            forma_pago=forma_tarjeta,
            valor_pago=Decimal("40"),
            valor_propina=Decimal("0"),
            usuario=usuario,
        )

        params = ResumenVentasParamsDTO(
            fecha_desde="2026-06-20",
            fecha_hasta="2026-06-20",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
        )
        datos = ResumenVentasService.calcular_datos_reporte(params)

        assert datos.formas_pago_totales["hay_datos"] is True
        assert datos.formas_pago_totales["total_formas"] == 2
        nombres = {item["nombre"] for item in datos.formas_pago_totales["items"]}
        assert nombres == {"Efectivo total", "Tarjeta total"}
        totales = {
            item["nombre"]: Decimal(str(item["valor"]))
            for item in datos.formas_pago_totales["items"]
        }
        assert totales["Efectivo total"] == Decimal("60")
        assert totales["Tarjeta total"] == Decimal("40")
        suma_formas = sum(item["valor"] for item in datos.formas_pago_totales["items"])
        assert suma_formas == float(datos.totales.total_general)

    def test_totales_formas_pago_cuadran_con_total_general_si_hay_propina(self) -> None:
        tipo_doc = TipoDocumentoFactory(activo=True)
        producto = ProductoFactory(codigo="PTPR", descripcion="Producto propina")
        forma_efectivo = FormaDePagoFactory(activo=True, descripcion="Efectivo propina")
        forma_tarjeta = FormaDePagoFactory(activo=True, descripcion="Tarjeta propina")
        usuario = UserFactory()

        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 22),
            estado_edicion=1,
            anulado=False,
            forma_de_pago=forma_efectivo,
            tot_gran_total=Decimal("100"),
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=Decimal("1"),
            precio_total=Decimal("100"),
            tot_valor_total=Decimal("100"),
            tot_gran_total=Decimal("100"),
        )
        DocumentoPagoFactory(
            documento=documento,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("55"),
            valor_propina=Decimal("5"),
            usuario=usuario,
        )
        DocumentoPagoFactory(
            documento=documento,
            forma_pago=forma_tarjeta,
            valor_pago=Decimal("40"),
            valor_propina=Decimal("0"),
            usuario=usuario,
        )

        params = ResumenVentasParamsDTO(
            fecha_desde="2026-06-22",
            fecha_hasta="2026-06-22",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
        )
        datos = ResumenVentasService.calcular_datos_reporte(params)

        suma_formas = sum(item["valor"] for item in datos.formas_pago_totales["items"])
        assert datos.totales.total_general == Decimal("100")
        assert suma_formas == float(datos.totales.total_general)

    def test_con_filtro_muestra_solo_formas_seleccionadas(self) -> None:
        tipo_doc = TipoDocumentoFactory(activo=True)
        producto = ProductoFactory(codigo="PTF2", descripcion="Producto filtro fp")
        forma_efectivo = FormaDePagoFactory(activo=True, descripcion="Efectivo filtro")
        forma_tarjeta = FormaDePagoFactory(activo=True, descripcion="Tarjeta filtro")
        usuario = UserFactory()

        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 21),
            estado_edicion=1,
            anulado=False,
            forma_de_pago=forma_efectivo,
            tot_gran_total=Decimal("100"),
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=Decimal("1"),
            precio_total=Decimal("100"),
            tot_valor_total=Decimal("100"),
            tot_gran_total=Decimal("100"),
        )
        DocumentoPagoFactory(
            documento=documento,
            forma_pago=forma_efectivo,
            valor_pago=Decimal("60"),
            valor_propina=Decimal("0"),
            usuario=usuario,
        )
        DocumentoPagoFactory(
            documento=documento,
            forma_pago=forma_tarjeta,
            valor_pago=Decimal("40"),
            valor_propina=Decimal("0"),
            usuario=usuario,
        )

        params = ResumenVentasParamsDTO(
            fecha_desde="2026-06-21",
            fecha_hasta="2026-06-21",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
            forma_pago_ids=[forma_efectivo.id],
        )
        datos = ResumenVentasService.calcular_datos_reporte(params)

        assert datos.formas_pago_totales["total_formas"] == 1
        assert datos.formas_pago_totales["items"][0]["nombre"] == "Efectivo filtro"
        assert datos.formas_pago_totales["items"][0]["valor"] == 60.0


@pytest.mark.django_db
class TestResumenVentasAgrupadoSubgrupo:
    def test_agrupado_por_subgrupo_consolida_lineas(self) -> None:
        tipo_doc = TipoDocumentoFactory(activo=True)
        sub_a = SubgrupoFactory(descripcion="Subgrupo A")
        sub_b = SubgrupoFactory(descripcion="Subgrupo B")
        producto_a = ProductoFactory(subgrupo=sub_a, descripcion="Prod A")
        producto_b = ProductoFactory(subgrupo=sub_b, descripcion="Prod B")
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 15),
            estado_edicion=1,
            anulado=False,
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto_a,
            cantidad=Decimal("2"),
            precio_total=Decimal("20000"),
            tot_valor_total=Decimal("20000"),
            tot_gran_total=Decimal("20000"),
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto_b,
            cantidad=Decimal("1"),
            precio_total=Decimal("5000"),
            tot_valor_total=Decimal("5000"),
            tot_gran_total=Decimal("5000"),
        )

        params = ResumenVentasParamsDTO(
            fecha_desde="2026-06-01",
            fecha_hasta="2026-06-30",
            agrupado_por="subgrupo",
            documento_ids=[tipo_doc.id],
            incluir_impuestos=True,
        )
        datos = ResumenVentasService.calcular_datos_reporte(params)

        assert len(datos.ventas_dto) == 2
        descripciones = {v.agrupacion1_desc for v in datos.ventas_dto}
        assert descripciones == {"Subgrupo A", "Subgrupo B"}

    def test_filtro_subgrupo_ids_restringe_productos(self) -> None:
        tipo_doc = TipoDocumentoFactory(activo=True)
        sub_a = SubgrupoFactory(descripcion="Subgrupo filtro A")
        sub_b = SubgrupoFactory(descripcion="Subgrupo filtro B")
        producto_a = ProductoFactory(subgrupo=sub_a)
        producto_b = ProductoFactory(subgrupo=sub_b)
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            fecha=date(2026, 6, 16),
            estado_edicion=1,
            anulado=False,
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto_a,
            cantidad=Decimal("1"),
            precio_total=Decimal("100"),
            tot_valor_total=Decimal("100"),
            tot_gran_total=Decimal("100"),
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto_b,
            cantidad=Decimal("1"),
            precio_total=Decimal("200"),
            tot_valor_total=Decimal("200"),
            tot_gran_total=Decimal("200"),
        )

        params = ResumenVentasParamsDTO(
            fecha_desde="2026-06-01",
            fecha_hasta="2026-06-30",
            agrupado_por="producto",
            documento_ids=[tipo_doc.id],
            subgrupo_ids=[sub_a.id],
            incluir_impuestos=True,
        )
        datos = ResumenVentasService.calcular_datos_reporte(params)

        assert len(datos.ventas_dto) == 1
        assert datos.ventas_dto[0].total == Decimal("100")


@pytest.mark.django_db
class TestResumenVentasAgrupacionTipoDocumento:
    def test_columna_documento_muestra_numero_no_id_interno(self) -> None:
        tipo_doc = TipoDocumentoFactory(activo=True)
        producto = ProductoFactory(codigo="DOC-TD", descripcion="Producto TD")
        documento = DocumentoFactory(
            tipo_de_documento=tipo_doc,
            prefijo="OC",
            numero_documento=8681,
            fecha=date(2026, 3, 15),
            estado_edicion=1,
            anulado=False,
        )
        DocumentoItemFactory(
            documento=documento,
            producto=producto,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("10000"),
            precio_total=Decimal("10000"),
            tot_valor_total=Decimal("10000"),
            tot_gran_total=Decimal("10000"),
        )

        params = ResumenVentasParamsDTO(
            fecha_desde="2026-03-01",
            fecha_hasta="2026-03-31",
            agrupado_por="tipo_documento",
            documento_ids=[tipo_doc.id],
            incluir_impuestos=True,
        )
        datos = ResumenVentasService.calcular_datos_reporte(params)

        assert len(datos.ventas_dto) == 1
        venta = datos.ventas_dto[0]
        assert venta.agrupacion2_desc == "8681"
        assert venta.agrupacion2_desc != str(documento.id)
        assert venta.documento_fecha == date(2026, 3, 15)
        assert venta.to_dict_formateado()["fecha_documento"] == "2026/03/15"
