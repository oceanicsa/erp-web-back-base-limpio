"""Helpers unitarios — herencia NC/ND en retenciones y tipo inventario."""

from __future__ import annotations

import pytest

from ewoa.contabilidad.constants.regla_documento_soporte import (
    TEXTO_REGLA_DOCUMENTO_SOPORTE,
    regla_documento_soporte,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
    CLASES_FORMA_PAGO_PARAMETRIZABLES,
    clase_documento_cuenta_forma_pago,
    naturaleza_movimiento_por_clase,
)
from ewoa.contabilidad.models.tipo_inventario_cuenta_contable import (
    CLASES_TIPO_INVENTARIO_PARAMETRIZABLES,
    TEXTO_REGLA_NOTAS_TIPO_INVENTARIO,
    clase_documento_cuenta_tipo_inventario,
    es_nota_tipo_inventario,
    es_nota_venta_tipo_inventario,
    naturaleza_costo_venta_por_clase,
    naturaleza_inventario_por_clase,
)
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    CLASES_DOCUMENTO_RETENCION_MOTOR,
    CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO,
    TEXTO_REGLA_NOTAS_RETENCION,
    clase_documento_cuenta_retencion,
    naturaleza_retencion_por_clase,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

FV = TipoDocumentoConstants.CLASE_FACTURA_VENTA
FC = TipoDocumentoConstants.CLASE_FACTURA_COMPRA
DS = TipoDocumentoConstants.CLASE_DOC_SOPORTE
NA_DS = TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE
NC_FV = TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA
ND_FV = TipoDocumentoConstants.CLASE_ND_FACTURA_VENTA
NC_FC = TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA
ND_FC = TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA
D = DebitoCreditoChoices.DEBITO
C = DebitoCreditoChoices.CREDITO


class TestHelpersRetencionNotas:
    @pytest.mark.parametrize(
        ("clase", "esperado"),
        [
            (FV, FV),
            (FC, FC),
            (DS, FC),
            (NC_FV, FV),
            (ND_FV, FV),
            (NC_FC, FC),
            (ND_FC, FC),
        ],
    )
    def test_clase_documento_cuenta_retencion(self, clase, esperado):
        assert clase_documento_cuenta_retencion(clase) == esperado

    @pytest.mark.parametrize(
        ("clase", "esperado"),
        [
            (FV, D),
            (FC, C),
            (DS, C),
            (NC_FV, C),  # invierte FV
            (ND_FV, D),  # repite FV
            (NC_FC, D),  # invierte FC
            (ND_FC, C),  # repite FC
        ],
    )
    def test_naturaleza_retencion_por_clase(self, clase, esperado):
        assert naturaleza_retencion_por_clase(clase) == esperado

    def test_motor_incluye_notas_param_no(self):
        assert NC_FV in CLASES_DOCUMENTO_RETENCION_MOTOR
        assert ND_FC in CLASES_DOCUMENTO_RETENCION_MOTOR
        assert DS in CLASES_DOCUMENTO_RETENCION_MOTOR
        assert NC_FV not in CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO
        assert DS not in CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO
        assert CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO == {FV, FC}
        assert "Nota Crédito" in TEXTO_REGLA_NOTAS_RETENCION
        assert "Nota Débito" in TEXTO_REGLA_NOTAS_RETENCION

    def test_naturaleza_clase_desconocida_lanza(self):
        with pytest.raises(ValueError):
            naturaleza_retencion_por_clase(999)


