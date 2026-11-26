"""Tests unitarios: resolvers y helpers de IaFacturaCreacionService."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.services.factura_creacion_service import IaFacturaCreacionService
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants


def test_accion_factura_no_soportada():
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_factura_xyz",
            params={"items": []},
        )


def test_parse_cantidad_invalida():
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._parse_cantidad("abc", idx=1)


def test_parse_cantidad_cero():
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._parse_cantidad(0, idx=2)


def test_parse_cantidad_ok():
    assert IaFacturaCreacionService._parse_cantidad("3.5", idx=1) == Decimal("3.5")


def test_resolver_fecha_default_hoy():
    assert IaFacturaCreacionService._resolver_fecha(None) == date.today()


def test_resolver_fecha_iso():
    assert IaFacturaCreacionService._resolver_fecha("2026-08-21") == date(2026, 8, 21)


def test_resolver_fecha_invalida():
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._resolver_fecha("21/08/2026")


def test_resolver_tercero_sin_datos():
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._resolver_tercero({})


def test_resolver_tercero_por_id(monkeypatch):
    tercero = SimpleNamespace(id=7, activo=True)

    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service.resolver_tercero_fk",
        lambda valor: 7,
    )
    monkeypatch.setattr(
        "ewoa.ia.services.factura_creacion_service.Tercero.objects.get",
        lambda pk: tercero,
    )
    assert IaFacturaCreacionService._resolver_tercero({"tercero_id": 7}) is tercero


def test_resolver_tercero_inactivo(monkeypatch):
    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service.Tercero.objects.filter",
        lambda **kwargs: SimpleNamespace(exists=lambda: False),
    )
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._resolver_tercero({"tercero_id": 1})


def test_resolver_tercero_nombre_ambiguo(monkeypatch):
    def _ambiguo(_valor):
        raise IaAccionNoEjecutableError(motivo="hay varios terceros parecidos a «Acme»")

    monkeypatch.setattr(
        "ewoa.ia.services.fk_resolver_service.resolver_tercero_fk",
        _ambiguo,
    )
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaFacturaCreacionService._resolver_tercero({"tercero_nombre": "Acme"})
    assert "varios" in str(exc.value.detail).lower()


def test_resolver_vendedor_requerido_sin_dato():
    tipo = SimpleNamespace(cab_req_vendedor=1)
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._resolver_vendedor({}, tipo_documento=tipo)


def test_resolver_vendedor_opcional_none():
    tipo = SimpleNamespace(cab_req_vendedor=0)
    assert IaFacturaCreacionService._resolver_vendedor({}, tipo_documento=tipo) is None


def test_resolver_precio_desde_payload():
    producto = SimpleNamespace(codigo="P1", costo_ultimo=None)
    precio = IaFacturaCreacionService._resolver_precio(
        raw={"precio_unitario": "1500"},
        producto=producto,
        es_compra=False,
        idx=1,
    )
    assert precio == Decimal("1500")


def test_resolver_precio_compra_usa_costo_ultimo():
    producto = SimpleNamespace(codigo="P1", costo_ultimo=Decimal("99.5"))
    precio = IaFacturaCreacionService._resolver_precio(
        raw={},
        producto=producto,
        es_compra=True,
        idx=1,
    )
    assert precio == Decimal("99.5")


def test_resolver_precio_sin_lista_falla(monkeypatch):
    producto = SimpleNamespace(codigo="P1", costo_ultimo=None, id=1)

    class FakePrecioQS:
        def filter(self, **kwargs):
            return self

        def order_by(self, *a):
            return self

        def first(self):
            return None

    monkeypatch.setattr(
        "ewoa.ia.services.factura_creacion_service.ProductoPrecio.objects",
        FakePrecioQS(),
    )
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._resolver_precio(
            raw={},
            producto=producto,
            es_compra=False,
            idx=1,
        )


def test_resolver_producto_sin_identificador():
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._resolver_producto({"cantidad": 1}, idx=1)


def test_resolver_producto_por_codigo(monkeypatch):
    producto = SimpleNamespace(id=3, codigo="ABC", activo=True)

    class FakeQS:
        def filter(self, **kwargs):
            return self

        def first(self):
            return producto

    monkeypatch.setattr(
        "ewoa.ia.services.factura_creacion_service.Producto.objects",
        FakeQS(),
    )
    assert (
        IaFacturaCreacionService._resolver_producto({"producto_codigo": "ABC"}, idx=1)
        is producto
    )


def test_resolver_tipo_documento_clase_incorrecta(monkeypatch):
    tipo = SimpleNamespace(
        id=1,
        codigo="FC",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        activo=True,
    )

    class FakeQS:
        @staticmethod
        def get(**kwargs):
            return tipo

    monkeypatch.setattr(
        "ewoa.ia.services.factura_creacion_service.TipoDocumento.objects",
        FakeQS(),
    )
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._resolver_tipo_documento(
            clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
            tipo_documento_id=1,
        )


def test_resolver_bodega_sin_id_falla():
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaFacturaCreacionService._resolver_bodega(None)
    assert "bodega_id" in str(exc.value.detail).lower()


def test_mensaje_resumen_incluye_total():
    resumen = {
        "tipo_operacion": "venta",
        "tercero": {"nombre": "Cliente"},
        "total_estimado": "5000.00",
        "items": [
            {
                "cantidad": "2",
                "descripcion": "Prod",
                "precio_unitario": "2500",
            }
        ],
    }
    msg = IaFacturaCreacionService._mensaje_resumen(resumen)
    assert "venta" in msg
    assert "Cliente" in msg
    assert "5000.00" in msg
    assert "Confirmas" in msg


def test_crear_documento_confirmado(monkeypatch):
    tipo = SimpleNamespace(id=10, codigo="FV", descripcion="FV")
    tercero = SimpleNamespace(
        id=5, identificacion="1", nombre_completo="T", activo=True
    )
    bodega = SimpleNamespace(id=3, descripcion="B", prefijo="PRE", activo=True)
    producto = SimpleNamespace(id=8, codigo="P", descripcion="Prod", activo=True)
    item = SimpleNamespace(
        producto=producto,
        cantidad=Decimal("1"),
        precio_unitario=Decimal("100"),
        bodega=bodega,
    )
    contexto = {
        "clase_documento": TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        "tipo_documento": tipo,
        "tercero": tercero,
        "vendedor": None,
        "bodega": bodega,
        "prefijo": "PRE",
        "fecha": date(2026, 8, 21),
        "items": [item],
        "observaciones": "IA",
        "documento_externo": "",
        "forma_de_pago_id": None,
    }
    monkeypatch.setattr(
        IaFacturaCreacionService,
        "_resolver_contexto",
        classmethod(lambda cls, **k: contexto),
    )

    def fake_crear(cls, *, user, contexto, resumen):
        assert contexto["tercero"].id == 5
        assert user.id == 1
        return {
            "status": "created",
            "message": "Factura PRE-9 creada",
            "documento_id": 44,
            "numero_documento": "PRE-9",
            "total": "100",
            "estado_pago": "Sin pagar",
            "resumen": resumen,
        }

    monkeypatch.setattr(
        IaFacturaCreacionService,
        "_crear_documento",
        classmethod(fake_crear),
    )

    result = IaFacturaCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_venta",
        params={"confirmado": True, "items": [{"producto_id": 8, "cantidad": 1}]},
    )
    assert result["status"] == "created"
    assert result["numero_documento"] == "PRE-9"
    assert result["estado_pago"] == "Sin pagar"
