"""
Tests mapeo códigos IPC restantes → payload FacLatam.
"""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from ewoa.nomina.services.faclatam.concepto_mapper import acumular_conceptos


def _linea(codigo, valor, cantidad=None, *, tipo="devengo", nombre=""):
    return SimpleNamespace(
        codigo=codigo,
        valor=valor,
        cantidad=cantidad,
        clase="empleado",
        tipo=tipo,
        salarial=tipo == "devengo",
        nombre=nombre or codigo,
    )


@pytest.mark.parametrize(
    "codigo,valor,clave",
    [
        ("AUXILIO_SALARIAL", "1000", "auxilio_salarial"),
        ("TELETRABAJO", "2000", "telecommuting"),
        ("PENSION_VOLUNTARIA", "3000", "voluntary_pension"),
        ("AFC", "4000", "afc"),
    ],
)
def test_acumula_ipc_restante(codigo, valor, clave):
    acc = acumular_conceptos([_linea(codigo, valor)])
    assert getattr(acc, clave) == Decimal(valor)


def test_acumula_huelga_legal_dias():
    acc = acumular_conceptos([_linea("HUELGA_LEGAL", "0", cantidad=3)])
    assert acc.legal_strike_days == 3
