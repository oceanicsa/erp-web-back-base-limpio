"""Migración 0107: NCP/NDP doc externo y CONK/REM observación."""

import importlib

import pytest
from django.apps import apps
from django.db import connection

_migration = importlib.import_module(
    "ewoa.inventory.migrations.0107_ncp_ndp_doc_externo_observacion_maestros"
)
alinear_maestros_simplificacion = _migration.alinear_maestros_simplificacion


class _SchemaEditorStub:
    connection = connection


@pytest.mark.django_db
def test_migracion_0107_alinea_ncp_ndp_y_conk_rem():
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

    ncp = _asegurar(
        "NCP",
        descripcion="NC prueba",
        naturaleza="S",
        clase_documento=5,
        cab_req_documento_externo=0,
    )
    ndp = _asegurar(
        "NDP",
        descripcion="ND prueba",
        naturaleza="E",
        clase_documento=6,
        cab_req_documento_externo=0,
    )
    conk = _asegurar(
        "CONK",
        descripcion="Consumo kits",
        naturaleza="S",
        clase_documento=10,
        cab_req_observacion=0,
    )
    fcp = _asegurar(
        "FCP",
        descripcion="FC prueba",
        naturaleza="E",
        clase_documento=4,
        cab_req_documento_externo=0,
    )

    alinear_maestros_simplificacion(apps, _SchemaEditorStub())

    ncp.refresh_from_db()
    ndp.refresh_from_db()
    conk.refresh_from_db()
    fcp.refresh_from_db()

    assert ncp.cab_req_documento_externo == 1
    assert ndp.cab_req_documento_externo == 1
    assert conk.cab_req_observacion == 1
    assert fcp.cab_req_documento_externo == 0
