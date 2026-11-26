"""Migración de clientes actuales a proceso diario (§10)."""

from datetime import date
from decimal import Decimal

import pytest
from django.utils import timezone

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.tests.factories import ConfiguracionGeneralFactory
from ewoa.inventory.tests.factories import BodegaFactory, DocumentoFactory
from ewoa.pos.constants import (
    CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
    CONFIG_UNIFICACION_POS_FACTURACION_UI,
    CONFIG_USA_PROCESO_DIARIO,
    TIPO_OPERACION_RESTAURANTE,
    TIPO_OPERACION_RETAIL,
)
from ewoa.pos.models.control_diario import PosControlDiario
from ewoa.pos.services.migracion_proceso_diario_service import (
    MigracionProcesoDiarioService,
)
from ewoa.pos.tests.test_control_diario_service import _mesa_para_bodega


def _valor(clave):
    return ConfiguracionGeneral.objects.filter(configuracion=clave).first()


def _dia_abierto_antiguo(bodega):
    return PosControlDiario.objects.create(
        fecha=date(2024, 1, 5),
        bodega=bodega,
        esta_aperturado=True,
        base_inicial=Decimal("0"),
    )


@pytest.mark.django_db
@pytest.mark.unit
class TestMigracionProcesoDiario:
    def test_solo_facturacion_no_cambia(self):
        resultado = MigracionProcesoDiarioService().ejecutar()
        assert resultado.aplicado is False
        assert _valor(CONFIG_USA_PROCESO_DIARIO) is None

    def test_dia_abierto_fuera_de_ventana_activa_retail(self):
        _dia_abierto_antiguo(BodegaFactory())
        resultado = MigracionProcesoDiarioService().ejecutar()
        assert resultado.aplicado is True
        assert _valor(CONFIG_USA_PROCESO_DIARIO).valor_booleano is True
        tipo = _valor(CONFIG_PROCESO_DIARIO_TIPO_OPERACION).valor_texto
        assert tipo == TIPO_OPERACION_RETAIL

    def test_mesas_registradas_activa_restaurante(self):
        bodega = BodegaFactory()
        mesa = _mesa_para_bodega(bodega)
        _dia_abierto_antiguo(bodega)
        DocumentoFactory(mesa=mesa, fecha=timezone.localdate())
        MigracionProcesoDiarioService().ejecutar()
        tipo = _valor(CONFIG_PROCESO_DIARIO_TIPO_OPERACION).valor_texto
        assert tipo == TIPO_OPERACION_RESTAURANTE

    def test_mesas_sin_uso_reciente_activa_retail(self):
        bodega = BodegaFactory()
        _mesa_para_bodega(bodega)
        _dia_abierto_antiguo(bodega)
        resultado = MigracionProcesoDiarioService().ejecutar()
        assert resultado.tipo_operacion == TIPO_OPERACION_RETAIL

    def test_no_migra_si_unificacion_apagada(self):
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_UNIFICACION_POS_FACTURACION_UI,
            valor_booleano=False,
        )
        _dia_abierto_antiguo(BodegaFactory())
        resultado = MigracionProcesoDiarioService().ejecutar()
        assert resultado.aplicado is False
        assert "legacy" in resultado.motivo.lower()
        assert _valor(CONFIG_USA_PROCESO_DIARIO) is None

    def test_dry_run_no_guarda(self):
        _dia_abierto_antiguo(BodegaFactory())
        resultado = MigracionProcesoDiarioService().ejecutar(dry_run=True)
        assert resultado.usa_proceso_diario is True
        assert resultado.aplicado is False
        assert _valor(CONFIG_USA_PROCESO_DIARIO) is None

    def test_completa_tipo_si_falta(self):
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        resultado = MigracionProcesoDiarioService().ejecutar()
        assert resultado.aplicado is True
        tipo = _valor(CONFIG_PROCESO_DIARIO_TIPO_OPERACION).valor_texto
        assert tipo == TIPO_OPERACION_RETAIL

    def test_ya_configurado_no_cambia(self):
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_USA_PROCESO_DIARIO,
            valor_booleano=True,
        )
        ConfiguracionGeneralFactory(
            configuracion=CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            valor_texto=TIPO_OPERACION_RESTAURANTE,
        )
        resultado = MigracionProcesoDiarioService().ejecutar()
        assert resultado.aplicado is False
