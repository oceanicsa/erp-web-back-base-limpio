# pylint: disable=redefined-outer-name
"""Tests referencia humana para anular documento (IA/MCP)."""

from types import SimpleNamespace

import pytest

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.services.documento_ia_resolver import resolver_documento_id_anulacion


def test_resolver_requiere_datos():
    with pytest.raises(IaAccionNoEjecutableError):
        resolver_documento_id_anulacion({})


def test_resolver_por_referencia(monkeypatch):
    doc = SimpleNamespace(id=99, fecha="2026-01-01")

    class _Qs:
        def order_by(self, *_args, **_kwargs):
            return [doc]

    monkeypatch.setattr(
        "ewoa.ia.services.documento_ia_resolver.Documento.objects.filter",
        lambda **_k: _Qs(),
    )
    assert resolver_documento_id_anulacion({"referencia": "PRE-1523"}) == 99
