"""Migración 0118: FCP documento externo requerido."""

import importlib

import pytest
from django.apps import apps
from django.db import connection

_migration = importlib.import_module(
    "ewoa.inventory.migrations.0118_fcp_cab_req_documento_externo_maestros"
)
alinear_fcp_documento_externo = _migration.alinear_fcp_documento_externo


class _SchemaEditorStub:
    connection = connection


@pytest.mark.django_db
def test_migracion_0118_alinea_fcp_y_ncp_electronico():
    from ewoa.inventory.models.tipo_documento import TipoDocumento
    from ewoa.inventory.tests.factories import TipoDocumentoFactory

    def _asegurar(codigo: str, **overrides):
        obj = TipoDocumento.objects.filter(codigo=codigo).first()
        if obj is None:
            obj = TipoDocumentoFactory(codigo=codigo, **overrides)
        else:
            for key, value in overrides.items():
                setattr(obj, key, value)
            obj.save()
        return obj

    fcp = _asegurar(
        "FCP",
        descripcion="FC prueba",
        naturaleza="E",
        clase_documento=4,
        cab_req_documento_externo=0,
    )
    ncp = _asegurar(
        "NCP",
        descripcion="NC prueba",
        naturaleza="S",
        clase_documento=5,
        es_documento_electronico=True,
    )

    alinear_fcp_documento_externo(apps, _SchemaEditorStub())

    fcp.refresh_from_db()
    ncp.refresh_from_db()

    assert fcp.cab_req_documento_externo == 1
    assert ncp.es_documento_electronico is False
