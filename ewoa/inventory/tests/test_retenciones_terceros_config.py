"""
Configuración General / Terceros — retenciones FV y FC.
"""

from decimal import Decimal

import pytest

from ewoa.core.services.retenciones_terceros_config import (
    CONFIG_FC_NO_CALCULAR_RETENCIONES,
    CONFIG_FV_NO_CALCULAR_RETENCIONES,
    CONFIG_FV_NO_MOSTRAR_RETENCIONES,
    debe_omitir_calculo_retenciones_automaticas,
    fv_no_mostrar_retenciones_config,
    fv_ocultar_retenciones_en_impresion,
)
from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.services.documento_impresion_service import (
    DocumentoImpresionService,
)
from ewoa.inventory.services.retenciones.orquestador import (
    RetencionesAutomaticasService,
)
from ewoa.inventory.tests.factories import DocumentoFactory, TipoDocumentoFactory


@pytest.mark.django_db
@pytest.mark.unit
def test_fv_no_mostrar_default_sin_fila():
    assert fv_no_mostrar_retenciones_config() is False


@pytest.mark.django_db
@pytest.mark.unit
def test_orquestador_omite_fc_si_config_no_calcular(monkeypatch):
    monkeypatch.setattr(
        "ewoa.inventory.services.retenciones.orquestador.asegurar_registro_default",
        lambda: None,
    )
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    )
    doc = DocumentoFactory(tipo_de_documento=tipo, tot_gran_total=Decimal("1000"))
    ConfiguracionGeneralFactory(
        configuracion=CONFIG_FC_NO_CALCULAR_RETENCIONES,
        valor_booleano=True,
    )
    assert debe_omitir_calculo_retenciones_automaticas(doc) is True
    assert RetencionesAutomaticasService.ejecutar_si_aplica(doc) is None


@pytest.mark.django_db
@pytest.mark.unit
def test_fv_ocultar_retenciones_en_impresion_si_config():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    doc = DocumentoFactory(tipo_de_documento=tipo, tot_gran_total=Decimal("1000"))
    assert fv_ocultar_retenciones_en_impresion(doc) is False
    ConfiguracionGeneralFactory(
        configuracion=CONFIG_FV_NO_MOSTRAR_RETENCIONES,
        valor_booleano=True,
    )
    assert fv_ocultar_retenciones_en_impresion(doc) is True


@pytest.mark.django_db
@pytest.mark.unit
def test_bloque_financiero_impresion_vacia_retenciones_fv():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    doc = DocumentoFactory(tipo_de_documento=tipo, tot_gran_total=Decimal("1000"))
    ConfiguracionGeneralFactory(
        configuracion=CONFIG_FV_NO_MOSTRAR_RETENCIONES,
        valor_booleano=True,
    )
    bloque = DocumentoImpresionService._bloque_financiero_impresion_contexto(
        doc,
        request=None,
        empresa_datos={"nit": "900"},
        impuestos_formateados=[],
        total_impuestos=0,
        retenciones_formateadas=[{"nombre": "RF", "total_fmt": "1.000"}],
    )
    assert bloque["retenciones"] == []


@pytest.mark.django_db
@pytest.mark.unit
def test_orquestador_fv_respeta_no_calcular():
    tipo = TipoDocumentoFactory(
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    doc = DocumentoFactory(tipo_de_documento=tipo, tot_gran_total=Decimal("1000"))
    ConfiguracionGeneralFactory(
        configuracion=CONFIG_FV_NO_CALCULAR_RETENCIONES,
        valor_booleano=True,
    )
    assert RetencionesAutomaticasService.ejecutar_si_aplica(doc) is None
