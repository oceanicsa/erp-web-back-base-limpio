"""Errores técnicos de BD no deben mostrarse al usuario final en importaciones."""

import pytest
from django.db import IntegrityError

from ewoa.importer.validacion_importacion import (
    asegurar_mensaje_error_usuario,
    es_mensaje_tecnico_para_usuario,
    mensaje_excepcion_importacion,
    parse_fecha_importacion_excel,
)
from ewoa.inventory.services.importar_cartera_service import ImportarCarteraError

SQL_NOT_NULL = (
    'null value in column "estado_interfaz_contabilidad" of relation '
    '"inm_documento" violates not-null constraint DETAIL: Failing row contains '
    "(172, t, 2026-09-07 07:55:38.320208-05, FV-1001, Saldo Inicial, "
    "1500000.000000)."
)


def test_sql_not_null_es_mensaje_tecnico():
    assert es_mensaje_tecnico_para_usuario(SQL_NOT_NULL) is True


def test_integrity_error_sql_no_llega_al_usuario():
    exc = IntegrityError(SQL_NOT_NULL)
    msg = asegurar_mensaje_error_usuario(SQL_NOT_NULL, exc)
    assert "null value" not in msg.lower()
    assert "inm_documento" not in msg
    assert "estado_interfaz_contabilidad" not in msg
    assert "Failing row" not in msg
    assert "violates" not in msg.lower()
    assert len(msg) > 20


def test_mensaje_excepcion_importacion_oculta_sql():
    exc = IntegrityError(SQL_NOT_NULL)
    msg = mensaje_excepcion_importacion(exc)
    assert "null value" not in msg.lower()
    assert "inm_documento" not in msg


def test_mensaje_negocio_de_cartera_se_conserva():
    msg = "Ya existe cartera registrada para la factura FV-1001 del tercero 900."
    assert asegurar_mensaje_error_usuario(msg) == msg


def test_fecha_invalida_cartera_mensaje_en_espanol():
    with pytest.raises(ValueError) as raised:
        parse_fecha_importacion_excel("2025-12-32")
    msg = str(raised.value)
    assert "day is out of range" not in msg.lower()
    assert "no es válida" in msg
    assert asegurar_mensaje_error_usuario(msg, raised.value) == msg


def test_importar_cartera_error_no_se_reescribe():
    exc = ImportarCarteraError(
        code="IMPCART_006",
        message="No existe tercero con identificación 900123.",
        solution="Cree el tercero e importe de nuevo.",
        field="fila",
    )
    assert "No existe tercero" in mensaje_excepcion_importacion(exc)
    assert "No existe tercero" in asegurar_mensaje_error_usuario(str(exc), exc)
