"""Tests presentación legible de bitácora."""

import json

import pytest

from ewoa.audit.log_entry_presentacion import (
    build_cambios_detallados,
    build_resumen_usuario,
    es_origen_pos,
)
from ewoa.audit.models import LogEntry


@pytest.mark.django_db
def test_build_resumen_actualizar_producto():
    entry = LogEntry(
        action=LogEntry.ACTIONS.update,
        tabla="Producto",
        object_repr="Cafe americano",
        human_identification="CAF-01",
        changes=json.dumps({"precio": [1000, 1200]}),
    )
    texto = build_resumen_usuario(entry)
    assert "Actualizó" in texto
    assert "CAF-01" in texto
    assert "inventory." not in texto


@pytest.mark.django_db
def test_cambios_detallados_omite_id_y_relaciones():
    entry = LogEntry(
        action=LogEntry.ACTIONS.create,
        tabla="Documento",
        changes=json.dumps(
            {
                "id": [None, 37],
                "documentos_items_historial": [
                    None,
                    "inventory.DocumentoItemHistorial.None",
                ],
                "prefijo": [None, "FEP"],
                "numero": [None, 24],
            }
        ),
    )
    filas = build_cambios_detallados(entry)
    campos = {f["campo"] for f in filas}
    assert "prefijo" in str(campos).lower() or any(
        "prefijo" in f["campo"] for f in filas
    )
    assert not any("DocumentoItemHistorial" in str(f) for f in filas)


@pytest.mark.django_db
def test_es_origen_pos_additional_data():
    entry = LogEntry(
        action=LogEntry.ACTIONS.custom,
        additional_data={"origen": "pos"},
    )
    assert es_origen_pos(entry) is True


@pytest.mark.django_db
def test_precuenta_generada_en_cambios_no_es_pos():
    entry = LogEntry(
        action=LogEntry.ACTIONS.create,
        tabla="Documento",
        human_identification="FEP-01-24",
        changes=json.dumps({"precuenta_generada": [None, False]}),
    )
    assert es_origen_pos(entry) is False
    assert "(desde mesa POS)" not in build_resumen_usuario(entry)
