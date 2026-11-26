"""Gate misma ciudad — código DANE vs id numérico cross-DB."""

from datetime import date

import pytest

from ewoa.inventory.services.retenciones.contratos import (
    CalidadTercero,
    CalidadTerceroDetalle,
    ClaseOperacion,
    ContextoRetencion,
    EmpresaConfigRetencion,
)
from ewoa.inventory.services.retenciones.gates import misma_ciudad_empresa_tercero


def _ctx(emp_id, ter_id, emp_dane=None, ter_dane=None):
    return ContextoRetencion(
        documento_id=1,
        fecha_documento=date(2026, 11, 3),
        anio_documento=2026,
        clase_documento=4,
        clase_operacion=ClaseOperacion.FACTURA_COMPRA,
        tercero_id=1,
        calidad_tercero=CalidadTerceroDetalle(
            es_declarante=False,
            naturaleza_juridica="N",
            autorretenedor_en_compra=False,
            agente_retenedor_en_venta=False,
            regimen_simple_o47=False,
            calidad=CalidadTercero.NO_DECLARANTE,
            ciudad_id=ter_id,
            ciudad_codigo_dane=ter_dane,
        ),
        tipo_operacion=0,
        items=(),
        empresa_config=EmpresaConfigRetencion(
            ciudad_id=emp_id,
            ciudad_codigo_dane=emp_dane,
        ),
        tot_gran_total=0,
        tot_valor_iva=0,
        base_documento_sin_iva=0,
        meta={},
    )


@pytest.mark.unit
class TestMismaCiudadRetenciones:
    def test_ids_distintos_mismo_dane_pereira(self):
        assert misma_ciudad_empresa_tercero(_ctx(3077, 832, "66001", "66001"))

    def test_ids_iguales_sin_dane(self):
        assert misma_ciudad_empresa_tercero(_ctx(832, 832))

    def test_dane_distinto_falla(self):
        assert not misma_ciudad_empresa_tercero(_ctx(3077, 832, "66001", "05001"))