class TestHelpersTipoInventarioNotas:
    @pytest.mark.parametrize(
        ("clase", "esperado"),
        [
            (FV, FV),
            (FC, FC),
            (DS, FC),
            (NC_FV, FV),
            (ND_FV, FV),
            (NC_FC, FC),
            (ND_FC, FC),
        ],
    )
    def test_clase_documento_cuenta_tipo_inventario(self, clase, esperado):
        assert clase_documento_cuenta_tipo_inventario(clase) == esperado

    @pytest.mark.parametrize(
        ("clase", "esperado"),
        [
            (FV, C),
            (FC, D),
            (DS, D),  # mismas reglas que FC
            (NC_FV, D),
            (ND_FV, C),
            (NC_FC, C),
            (ND_FC, D),
        ],
    )
    def test_naturaleza_inventario_por_clase(self, clase, esperado):
        assert naturaleza_inventario_por_clase(clase) == esperado

    @pytest.mark.parametrize(
        ("clase", "esperado"),
        [
            (FV, D),
            (NC_FV, C),
            (ND_FV, D),
        ],
    )
    def test_naturaleza_costo_venta_familia_fv(self, clase, esperado):
        assert naturaleza_costo_venta_por_clase(clase) == esperado

    def test_naturaleza_costo_no_aplica_fc(self):
        with pytest.raises(ValueError):
            naturaleza_costo_venta_por_clase(FC)
        with pytest.raises(ValueError):
            naturaleza_costo_venta_por_clase(NC_FC)

    def test_flags_nota_venta(self):
        assert es_nota_tipo_inventario(NC_FV) is True
        assert es_nota_tipo_inventario(ND_FC) is True
        assert es_nota_tipo_inventario(FV) is False
        assert es_nota_venta_tipo_inventario(NC_FV) is True
        assert es_nota_venta_tipo_inventario(ND_FV) is True
        assert es_nota_venta_tipo_inventario(NC_FC) is False
        assert es_nota_venta_tipo_inventario(FV) is False

    def test_parametrizables_sin_notas(self):
        assert CLASES_TIPO_INVENTARIO_PARAMETRIZABLES == {FV, FC}
        assert "Devoluciones" in TEXTO_REGLA_NOTAS_TIPO_INVENTARIO
        assert "Descuentos" in TEXTO_REGLA_NOTAS_TIPO_INVENTARIO
        assert "ingreso" in TEXTO_REGLA_NOTAS_TIPO_INVENTARIO.lower()


class TestHelpersDocumentoSoporteEqFacturaCompra:
    """DS aplica exactamente las mismas reglas que FC."""

    def test_herencia_cuenta_fp_retencion_ti(self):
        assert clase_documento_cuenta_forma_pago(DS) == FC
        assert clase_documento_cuenta_retencion(DS) == FC
        assert clase_documento_cuenta_tipo_inventario(DS) == FC
        assert clase_documento_cuenta_forma_pago(NA_DS) == FC
        assert clase_documento_cuenta_retencion(NA_DS) == FC
        assert clase_documento_cuenta_tipo_inventario(NA_DS) == FC

    def test_naturaleza_igual_a_fc(self):
        assert naturaleza_movimiento_por_clase(DS) == naturaleza_movimiento_por_clase(
            FC
        )
        assert naturaleza_retencion_por_clase(DS) == naturaleza_retencion_por_clase(FC)
        assert naturaleza_inventario_por_clase(DS) == naturaleza_inventario_por_clase(
            FC
        )
        assert naturaleza_movimiento_por_clase(DS) == C
        assert naturaleza_retencion_por_clase(DS) == C
        assert naturaleza_inventario_por_clase(DS) == D

    def test_nota_ajuste_invierte_respecto_fc(self):
        assert naturaleza_movimiento_por_clase(NA_DS) == D
        assert naturaleza_retencion_por_clase(NA_DS) == D
        assert naturaleza_inventario_por_clase(NA_DS) == C

    def test_no_parametrizable(self):
        assert DS not in CLASES_FORMA_PAGO_PARAMETRIZABLES
        assert DS not in CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO
        assert DS not in CLASES_TIPO_INVENTARIO_PARAMETRIZABLES
        assert CLASES_FORMA_PAGO_PARAMETRIZABLES == {FV, FC}

    def test_texto_informativo_api(self):
        payload = regla_documento_soporte()
        assert payload["parametrizable"] is False
        assert payload["aplica_mismas_reglas_que"] == "Factura Compra"
        assert "Documento Soporte" in TEXTO_REGLA_DOCUMENTO_SOPORTE
        assert "Factura de Compra" in TEXTO_REGLA_DOCUMENTO_SOPORTE
