"""Alcance WI 1403 — devoluciones por tarifa solo MP/mercancía/servicio."""

import pytest

from ewoa.contabilidad.constants.devoluciones_por_tarifa_iva import (
    aplica_devoluciones_nc_por_tarifa_iva,
)
from ewoa.contabilidad.services.motor_reglas_contables import tipo_inventario_reglas_v1
from ewoa.contabilidad.tests.contabilidad_puente_helpers import (
    cuenta_detalle_contabilidad,
    parametrizar_tipo_inventario_contabilidad,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.tipo_inventario import TipoInventarioClasificacionChoices
from ewoa.inventory.tests.factories import (
    DianTarifaIvaFactory,
    TipoDeInventarioFactory,
)

FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA
FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
NC_FV = TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA


@pytest.mark.django_db
def test_alcance_wi1403_tipos_documento():
    mp = TipoDeInventarioFactory(
        descripcion="Materia prima",
        tipo_inventario=TipoInventarioClasificacionChoices.MATERIA_PRIMA,
    )
    merc = TipoDeInventarioFactory(
        descripcion="Mercancía",
        tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA,
    )
    serv = TipoDeInventarioFactory(
        descripcion="Servicio",
        tipo_inventario=TipoInventarioClasificacionChoices.SERVICIO,
    )
    honor = TipoDeInventarioFactory(
        descripcion="Honorarios",
        tipo_inventario=TipoInventarioClasificacionChoices.MERCANCIA,
    )
    honor.tipo_inventario = TipoInventarioClasificacionChoices.NO_DEFINIDO
    honor.save(update_fields=["tipo_inventario"])

    assert aplica_devoluciones_nc_por_tarifa_iva(mp, FC) is True
    assert aplica_devoluciones_nc_por_tarifa_iva(mp, FV) is False
    assert aplica_devoluciones_nc_por_tarifa_iva(merc, FV) is True
    assert aplica_devoluciones_nc_por_tarifa_iva(serv, FV) is True
    assert aplica_devoluciones_nc_por_tarifa_iva(honor, FV) is False


@pytest.mark.django_db
def test_honorarios_nc_usa_puente_no_tarifa():
    tipo_inv = TipoDeInventarioFactory(
        descripcion="Honorarios",
        tipo_inventario=TipoInventarioClasificacionChoices.NO_DEFINIDO,
    )
    tarifa = DianTarifaIvaFactory(porcentaje=19, activo=True)
    puente = cuenta_detalle_contabilidad(cuenta_contable="41750101")
    cuenta_tarifa = cuenta_detalle_contabilidad(cuenta_contable="134530")
    registro, _ = parametrizar_tipo_inventario_contabilidad(
        tipo_inventario=tipo_inv,
        clase_documento=FV,
        tarifa_iva=tarifa,
        cuenta_devoluciones_descuentos=puente,
        cuenta_devoluciones_tarifa=cuenta_tarifa,
    )
    tarifa_row = registro.tarifas_iva.get(tarifa_iva_id=tarifa.pk)
    cuenta = tipo_inventario_reglas_v1.cuenta_devoluciones_por_tarifa(
        registro,
        tarifa_row,
        clase_documento=NC_FV,
    )
    assert cuenta is not None
    assert cuenta.pk == puente.pk
