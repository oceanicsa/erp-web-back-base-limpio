"""NC venta: bolsas de cabecera copiadas desde FV origen al recalcular totales."""

from decimal import Decimal

import pytest

from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.contabilidad.services.motor_reglas_contables.tipo_inventario_reglas_v1 import (
    total_cargos_cabecera_documento,
)
from ewoa.inventory.models.documentos import DocumentoItem
from ewoa.inventory.serializers.documentos import DocumentoReadSerializer
from ewoa.inventory.services.documento_item_services import DocumentoItemService
from ewoa.inventory.services.documento_services import DocumentoService
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    DocumentoPagoFactory,
    FormaDePagoFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory


@pytest.mark.django_db
class TestNcBolsasDesdeOrigen:
    def test_actualizar_totales_nc_copia_bolsas_si_origen_sin_pendiente(self):
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            cantidad_de_bolsas=1,
            valor_unitario_bolsa=Decimal("200"),
            valor_total_bolsas=Decimal("200"),
            tot_gran_total=Decimal("250200"),
        )
        DocumentoItemFactory(
            documento=fv,
            tot_gran_total=Decimal("250000"),
        )
        fv.documentos_items.update(cantidad_pendiente=Decimal("0"))
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fv,
            valor_total_bolsas=Decimal("0"),
            tot_gran_total=Decimal("0"),
        )
        DocumentoItemFactory(
            documento=nc,
            tot_gran_total=Decimal("250000"),
        )

        DocumentoItemService._actualizar_totales_documento(nc.id)

        nc.refresh_from_db()
        assert nc.valor_total_bolsas == Decimal("200")
        assert nc.tot_gran_total == Decimal("250200")

    def test_actualizar_totales_nc_copia_flete_y_domicilio_si_origen_sin_pendiente(
        self,
    ):
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            valor_flete=Decimal("5000"),
            domicilio_activo=True,
            domicilio_monto=Decimal("3000"),
            domicilio_nombre="Cliente",
            tot_gran_total=Decimal("258000"),
        )
        DocumentoItemFactory(documento=fv, tot_gran_total=Decimal("250000"))
        fv.documentos_items.update(cantidad_pendiente=Decimal("0"))
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fv,
            valor_flete=Decimal("0"),
            domicilio_activo=False,
        )
        DocumentoItemFactory(documento=nc, tot_gran_total=Decimal("250000"))

        DocumentoItemService._actualizar_totales_documento(nc.id)

        nc.refresh_from_db()
        assert nc.valor_flete == Decimal("5000")
        assert nc.domicilio_activo is True
        assert nc.domicilio_monto == Decimal("3000")
        assert nc.tot_gran_total == Decimal("258000")

    def test_nc_sin_lineas_deja_totales_y_cargos_en_cero(self):
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            valor_total_bolsas=Decimal("200"),
            tot_gran_total=Decimal("250200"),
        )
        DocumentoItemFactory(documento=fv, tot_gran_total=Decimal("250000"))
        fv.documentos_items.update(cantidad_pendiente=Decimal("0"))
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fv,
            cantidad_de_bolsas=2,
            valor_total_bolsas=Decimal("200"),
            tot_gran_total=Decimal("250200"),
        )
        item = DocumentoItemFactory(documento=nc, tot_gran_total=Decimal("250000"))
        item.delete()

        DocumentoItemService._actualizar_totales_documento(nc.id)

        nc.refresh_from_db()
        assert nc.tot_gran_total == Decimal("0")
        assert nc.valor_total_bolsas == Decimal("0")
        assert nc.cantidad_de_bolsas == 0

    def test_actualizar_totales_nc_no_copia_bolsas_si_origen_con_pendiente(self):
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            valor_total_bolsas=Decimal("200"),
        )
        DocumentoItemFactory(
            documento=fv,
            tot_gran_total=Decimal("250000"),
        )
        fv.documentos_items.update(cantidad_pendiente=Decimal("1"))
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fv,
            valor_total_bolsas=Decimal("0"),
        )
        DocumentoItemFactory(
            documento=nc,
            tot_gran_total=Decimal("100000"),
        )

        DocumentoItemService._actualizar_totales_documento(nc.id)

        nc.refresh_from_db()
        assert nc.valor_total_bolsas == Decimal("0")
        assert nc.tot_gran_total == Decimal("100000")

    def test_actualizar_totales_nc_no_suma_propina_en_tot_gran_total(self):
        usuario = UserFactory()
        forma = FormaDePagoFactory(activo=True)
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            valor_total_bolsas=Decimal("200"),
            tot_gran_total=Decimal("250200"),
        )
        DocumentoItemFactory(documento=fv, tot_gran_total=Decimal("250000"))
        fv.documentos_items.update(cantidad_pendiente=Decimal("0"))
        DocumentoPagoFactory(
            documento=fv,
            forma_pago=forma,
            valor_pago=Decimal("250200"),
            valor_propina=Decimal("10000"),
            usuario=usuario,
        )
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fv,
            valor_total_bolsas=Decimal("0"),
        )
        DocumentoItemFactory(documento=nc, tot_gran_total=Decimal("250000"))

        DocumentoItemService._actualizar_totales_documento(nc.id)

        nc.refresh_from_db()
        assert nc.valor_total_bolsas == Decimal("200")
        assert nc.tot_gran_total == Decimal("250200")
        assert (
            DocumentoItemService.propina_factura_origen_para_nc_total(nc)
            == Decimal("10000")
        )

    def test_nc_tot_cuadra_lineas_mas_cargos_cabecera_para_contabilidad(self):
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            valor_total_bolsas=Decimal("200"),
        )
        DocumentoItemFactory(documento=fv, tot_gran_total=Decimal("250000"))
        fv.documentos_items.update(cantidad_pendiente=Decimal("0"))
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fv,
        )
        DocumentoItemFactory(documento=nc, tot_gran_total=Decimal("250000"))

        DocumentoItemService._actualizar_totales_documento(nc.id)
        nc.refresh_from_db()

        total_items = sum(
            Decimal(str(i.tot_gran_total or 0))
            for i in DocumentoItem.objects.filter(documento_id=nc.id)
        )
        cargos = total_cargos_cabecera_documento(nc)
        assert total_items + cargos == nc.tot_gran_total

    def test_pagar_nc_inyecta_propina_origen_en_primera_linea(self):
        usuario = UserFactory()
        forma = FormaDePagoFactory(activo=True)
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            valor_total_bolsas=Decimal("200"),
            tot_gran_total=Decimal("250200"),
        )
        DocumentoItemFactory(documento=fv, tot_gran_total=Decimal("250000"))
        fv.documentos_items.update(cantidad_pendiente=Decimal("0"))
        DocumentoPagoFactory(
            documento=fv,
            forma_pago=forma,
            valor_pago=Decimal("250200"),
            valor_propina=Decimal("10000"),
            usuario=usuario,
        )
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fv,
            tot_gran_total=Decimal("250200"),
            valor_total_bolsas=Decimal("200"),
        )
        DocumentoItemFactory(documento=nc, tot_gran_total=Decimal("250000"))
        nc.documentos_items.update(cantidad_pendiente=Decimal("0"))

        pagos = [{"forma_pago": forma.id, "valor_pago": Decimal("250200")}]
        ajustados = DocumentoService._aplicar_propina_origen_en_pagos_nc_si_aplica(
            nc, pagos
        )
        assert ajustados[0]["propina"] == Decimal("10000")

    def test_serializer_expone_propina_factura_origen_nc(self):
        usuario = UserFactory()
        forma = FormaDePagoFactory(activo=True)
        tipo_fv = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        )
        tipo_nc = TipoDocumentoFactory(
            clase_documento=TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA,
        )
        fv = DocumentoFactory(
            tipo_de_documento=tipo_fv,
            valor_total_bolsas=Decimal("200"),
        )
        DocumentoItemFactory(documento=fv, tot_gran_total=Decimal("250000"))
        fv.documentos_items.update(cantidad_pendiente=Decimal("0"))
        DocumentoPagoFactory(
            documento=fv,
            forma_pago=forma,
            valor_pago=Decimal("250200"),
            valor_propina=Decimal("10000"),
            usuario=usuario,
        )
        nc = DocumentoFactory(
            tipo_de_documento=tipo_nc,
            factura_origen=fv,
        )
        DocumentoItemFactory(documento=nc, tot_gran_total=Decimal("250000"))
        fv.documentos_items.update(cantidad_pendiente=Decimal("0"))

        data = DocumentoReadSerializer(nc).data
        assert Decimal(str(data["propina_factura_origen_nc"])) == Decimal("10000")
