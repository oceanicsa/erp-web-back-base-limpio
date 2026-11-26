"""Migración 0106: solo CO recibe parámetros de simplificación."""

import importlib

import pytest
from django.apps import apps
from django.db import connection

_migration_co = importlib.import_module(
    "ewoa.inventory.migrations.0106_co_simplificacion_parametros"
)
alinear_co_simplificacion_parametros = (
    _migration_co.alinear_co_simplificacion_parametros
)
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.inventory.tests.factories import TipoDocumentoFactory


class _SchemaEditorStub:
    connection = connection


@pytest.mark.django_db
def test_migracion_0106_alinea_solo_co():
    if not TipoDocumento.objects.filter(codigo="CO").exists():
        TipoDocumentoFactory(
            codigo="CO",
            descripcion="Cotización de Venta",
            naturaleza="S",
            clase_documento=15,
        )

    fep = TipoDocumentoFactory(
        codigo="FEP",
        descripcion="Factura prueba migración",
        naturaleza="S",
        clase_documento=1,
        afecta_inventario=True,
        toma_costo_promedio=False,
        control_precio_venta=False,
        es_documento_electronico=True,
        cab_req_observacion=0,
    )

    TipoDocumento.objects.filter(codigo="CO", clase_documento=15).update(
        afecta_inventario=True,
        toma_costo_promedio=False,
        control_precio_venta=False,
        es_documento_electronico=True,
        cab_req_observacion=0,
    )

    alinear_co_simplificacion_parametros(apps, _SchemaEditorStub())

    co = TipoDocumento.objects.get(codigo="CO", clase_documento=15)
    assert co.afecta_inventario is False
    assert co.toma_costo_promedio is True
    assert co.control_precio_venta is True
    assert co.es_documento_electronico is False
    assert co.cab_req_observacion == 1

    fep.refresh_from_db()
    assert fep.afecta_inventario is True
    assert fep.toma_costo_promedio is False
    assert fep.es_documento_electronico is True
