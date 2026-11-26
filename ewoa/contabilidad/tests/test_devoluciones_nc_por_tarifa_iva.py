"""
Devoluciones NC repartidas por tarifa IVA (ítems de factura).
"""

from datetime import date
from decimal import Decimal

import pytest

from ewoa.contabilidad.services.motor_reglas_contables.cxc_recibo_parametros_v1 import (
    acumular_devoluciones_nc_documento,
)
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
)
from ewoa.contabilidad.tests.factories import (
    TipoInventarioTarifaIvaCuentaContableFactory,
)
from ewoa.core.tests.factories import TerceroFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_inventario import TipoInventarioClasificacionChoices
from ewoa.inventory.tests.factories import (
    BodegaFactory,
    CentroDeCostoFactory,
    DianTarifaIvaFactory,
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TipoDeInventarioFactory,
    TipoDocumentoFactory,
)
from ewoa.users.tests.factories import UserFactory

FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA


@pytest.mark.django_db
def test_acumular_devoluciones_nc_reparte_por_tarifa_iva():
    tipo_doc = TipoDocumentoFactory(clase_documento=FV, activo=True)
    tipo_inv = TipoDeInventarioFactory(
        activo=True,
        es_servicio=True,
        controla_inventario=False,
        tipo_inventario=TipoInventarioClasificacionChoices.SERVICIO,
    )
    tarifa_19 = DianTarifaIvaFactory(
        porcentaje=Decimal("19"), exento=False, excluido=False, activo=True
    )
    tarifa_5 = DianTarifaIvaFactory(
        porcentaje=Decimal("5"), exento=False, excluido=False, activo=True
    )
    cuenta_dev_19 = cuenta_detalle_contabilidad()
    cuenta_dev_5 = cuenta_detalle_contabilidad()
    cuenta_proceso = cuenta_detalle_contabilidad()
    registro, _ = parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_inv,
        clase_documento=FV,
        tarifa_iva=tarifa_19,
        cuenta_proceso=cuenta_proceso,
        cuenta_devoluciones_tarifa=cuenta_dev_19,
    )
    tarifa_row_19 = registro.tarifas_iva.get(tarifa_iva_id=tarifa_19.pk)
    TipoInventarioTarifaIvaCuentaContableFactory(
        tipo_inventario_cuenta=registro,
        tarifa_iva=tarifa_5,
        cuenta_contable_proceso=cuenta_proceso,
        cuenta_contable_iva=tarifa_row_19.cuenta_contable_iva,
        cuenta_contable_inventario=tarifa_row_19.cuenta_contable_inventario,
        cuenta_contable_costo=tarifa_row_19.cuenta_contable_costo,
        cuenta_contable_devoluciones=cuenta_dev_5,
    )
    bodega = BodegaFactory(activo=True)
    tercero = TerceroFactory(activo=True)
    doc = DocumentoFactory(
        tipo_de_documento=tipo_doc,
        forma_de_pago=FormaDePagoFactory(activo=True),
        prefijo=bodega.prefijo,
        fecha=date(2026, 6, 15),
        tercero=tercero,
        tot_gran_total=Decimal("1260"),
        usuario=UserFactory(is_superuser=True),
        anulado=False,
    )
    for numero, tarifa, base, iva in (
        (1, tarifa_19, Decimal("1000"), Decimal("190")),
        (2, tarifa_5, Decimal("200"), Decimal("10")),
    ):
        DocumentoItemFactory(
            documento=doc,
            numero_item=numero,
            bodega=bodega,
            producto=ProductoFactory(
                activo=True,
                tipo_inventario=tipo_inv,
                tarifa_iva=tarifa,
            ),
            centro_costo=CentroDeCostoFactory(activo=True),
            tercero=tercero,
            tot_base=base,
            tot_valor_iva=iva,
            impuesto_iva=tarifa,
            tot_gran_total=base + iva,
        )
    dest: dict[int, Decimal] = {}
    acumular_devoluciones_nc_documento(doc, Decimal("1400"), dest)
    assert dest[cuenta_dev_19.id] == Decimal("1190.00")
    assert dest[cuenta_dev_5.id] == Decimal("210.00")
