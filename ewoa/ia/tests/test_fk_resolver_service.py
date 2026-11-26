"""Tests resolución FK OceanicIA sin pedir IDs al usuario."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.services.fk_resolver_service import (
    es_fk_numerica,
    resolver_bodega_fk,
    resolver_producto_fk,
    resolver_tercero_fk,
)


def test_es_fk_numerica():
    assert es_fk_numerica(12)
    assert es_fk_numerica("88")
    assert not es_fk_numerica("holanena")
    assert not es_fk_numerica(None)


def test_resolver_producto_por_nombre(monkeypatch):
    producto = SimpleNamespace(id=99, codigo="HOL", descripcion="holanena")

    class FakeQS:
        def __init__(self, items):
            self._items = items

        def filter(self, **_k):
            return self

        def order_by(self, *_a):
            return self

        def first(self):
            return self._items[0] if len(self._items) == 1 else None

        def __getitem__(self, sl):
            return self._items[sl]

    def fake_filter(**kwargs):
        if kwargs.get("codigo__iexact"):
            return FakeQS([])
        if kwargs.get("descripcion__iexact"):
            return FakeQS([producto])
        return FakeQS([])

    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service.Producto.objects.filter",
        fake_filter,
    )
    assert resolver_producto_fk("holanena", idx=1) == 99


def test_resolver_producto_sin_tilde(monkeypatch):
    producto = SimpleNamespace(id=13, codigo="PAN", descripcion="Panela Supía")

    class FakeQS:
        def __init__(self, items=None):
            self._items = items or []

        def filter(self, **_k):
            return self

        def order_by(self, *_a):
            return self

        def first(self):
            return None

        def __getitem__(self, sl):
            return self._items[sl]

    def fake_filter(**kwargs):
        if kwargs.get("activo") is True and len(kwargs) == 1:
            return FakeQS([producto])
        if kwargs.get("codigo__iexact"):
            return FakeQS([])
        if kwargs.get("descripcion__iexact"):
            return FakeQS([])
        if kwargs.get("descripcion__icontains"):
            key = next(v for k, v in kwargs.items() if k == "descripcion__icontains")
            if key in ("panela", "panela supia", "Panela Supia"):
                return FakeQS([producto])
            return FakeQS([])
        return FakeQS([])

    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service.Producto.objects.filter",
        fake_filter,
    )
    assert resolver_producto_fk("panela supia", idx=1) == 13
    assert resolver_producto_fk("Panela Supia", idx=1) == 13


def test_resolver_producto_ambiguo(monkeypatch):
    p1 = SimpleNamespace(id=1, codigo="A", descripcion="holanena 1")
    p2 = SimpleNamespace(id=2, codigo="B", descripcion="holanena 2")

    class FakeQS:
        def __init__(self, items):
            self._items = items

        def filter(self, **_k):
            return self

        def order_by(self, *_a):
            return self

        def first(self):
            return None

        def __getitem__(self, sl):
            return self._items[sl]

    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service.Producto.objects.filter",
        lambda **_k: FakeQS([p1, p2]),
    )
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        resolver_producto_fk("holanena", idx=1)
    msg = str(exc.value.detail).lower()
    assert "producto_id" not in msg
    assert "«a»" in msg or "holanena" in msg


def test_resolver_tercero_por_nit(monkeypatch):
    tercero = SimpleNamespace(
        id=7,
        identificacion="900123456",
        nombre_completo="Acme SAS",
    )
    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service._buscar_terceros_por_texto",
        lambda texto: [tercero] if texto == "900123456" else [],
    )
    assert resolver_tercero_fk("900123456") == 7


def test_resolver_tercero_por_nombre_parcial(monkeypatch):
    tercero = SimpleNamespace(
        id=8,
        identificacion="123",
        nombre_completo="Juan Pérez",
    )
    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service._buscar_terceros_por_texto",
        lambda texto: [tercero] if texto == "Juan" else [],
    )
    assert resolver_tercero_fk("Juan") == 8


def test_resolver_bodega_por_descripcion(monkeypatch):
    bodega = SimpleNamespace(id=3, prefijo="PRN", descripcion="Principal")

    class FakeQS:
        def __init__(self, items):
            self._items = items

        def filter(self, **_k):
            return self

        def order_by(self, *_a):
            return self

        def first(self):
            return None

        def __getitem__(self, sl):
            return self._items[sl]

    def fake_filter(**kwargs):
        if kwargs.get("prefijo__iexact"):
            return FakeQS([])
        if kwargs.get("descripcion__iexact"):
            return FakeQS([bodega])
        return FakeQS([])

    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service.Bodega.objects.filter",
        fake_filter,
    )
    assert resolver_bodega_fk("Principal") == 3


def test_resolver_tercero_nombre_compuesto(monkeypatch):
    tercero = SimpleNamespace(
        id=42,
        identificacion="123456",
        nombre_completo="Samuel Largo Martinez",
    )
    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service._buscar_terceros_por_texto",
        lambda texto: [tercero] if texto == "Samuel Largo Martinez" else [],
    )
    assert resolver_tercero_fk("Samuel Largo Martinez") == 42
