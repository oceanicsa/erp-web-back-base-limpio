# pylint: disable=redefined-outer-name
"""Tests resolución tipo_inventario por nombre (OceanicIA / MCP)."""

from types import SimpleNamespace

import pytest

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.services.tipo_inventario_ia_resolver import (
    normalizar_tipo_inventario_en_payload,
    resolver_tipo_inventario_fk,
)


@pytest.mark.django_db
def test_normalizar_tipo_inventario_por_id(monkeypatch):
    monkeypatch.setattr(
        "ewoa.ia.services.tipo_inventario_ia_resolver.TipoDeInventario.objects.filter",
        lambda **_: SimpleNamespace(exists=lambda: True),
    )
    raw = {"tipo_inventario": 5}
    normalizar_tipo_inventario_en_payload(raw)
    assert raw["tipo_inventario"] == 5


def test_normalizar_tipo_inventario_por_nombre(monkeypatch):
    tipo = SimpleNamespace(id=12, descripcion="Mercancía")

    def fake_buscar(texto):
        assert texto == "Mercancía"
        return [tipo]

    monkeypatch.setattr(
        "ewoa.ia.services.tipo_inventario_ia_resolver._buscar_por_descripcion",
        fake_buscar,
    )
    monkeypatch.setattr(
        "ewoa.ia.services.tipo_inventario_ia_resolver._buscar_por_clasificacion",
        lambda _: [],
    )
    raw = {"tipo_contabilizacion": "Mercancía"}
    normalizar_tipo_inventario_en_payload(raw)
    assert raw["tipo_inventario"] == 12


def test_resolver_tipo_ambiguo(monkeypatch):
    t1 = SimpleNamespace(id=1, descripcion="Mercancía A")
    t2 = SimpleNamespace(id=2, descripcion="Mercancía B")
    monkeypatch.setattr(
        "ewoa.ia.services.tipo_inventario_ia_resolver._buscar_por_descripcion",
        lambda _: [t1, t2],
    )
    monkeypatch.setattr(
        "ewoa.ia.services.tipo_inventario_ia_resolver._buscar_por_clasificacion",
        lambda _: [],
    )
    with pytest.raises(IaAccionNoEjecutableError):
        resolver_tipo_inventario_fk("Mercancía")
