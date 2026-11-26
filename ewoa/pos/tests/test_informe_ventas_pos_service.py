"""Pruebas del informe de ventas POS."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices, EstadoPagoChoices
from ewoa.inventory.models.tipo_documento import (
    CabReqFormaPagoChoices,
    NaturalezaChoices,
)
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    GrupoFactory,
    ProductoFactory,
    TipoDocumentoFactory,
)
from ewoa.pos.services.informe_ventas_pos_service import (
    ETIQUETA_SIN_GRUPO,
    InformeVentasPosParams,
    InformeVentasPosService,
    build_params_from_dict,
)
from ewoa.users.tests.factories import UserFactory


def _user_ver_documento():
    user = UserFactory()
    user.is_superuser = True
    user.save()
    return user


@pytest.mark.django_db
@pytest.mark.unit
class TestInformeVentasPosValidacion:
    def test_fecha_desde_mayor_que_hasta(self):
        user = _user_ver_documento()
        p = InformeVentasPosParams(
            fecha_desde=date(2026, 3, 20),
            fecha_hasta=date(2026, 3, 17),
            informe_por="producto",
            bodega_id=1,
        )
        with pytest.raises(
            ValueError, match="La fecha Desde no puede ser mayor que Hasta"
        ):
            InformeVentasPosService.generar(user, p)

    def test_sin_bodega(self):
        user = _user_ver_documento()
        p = InformeVentasPosParams(
            fecha_desde=date(2026, 3, 1),
            fecha_hasta=date(2026, 3, 31),
            informe_por="producto",
            bodega_id=None,
        )
        with pytest.raises(ValueError, match="bodega"):
            InformeVentasPosService.generar(user, p)


@pytest.mark.django_db
@pytest.mark.unit
class TestInformeVentasPosDatos:
    def test_producto_incluye_todos_los_prefijos_en_bodega(self):
        user = _user_ver_documento()
        bod = BodegaFactory()
        otro = BodegaFactory()

        tipo = TipoDocumentoFactory(
            codigo="FE",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        doc_incluye = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
            fecha=date(2026, 3, 17),
            prefijo="CHI",
        )
        doc_excluye = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
            fecha=date(2026, 3, 17),
            prefijo="ZZ",
        )
        prod = ProductoFactory()

        DocumentoItemFactory(
            documento=doc_incluye,
            producto=prod,
            bodega=bod,
            bodega_destino=bod,
            cantidad=Decimal("2"),
            precio_unitario=Decimal("100"),
            tot_descuento=Decimal("0"),
            tot_valor_total=Decimal("200"),
            tot_base=Decimal("168.07"),
            tot_valor_iva=Decimal("31.93"),
            tot_gran_total=Decimal("200"),
        )
        DocumentoItemFactory(
            documento=doc_incluye,
            producto=prod,
            bodega=otro,
            bodega_destino=otro,
            cantidad=Decimal("5"),
            precio_unitario=Decimal("50"),
            tot_gran_total=Decimal("250"),
        )
        DocumentoItemFactory(
            documento=doc_excluye,
            producto=prod,
            bodega=bod,
            bodega_destino=bod,
            cantidad=Decimal("99"),
            precio_unitario=Decimal("1"),
            tot_gran_total=Decimal("99"),
        )

        p = InformeVentasPosParams(
            fecha_desde=date(2026, 3, 17),
            fecha_hasta=date(2026, 3, 17),
            informe_por="producto",
            sin_iva=False,
            bodega_id=bod.pk,
        )
        out = InformeVentasPosService.generar(user, p)
        registros = out["data"]["registros"]
        assert len(registros) == 1
        assert registros[0]["total"] == 299.0
        assert out["data"]["totales"]["total_valor"] == 299.0

    def test_sin_iva_usa_tot_valor_total(self):
        user = _user_ver_documento()
        bod = BodegaFactory()
        tipo = TipoDocumentoFactory(
            codigo="FE",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            fecha=date(2026, 3, 10),
            prefijo="X1",
        )
        prod = ProductoFactory()
        DocumentoItemFactory(
            documento=doc,
            producto=prod,
            bodega=bod,
            bodega_destino=bod,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("100"),
            tot_valor_total=Decimal("84"),
            tot_gran_total=Decimal("100"),
        )
        p = InformeVentasPosParams(
            fecha_desde=date(2026, 3, 1),
            fecha_hasta=date(2026, 3, 31),
            informe_por="producto",
            sin_iva=True,
            bodega_id=bod.pk,
        )
        out = InformeVentasPosService.generar(user, p)
        assert out["data"]["totales"]["total_valor"] == 84.0

    def test_grupo_sin_asignar_muestra_sin_grupo(self):
        """H-007: fila de agrupación por grupo no debe quedar con descripción vacía."""
        user = _user_ver_documento()
        bod = BodegaFactory()
        tipo = TipoDocumentoFactory(
            codigo="FE",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
            fecha=date(2026, 3, 17),
            prefijo="CHI",
        )
        g = GrupoFactory(descripcion="Grupo_dos")
        prod_con_grupo = ProductoFactory(grupo=g)
        prod_sin_grupo = ProductoFactory(grupo=None, subgrupo=None)

        for prod in (prod_con_grupo, prod_sin_grupo):
            DocumentoItemFactory(
                documento=doc,
                producto=prod,
                bodega=bod,
                bodega_destino=bod,
                cantidad=Decimal("1"),
                precio_unitario=Decimal("100"),
                tot_descuento=Decimal("0"),
                tot_gran_total=Decimal("100"),
            )

        p = InformeVentasPosParams(
            fecha_desde=date(2026, 3, 17),
            fecha_hasta=date(2026, 3, 17),
            informe_por="grupo",
            sin_iva=False,
            bodega_id=bod.pk,
        )
        out = InformeVentasPosService.generar(user, p)
        etiquetas = {
            r["grupo_etiqueta"]
            for r in out["data"]["registros"]
            if r.get("clave") == "grupo"
        }
        assert ETIQUETA_SIN_GRUPO in etiquetas
        assert "Grupo_dos" in etiquetas

    def test_filtra_por_bodega_cuando_se_indica(self):
        user = _user_ver_documento()
        bod = BodegaFactory()
        otro = BodegaFactory()

        tipo = TipoDocumentoFactory(
            codigo="FE",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        doc = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
            fecha=date(2026, 3, 17),
            prefijo="CHI",
        )
        prod = ProductoFactory()

        DocumentoItemFactory(
            documento=doc,
            producto=prod,
            bodega=bod,
            bodega_destino=bod,
            cantidad=Decimal("2"),
            precio_unitario=Decimal("100"),
            tot_descuento=Decimal("0"),
            tot_valor_total=Decimal("200"),
            tot_gran_total=Decimal("200"),
        )
        DocumentoItemFactory(
            documento=doc,
            producto=prod,
            bodega=otro,
            bodega_destino=otro,
            cantidad=Decimal("5"),
            precio_unitario=Decimal("50"),
            tot_gran_total=Decimal("250"),
        )

        p = InformeVentasPosParams(
            fecha_desde=date(2026, 3, 17),
            fecha_hasta=date(2026, 3, 17),
            informe_por="producto",
            sin_iva=False,
            bodega_id=bod.pk,
        )
        out = InformeVentasPosService.generar(user, p)
        assert out["data"]["totales"]["total_valor"] == 200.0

    def test_forma_pago_ordena_documentos_por_clase_fv_antes_que_nc(self):
        """Procedimiento ventas: factura de venta antes que nota crédito, aunque la NC sea más antigua."""
        user = _user_ver_documento()
        bod = BodegaFactory()
        fp = FormaDePagoFactory()
        prod = ProductoFactory()

        tipo_fv = TipoDocumentoFactory(
            codigo="FV_ORD",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        tipo_nc = TipoDocumentoFactory(
            codigo="NC_ORD",
            naturaleza=NaturalezaChoices.ENTRADA,
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )

        doc_nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
            fecha=date(2026, 3, 10),
            estado_pago=EstadoPagoChoices.PAGADO,
        )
        doc_fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
            fecha=date(2026, 3, 11),
            estado_pago=EstadoPagoChoices.PAGADO,
        )

        for doc in (doc_nc, doc_fv):
            DocumentoItemFactory(
                documento=doc,
                producto=prod,
                bodega=bod,
                bodega_destino=bod,
                cantidad=Decimal("1"),
                precio_unitario=Decimal("100"),
                tot_descuento=Decimal("0"),
                tot_gran_total=Decimal("100"),
            )

        DocumentoPagoFactory(documento=doc_nc, forma_pago=fp, valor_pago=Decimal("100"))
        DocumentoPagoFactory(documento=doc_fv, forma_pago=fp, valor_pago=Decimal("100"))

        p = InformeVentasPosParams(
            fecha_desde=date(2026, 3, 1),
            fecha_hasta=date(2026, 3, 31),
            informe_por="forma_pago",
            sin_iva=False,
            bodega_id=bod.pk,
        )
        out = InformeVentasPosService.generar(user, p)
        bloques = [r for r in out["data"]["registros"] if r.get("forma_pago_etiqueta")]
        nuestro = next(
            (b for b in bloques if len(b.get("documentos") or []) == 2), None
        )
        assert nuestro is not None
        docs = nuestro["documentos"]
        assert docs[0]["tipo_documento"] == "FV_ORD"
        assert docs[1]["tipo_documento"] == "NC_ORD"

    def test_forma_pago_excluye_documento_con_lineas_en_otra_bodega(self):
        """No sumar pago de documento completo si tiene ítems fuera de la bodega filtrada."""
        user = _user_ver_documento()
        bod = BodegaFactory()
        otro = BodegaFactory()
        fp = FormaDePagoFactory()
        prod = ProductoFactory()

        tipo = TipoDocumentoFactory(
            codigo="FV_MB",
            naturaleza=NaturalezaChoices.SALIDA,
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            cab_req_forma_pago=CabReqFormaPagoChoices.SI_UNICO,
        )
        doc_mixto = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
            fecha=date(2026, 3, 15),
            estado_pago=EstadoPagoChoices.PAGADO,
        )
        DocumentoItemFactory(
            documento=doc_mixto,
            producto=prod,
            bodega=bod,
            bodega_destino=bod,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("100"),
            tot_gran_total=Decimal("100"),
        )
        DocumentoItemFactory(
            documento=doc_mixto,
            producto=prod,
            bodega=otro,
            bodega_destino=otro,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("50"),
            tot_gran_total=Decimal("50"),
        )
        DocumentoPagoFactory(
            documento=doc_mixto, forma_pago=fp, valor_pago=Decimal("150")
        )

        doc_solo_bod = DocumentoFactory(
            tipo_de_documento=tipo,
            estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
            anulado=False,
            fecha=date(2026, 3, 15),
            estado_pago=EstadoPagoChoices.PAGADO,
        )
        DocumentoItemFactory(
            documento=doc_solo_bod,
            producto=prod,
            bodega=bod,
            bodega_destino=bod,
            cantidad=Decimal("1"),
            precio_unitario=Decimal("30"),
            tot_gran_total=Decimal("30"),
        )
        DocumentoPagoFactory(
            documento=doc_solo_bod, forma_pago=fp, valor_pago=Decimal("30")
        )

        p = InformeVentasPosParams(
            fecha_desde=date(2026, 3, 1),
            fecha_hasta=date(2026, 3, 31),
            informe_por="forma_pago",
            sin_iva=False,
            bodega_id=bod.pk,
        )
        out = InformeVentasPosService.generar(user, p)
        assert out["data"]["totales"]["total_valor"] == 30.0
        bloques = [r for r in out["data"]["registros"] if r.get("documentos")]
        assert sum(len(b["documentos"]) for b in bloques) == 1
        assert bloques[0]["documentos"][0]["valor"] == 30.0


@pytest.mark.django_db
@pytest.mark.unit
class TestBuildParams:
    def test_fecha_inicial_exige_bodega(self):
        with pytest.raises(ValueError, match="bodega"):
            build_params_from_dict(
                {
                    "fecha_inicial": "2026-03-01",
                    "fecha_final": "2026-03-31",
                    "agrupacion": "producto",
                }
            )

    def test_agrupacion_con_guión(self):
        p = build_params_from_dict(
            {
                "fecha_inicial": "2026-03-01",
                "fecha_final": "2026-03-31",
                "bodega": 9,
                "agrupacion": "forma-pago-tipo-doc",
            }
        )
        assert p.informe_por == "forma_pago"
        assert p.bodega_id == 9
