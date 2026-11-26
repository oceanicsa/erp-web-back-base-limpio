"""Tests unitarios: IaEntidadCreacionService (tercero / producto / factura HTTP)."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from rest_framework.exceptions import APIException, ValidationError

from ewoa.common.models.tercero import Tercero
from ewoa.ia.errors import IaAccionNoEjecutableError
from ewoa.ia.errors.mensajes import mensaje_desde_exc as _mensaje_desde_exc
from ewoa.ia.services.entidad_creacion_service import IaEntidadCreacionService
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _tipos_identificacion_ia(monkeypatch):
    by_code = {
        "13": SimpleNamespace(id=7, codigo_dian="13", activo=True),
        "31": SimpleNamespace(id=6, codigo_dian="31", activo=True),
    }
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.obtener_tipo_identificacion_por_codigo",
        lambda codigo: by_code.get(str(codigo)),
    )


@pytest.fixture(autouse=True)
def _sin_duplicado_tercero_en_unit(monkeypatch):
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_tercero_activo_por_identificacion",
        staticmethod(lambda identificacion: None),
    )


# ---------------------------------------------------------------------------
# _mensaje_desde_exc
# ---------------------------------------------------------------------------


def test_mensaje_desde_exc_ia_accion():
    exc = IaAccionNoEjecutableError(motivo="campo nit inválido")
    assert _mensaje_desde_exc(exc) == "campo nit inválido"


def test_mensaje_desde_exc_validation_error_campo_unico_sin_encabezado():
    exc = ValidationError({"tarifa_iva": ["Este campo es obligatorio."]})
    texto = _mensaje_desde_exc(exc)
    assert "Para completar la solicitud" not in texto
    assert "iva" in texto.lower()


def test_mensaje_desde_exc_api_con_errors():
    exc = APIException(
        detail={
            "message": "No se pudo crear",
            "errors": [
                {
                    "code": "TER_001",
                    "message": "Identificación duplicada",
                    "field": "nit",
                }
            ],
        }
    )
    texto = _mensaje_desde_exc(exc)
    assert "No se pudo crear" in texto
    assert "nit" in texto
    assert "duplicada" in texto.lower()


def test_mensaje_desde_exc_validation_error_dict():
    exc = ValidationError({"descripcion": ["Este campo es obligatorio."]})
    texto = _mensaje_desde_exc(exc)
    assert "obligatorio" in texto.lower()


def test_mensaje_desde_exc_item_numero_duplicado():
    exc = ValidationError(
        {
            "item_1": {
                "non_field_errors": [
                    "Los campos documento, numero_item deben formar un conjunto único."
                ]
            }
        }
    )
    texto = _mensaje_desde_exc(exc)
    assert "numero_item" in texto.lower() or "numeración" in texto.lower()
    assert "ErrorDetail" not in texto


def test_mensaje_desde_exc_api_list():
    exc = APIException(detail=["error A", "error B"])
    texto = _mensaje_desde_exc(exc)
    assert "error A" in texto


def test_mensaje_desde_exc_generico():
    assert _mensaje_desde_exc(RuntimeError("boom")) == "boom"


# ---------------------------------------------------------------------------
# Acciones / routing
# ---------------------------------------------------------------------------


def test_ejecutar_accion_desconocida():
    with pytest.raises(IaAccionNoEjecutableError):
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_algo_raro",
            params={},
        )


# ---------------------------------------------------------------------------
# Tercero
# ---------------------------------------------------------------------------


def test_tercero_sin_doc_type_infiere_cedula(monkeypatch):
    tipo_cedula = SimpleNamespace(id=7, codigo_dian="13", activo=True)
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.obtener_tipo_identificacion_por_codigo",
        lambda codigo: tipo_cedula if codigo == "13" else None,
    )
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_validar_tercero",
        classmethod(lambda cls, payload: SimpleNamespace(validated_data=payload)),
    )
    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_tercero",
        params={
            "payload": {
                "nit": "1088247458",
                "descripcion": "xiomara rendon cano",
            }
        },
    )
    payload = result["accion_propuesta"]["params"]["payload"]
    assert payload["docType"] == 7
    assert payload["naturalezaJuridica"] == "N"
    assert payload["esCliente"] is True
    assert payload["esProveedor"] is True


def test_tercero_sin_tipo_activo_mensaje_propositivo(monkeypatch):
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.obtener_tipo_identificacion_por_codigo",
        lambda _codigo: None,
    )
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_tercero",
            params={
                "payload": {
                    "nit": "1088247458",
                    "descripcion": "xiomara rendon cano",
                }
            },
        )
    texto = _mensaje_desde_exc(exc.value).lower()
    assert "tipo de identificación" in texto
    assert "¿deseas" in texto or "ayude" in texto


def test_tercero_reinfiere_doc_type_desde_nit(monkeypatch):
    tipo_cedula = SimpleNamespace(id=7, codigo_dian="13", activo=True)
    tipo_extranjeria = SimpleNamespace(id=9, codigo_dian="22", activo=True)
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.obtener_tipo_identificacion_por_codigo",
        lambda codigo: tipo_cedula if codigo == "13" else tipo_extranjeria,
    )
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_validar_tercero",
        classmethod(lambda cls, payload: SimpleNamespace(validated_data=payload)),
    )
    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_tercero",
        params={
            "payload": {
                "nit": "12345123",
                "docType": 9,
                "descripcion": "José Uhia",
            }
        },
    )
    payload = result["accion_propuesta"]["params"]["payload"]
    assert payload["docType"] == 7
    assert payload["naturalezaJuridica"] == "N"


def test_tercero_enriquece_nombre_sin_inferir_doc_type(monkeypatch):
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_validar_tercero",
        classmethod(lambda cls, payload: SimpleNamespace(validated_data=payload)),
    )
    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_tercero",
        params={
            "payload": {
                "nit": "1088247458",
                "docType": 7,
                "descripcion": "xiomara rendon cano",
            }
        },
    )
    payload = result["accion_propuesta"]["params"]["payload"]
    assert payload["docType"] == 7
    assert payload["primerNombre"] == "xiomara"
    assert payload["apellido"] == "rendon"
    assert payload["segundoApellido"] == "cano"
    assert "descripcion" not in payload


def test_tercero_payload_desde_params_planos(monkeypatch):
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_validar_tercero",
        classmethod(lambda cls, payload: SimpleNamespace(validated_data=payload)),
    )
    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_tercero",
        params={
            "nit": "900111",
            "docType": 6,
            "descripcion": "Demo SAS",
            "esCliente": True,
            "confirmado": False,
        },
    )
    assert result["status"] == "pending_confirmation"
    assert result["resumen"]["identificacion"] == "900111"
    assert result["resumen"]["nombre"] == "Demo SAS"
    assert result["accion_propuesta"]["params"]["payload"]["nit"] == "900111"


def test_tercero_preview_usa_nombre_persona(monkeypatch):
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_validar_tercero",
        classmethod(lambda cls, payload: SimpleNamespace()),
    )
    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_tercero",
        params={
            "payload": {
                "nit": "123",
                "docType": 1,
                "primerNombre": "Ana",
                "apellido": "López",
                "esCliente": True,
            }
        },
    )
    assert "Ana López" in result["message"]
    assert result["resumen"]["nombre"] == "Ana López"


def test_tercero_confirmado_llama_service(monkeypatch):
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_validar_tercero",
        classmethod(lambda cls, payload: SimpleNamespace()),
    )
    captured = {}

    def fake_create(user, serializer):
        captured["user"] = user
        captured["data"] = serializer.initial_data
        return {"message": "Tercero creado", "data": {"id": 77, "nit": "900"}}

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.TerceroService.create_tercero",
        staticmethod(fake_create),
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.TerceroCreateSerializer",
        lambda data: SimpleNamespace(initial_data=data, is_valid=lambda: True),
    )

    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=9),
        action_name="crear_tercero",
        params={
            "payload": {"nit": "900", "docType": 6, "descripcion": "X"},
            "confirmado": True,
        },
    )
    assert result["status"] == "created"
    assert result["entidad_id"] == 77
    assert captured["user"].id == 9
    assert captured["data"]["nit"] == "900"


def test_tercero_validacion_fallida_se_propaga(monkeypatch):
    def fake_validar(cls, payload):
        raise ValidationError({"nit": ["Ya existe"]})

    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_validar_tercero",
        classmethod(fake_validar),
    )
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_tercero",
            params={"payload": {"nit": "1", "docType": 1}},
        )
    assert "ya existe" in _mensaje_desde_exc(exc.value).lower()


# ---------------------------------------------------------------------------
# Producto
# ---------------------------------------------------------------------------


def test_producto_requiere_tarifa_iva():
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_producto",
            params={"payload": {"descripcion": "Arroz", "activo": True}},
        )
    assert "iva" in _mensaje_desde_exc(exc.value).lower()


def test_producto_requiere_payload():
    with pytest.raises(IaAccionNoEjecutableError):
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_producto",
            params={},
        )


def test_producto_confirmado_llama_create(monkeypatch):
    from ewoa.inventory.tests.factories import DianTarifaIvaFactory

    tarifa_iva = DianTarifaIvaFactory(porcentaje=Decimal("19"), activo=True)

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.ProductoService.extract_request_data",
        staticmethod(
            lambda raw: (dict(raw), [{"numero_precio": 1, "precio": "10"}], None, None)
        ),
    )
    for name in (
        "_normalizar_fks_vacias",
        "_asignar_unidad_medida_por_defecto_si_vacia",
        "_asignar_tarifa_iva_por_defecto_si_vacia",
        "_asignar_tarifa_inc_por_defecto_si_vacia",
        "_asignar_maneja_existencias_por_defecto_si_vacia",
    ):
        monkeypatch.setattr(
            f"ewoa.ia.services.entidad_creacion_service.ProductoService.{name}",
            staticmethod(lambda data: None),
        )

    class FakeSer:
        def __init__(self, *a, **k):
            self.initial_data = k.get("data") or (a[0] if a else {})

        def is_valid(self):
            return True

        @property
        def errors(self):
            return {}

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.ProductoSerializer",
        FakeSer,
    )

    captured = {}

    def fake_create(user, serializer, precios, etiquetas, codigos):
        captured["precios"] = precios
        return {"message": "Producto creado", "data": {"id": 55, "codigo": "P1"}}

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.ProductoService.create_producto",
        staticmethod(fake_create),
    )
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_etiqueta_tarifa_iva",
        staticmethod(lambda _id: "19 %"),
    )

    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_producto",
        params={
            "payload": {
                "descripcion": "Arroz",
                "tarifa_iva": tarifa_iva.id,
                "activo": True,
            },
            "confirmado": True,
        },
    )
    assert result["status"] == "created"
    assert result["entidad_id"] == 55
    assert captured["precios"][0]["precio"] == "10"


def test_producto_preview_serializer_invalido(monkeypatch):
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.ProductoService.extract_request_data",
        staticmethod(lambda raw: (dict(raw), None, None, None)),
    )
    for name in (
        "_normalizar_fks_vacias",
        "_asignar_unidad_medida_por_defecto_si_vacia",
        "_asignar_tarifa_iva_por_defecto_si_vacia",
        "_asignar_tarifa_inc_por_defecto_si_vacia",
        "_asignar_maneja_existencias_por_defecto_si_vacia",
    ):
        monkeypatch.setattr(
            f"ewoa.ia.services.entidad_creacion_service.ProductoService.{name}",
            staticmethod(lambda data: None),
        )

    class FakeSer:
        def __init__(self, *a, **k):
            pass

        def is_valid(self):
            return False

        @property
        def errors(self):
            return {"descripcion": ["Requerido"]}

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.ProductoSerializer",
        FakeSer,
    )

    with pytest.raises(IaAccionNoEjecutableError):
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_producto",
            params={"payload": {"tarifa_iva": 1, "activo": True}},
        )


# ---------------------------------------------------------------------------
# Factura HTTP
# ---------------------------------------------------------------------------


def _mock_fk_resolvers_passthrough(monkeypatch):
    """Evita acceso BD en tests que ya envían IDs numéricos resueltos."""
    from decimal import Decimal

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.resolver_producto_fk",
        lambda v, idx=None: int(v),
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.resolver_tercero_fk",
        lambda v: int(v),
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.resolver_bodega_fk",
        lambda v, idx=None: int(v),
    )
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_validar_cabecera_documento_ia",
        staticmethod(lambda **kwargs: None),
    )
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_aplicar_defaults_cabecera",
        classmethod(lambda cls, **kwargs: None),
    )
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_completar_precio_item",
        classmethod(lambda cls, item, **kwargs: None),
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.resolver_vendedor_fk",
        lambda v: int(v),
    )

    def fake_items_resumen(items_norm, productos_con_precio_sugerido=None):
        enriched = []
        subtotal = Decimal("0")
        for item in items_norm:
            cantidad = Decimal(str(item.get("cantidad", "1")))
            precio = Decimal(
                str(item.get("costo_unitario") or item.get("precio_unitario") or "0")
            )
            linea = cantidad * precio
            subtotal += linea
            enriched.append(
                {
                    "producto_id": int(item["producto"]),
                    "codigo": "COD",
                    "descripcion": f"Producto {item['producto']}",
                    "cantidad": str(cantidad),
                    "precio_unitario": str(precio),
                    "subtotal": str(linea),
                    "bodega_id": item.get("bodega"),
                }
            )
        return enriched, subtotal

    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_items_resumen_factura",
        staticmethod(fake_items_resumen),
    )

    tercero = SimpleNamespace(
        id=10,
        identificacion="123",
        nombre_completo="Cliente Demo",
    )

    class _FakeTerceroQS:
        def filter(self, **_k):
            return self

        def first(self):
            return tercero

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.Tercero.objects",
        _FakeTerceroQS(),
    )


def test_factura_http_muestra_precio_sugerido_en_confirmacion(monkeypatch):
    _mock_fk_resolvers_passthrough(monkeypatch)
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_crear_factura_http",
        classmethod(lambda **_k: {"status": "created"}),
    )
    tipo = SimpleNamespace(
        id=12,
        codigo="FV",
        descripcion="Factura venta",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
        cab_req_vendedor=0,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.get",
        lambda **_k: tipo,
    )
    bodega = SimpleNamespace(id=1, prefijo="PRE", descripcion="Principal", activo=True)
    monkeypatch.setattr(
        "ewoa.inventory.models.bodega.Bodega.objects.get",
        lambda **_k: bodega,
    )

    producto = SimpleNamespace(
        id=5,
        codigo="1001",
        descripcion="Enterizos",
        costo_ultimo=Decimal("0"),
        activo=True,
    )

    class FakeProdQS:
        def filter(self, **_k):
            return self

        def first(self):
            return producto

    class FakePrecioQS:
        def filter(self, **_k):
            return self

        def order_by(self, *_a):
            return self

        def first(self):
            return SimpleNamespace(precio=Decimal("90000"))

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.Producto.objects",
        FakeProdQS(),
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.ProductoPrecio.objects",
        FakePrecioQS(),
    )

    class FakeDocSer:
        def __init__(self, data=None, **_k):
            self.initial_data = data or {}
            self.errors = {}

        def is_valid(self):
            return True

    class FakeItemSer:
        def __init__(self, data=None, **_k):
            self.initial_data = data or {}
            self.errors = {}

        def is_valid(self):
            return True

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoSerializer",
        FakeDocSer,
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoItemSerializer",
        FakeItemSer,
    )
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_completar_precio_item",
        classmethod(
            lambda cls, item, **kwargs: item.__setitem__("precio_unitario", "90000")
            or True
        ),
    )

    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_venta",
        params={
            "documento": {
                "tercero": 10,
                "tipo_de_documento": 12,
                "fecha": "2026-08-21",
            },
            "items": [{"producto": 5, "bodega": 1, "cantidad": "5"}],
        },
    )
    assert result["status"] == "pending_confirmation"
    assert (
        result["accion_propuesta"]["params"]["items"][0]["precio_unitario"] == "90000"
    )


def test_factura_http_preview_sin_crear(monkeypatch):
    _mock_fk_resolvers_passthrough(monkeypatch)
    created = {"called": False}

    def fake_crear(*_a, **_k):
        created["called"] = True
        raise AssertionError("no crear")

    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_crear_factura_http",
        classmethod(fake_crear),
    )

    tipo = SimpleNamespace(
        id=12,
        codigo="FV",
        descripcion="Factura venta",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.get",
        lambda **_k: tipo,
    )
    bodega = SimpleNamespace(id=1, prefijo="PRE", descripcion="Principal", activo=True)
    monkeypatch.setattr(
        "ewoa.inventory.models.bodega.Bodega.objects.get",
        lambda **_k: bodega,
    )

    class FakeDocSer:
        def __init__(self, data=None, **_k):
            self.initial_data = data or {}
            self.errors = {}

        def is_valid(self):
            return True

    class FakeItemSer:
        def __init__(self, data=None, **_k):
            self.initial_data = data or {}
            self.errors = {}

        def is_valid(self):
            return True

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoSerializer",
        FakeDocSer,
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoItemSerializer",
        FakeItemSer,
    )

    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_venta",
        params={
            "documento": {
                "tercero": 10,
                "tipo_de_documento": 12,
                "fecha": "2026-08-21",
            },
            "items": [
                {"producto": 5, "bodega": 1, "cantidad": "2", "precio_unitario": "100"}
            ],
        },
    )
    assert created["called"] is False
    assert result["status"] == "pending_confirmation"
    assert result["accion_propuesta"]["params"]["documento"]["prefijo"] == "PRE"
    assert result["accion_propuesta"]["params"]["documento"]["tipo_de_documento"] == 12
    assert "FV" in result["message"]
    assert len(result["accion_propuesta"]["params"]["items"]) == 1


def test_factura_http_tercero_en_params_raiz(monkeypatch):
    _mock_fk_resolvers_passthrough(monkeypatch)
    captured = {"tercero": None}

    def fake_resolver_tercero(valor):
        captured["tercero"] = valor
        return 10

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.resolver_tercero_fk",
        fake_resolver_tercero,
    )

    tipo = SimpleNamespace(
        id=12,
        codigo="FV",
        descripcion="Factura venta",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.get",
        lambda **_k: tipo,
    )
    bodega = SimpleNamespace(id=1, prefijo="PRE", descripcion="Principal", activo=True)
    monkeypatch.setattr(
        "ewoa.inventory.models.bodega.Bodega.objects.get",
        lambda **_k: bodega,
    )

    class FakeSer:
        def __init__(self, data=None, **_k):
            self.initial_data = data or {}
            self.errors = {}

        def is_valid(self):
            return True

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoSerializer",
        FakeSer,
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoItemSerializer",
        FakeSer,
    )
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_crear_factura_http",
        classmethod(lambda **_k: {"status": "created"}),
    )

    IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_venta",
        params={
            "documento": {"tipo_de_documento": 12, "fecha": "2026-08-21"},
            "tercero_identificacion": "900123456",
            "items": [{"producto": 5, "bodega": 1, "cantidad": "1"}],
        },
    )
    assert captured["tercero"] == "900123456"


def test_factura_http_sin_tipo_documento():
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_factura_venta",
            params={
                "documento": {"tercero": 1},
                "items": [{"producto": 1, "bodega": 1, "cantidad": "1"}],
            },
        )
    assert "tipo_de_documento" in str(exc.value.detail).lower()


def test_factura_http_sin_items():
    with pytest.raises(IaAccionNoEjecutableError):
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_factura_venta",
            params={
                "documento": {"tercero": 1, "tipo_de_documento": 12},
                "items": [],
            },
        )


def test_factura_http_item_sin_producto(monkeypatch):
    _mock_fk_resolvers_passthrough(monkeypatch)
    tipo = SimpleNamespace(
        id=1,
        codigo="FV",
        descripcion="FV",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.get",
        lambda **_k: tipo,
    )
    bodega = SimpleNamespace(id=1, prefijo="A", descripcion="A", activo=True)
    monkeypatch.setattr(
        "ewoa.inventory.models.bodega.Bodega.objects.get",
        lambda **_k: bodega,
    )
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_factura_venta",
            params={
                "documento": {
                    "tercero": 1,
                    "tipo_de_documento": 1,
                    "fecha": "2026-01-01",
                    "prefijo": "A",
                },
                "items": [{"bodega": 1, "cantidad": "1"}],
            },
        )
    assert "producto" in str(exc.value.detail).lower()


def test_factura_http_confirmado_crea(monkeypatch):
    _mock_fk_resolvers_passthrough(monkeypatch)

    def fake_crear(cls, *, user, documento, items, resumen):
        assert documento["tercero"] == 10
        assert items[0]["producto"] == 5
        assert user.id == 1
        return {
            "status": "created",
            "message": "Factura PRE-15 creada correctamente. Total: $2000.00. Estado de pago: Sin pagar.",
            "entidad": "factura",
            "documento_id": 99,
            "numero_documento": "PRE-15",
            "total": "2000.00",
            "estado_pago": "Sin pagar",
            "resumen": {**resumen, "numero_documento": "PRE-15"},
        }

    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_crear_factura_http",
        classmethod(fake_crear),
    )
    tipo = SimpleNamespace(
        id=12,
        codigo="FV",
        descripcion="Factura venta",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.get",
        lambda **_k: tipo,
    )
    bodega = SimpleNamespace(id=1, prefijo="PRE", descripcion="Principal", activo=True)
    monkeypatch.setattr(
        "ewoa.inventory.models.bodega.Bodega.objects.get",
        lambda **_k: bodega,
    )

    class FakeDocSer:
        def __init__(self, data=None, **_k):
            self.initial_data = data or {}
            self.errors = {}

        def is_valid(self):
            return True

    class FakeItemSer:
        def __init__(self, data=None, **_k):
            self.initial_data = data or {}
            self.errors = {}

        def is_valid(self):
            return True

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoSerializer",
        FakeDocSer,
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoItemSerializer",
        FakeItemSer,
    )

    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_venta",
        params={
            "documento": {
                "tercero": 10,
                "tipo_de_documento": 12,
                "fecha": "2026-08-21",
                "prefijo": "PRE",
            },
            "items": [
                {"producto": 5, "bodega": 1, "cantidad": "2", "precio_unitario": "1000"}
            ],
            "confirmado": True,
        },
    )
    assert result["status"] == "created"
    assert result["numero_documento"] == "PRE-15"
    assert result["estado_pago"] == "Sin pagar"


def test_factura_http_producto_por_nombre(monkeypatch):
    _mock_fk_resolvers_passthrough(monkeypatch)
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.resolver_producto_fk",
        lambda v, idx=None: 99 if v == "holanena" else int(v),
    )

    created = {"called": False}

    def fake_crear(cls, *, user, documento, items, resumen):
        created["called"] = True
        assert items[0]["producto"] == 99
        return {
            "status": "created",
            "message": "Factura PRE-15 creada correctamente.",
            "entidad": "factura",
            "documento_id": 99,
            "numero_documento": "PRE-15",
            "total": "2000.00",
            "estado_pago": "Sin pagar",
            "resumen": resumen,
        }

    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_crear_factura_http",
        classmethod(fake_crear),
    )
    tipo = SimpleNamespace(
        id=4,
        codigo="FEP",
        descripcion="Factura de Venta Electrónica",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.get",
        lambda **_k: tipo,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.filter",
        lambda **_k: MagicMock(first=lambda: tipo),
    )
    bodega = SimpleNamespace(id=1, prefijo="PRE", descripcion="Principal", activo=True)
    monkeypatch.setattr(
        "ewoa.inventory.models.bodega.Bodega.objects.get",
        lambda **_k: bodega,
    )

    class FakeDocSer:
        def __init__(self, data=None, **_k):
            self.errors = {}

        def is_valid(self):
            return True

    class FakeItemSer:
        def __init__(self, data=None, **_k):
            self.errors = {}

        def is_valid(self):
            return True

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoSerializer",
        FakeDocSer,
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoItemSerializer",
        FakeItemSer,
    )

    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_venta",
        params={
            "documento": {
                "tercero": 10,
                "tipo_de_documento": "FEP",
                "fecha": "2026-08-24",
            },
            "items": [
                {
                    "producto": "holanena",
                    "bodega": 1,
                    "cantidad": "2",
                    "precio_unitario": "1000",
                }
            ],
            "confirmado": True,
        },
    )
    assert created["called"] is True
    assert result["status"] == "created"
    assert result["numero_documento"] == "PRE-15"


def test_factura_http_preview_sin_numero_documento(monkeypatch):
    """Nefer no debe enviar numero_documento; el ERP lo asigna por consecutivo."""
    _mock_fk_resolvers_passthrough(monkeypatch)

    def fake_validar_cabecera(*, user, documento, tipo):
        assert "numero_documento" not in documento

    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_validar_cabecera_documento_ia",
        staticmethod(fake_validar_cabecera),
    )

    created = {"called": False}

    def fake_crear(*_a, **_k):
        created["called"] = True
        raise AssertionError("no crear en preview")

    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_crear_factura_http",
        classmethod(fake_crear),
    )

    tipo = SimpleNamespace(
        id=12,
        codigo="FEP",
        descripcion="Factura venta",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.get",
        lambda **_k: tipo,
    )
    bodega = SimpleNamespace(id=1, prefijo="PRE", descripcion="Principal", activo=True)
    monkeypatch.setattr(
        "ewoa.inventory.models.bodega.Bodega.objects.get",
        lambda **_k: bodega,
    )

    class FakeItemSer:
        def __init__(self, data=None, **_k):
            self.errors = {}

        def is_valid(self):
            return True

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoItemSerializer",
        FakeItemSer,
    )

    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_venta",
        params={
            "documento": {
                "tercero": 10,
                "tipo_de_documento": 12,
                "fecha": "2026-08-24",
            },
            "items": [
                {"producto": 5, "bodega": 1, "cantidad": "1", "precio_unitario": "1000"}
            ],
        },
    )
    assert created["called"] is False
    assert result["status"] == "pending_confirmation"
    assert "numero_documento" not in result["accion_propuesta"]["params"]["documento"]


def test_factura_sin_documento_delega_legacy(monkeypatch):
    called = {}

    def fake_legacy(*, user, action_name, params):
        called["action_name"] = action_name
        called["confirmado"] = params.get("confirmado")
        return {"status": "pending_confirmation", "message": "legacy"}

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.IaFacturaCreacionService.ejecutar",
        staticmethod(fake_legacy),
    )
    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_compra",
        params={
            "tercero_id": 3,
            "items": [{"producto_id": 1, "cantidad": 1}],
            "confirmado": False,
        },
    )
    assert result["message"] == "legacy"
    assert called["action_name"] == "crear_factura_compra"
    assert called["confirmado"] is False


def test_exige_vendedor_si_cab_req():
    tipo = SimpleNamespace(cab_req_vendedor=1)
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService._exigir_cabecera_requerida({}, tipo)
    assert "vendedor" in _mensaje_desde_exc(exc.value).lower()


def test_no_exige_vendedor_si_opcional():
    tipo = SimpleNamespace(cab_req_vendedor=2)
    IaEntidadCreacionService._exigir_cabecera_requerida({}, tipo)


def test_mapear_item_compra_usa_costo_unitario():
    item = {"producto": 1, "precio_unitario": "1000", "cantidad": "1"}
    IaEntidadCreacionService._mapear_campos_precio_item(item, es_compra=True)
    assert item["costo_unitario"] == "1000"
    assert "precio_unitario" not in item


def test_mapear_item_venta_usa_precio_unitario():
    item = {"producto": 1, "costo_unitario": "800", "cantidad": "1"}
    IaEntidadCreacionService._mapear_campos_precio_item(item, es_compra=False)
    assert item["precio_unitario"] == "800"
    assert "costo_unitario" not in item


def test_completar_precio_compra_usa_costo_ultimo(monkeypatch):
    producto = SimpleNamespace(
        costo_ultimo=Decimal("1500"),
        descripcion="salchicha",
        codigo="6",
    )

    class FakeProdQS:
        def filter(self, **_k):
            return self

        def first(self):
            return producto

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.Producto.objects",
        FakeProdQS(),
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.ProductoPrecio.objects",
        SimpleNamespace(
            filter=lambda **_k: SimpleNamespace(
                order_by=lambda *_a: SimpleNamespace(first=lambda: None)
            )
        ),
    )
    item = {"producto": 7}
    sugerido = IaEntidadCreacionService._completar_precio_item(
        item, es_compra=True, idx=1
    )
    assert item["precio_unitario"] == "1500"
    assert sugerido is True


def test_completar_precio_sin_costo_ni_lista_pide_dato(monkeypatch):
    producto = SimpleNamespace(
        costo_ultimo=0,
        descripcion="salchicha",
        codigo="6",
    )

    class FakeProdQS:
        def filter(self, **_k):
            return self

        def first(self):
            return producto

    class FakePrecioQS:
        def filter(self, **_k):
            return self

        def order_by(self, *_a):
            return self

        def first(self):
            return None

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.Producto.objects",
        FakeProdQS(),
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.ProductoPrecio.objects",
        FakePrecioQS(),
    )
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService._completar_precio_item(
            {"producto": 7}, es_compra=True, idx=1
        )
    assert "precio" in _mensaje_desde_exc(exc.value).lower()


def _tipo_y_bodega_compra(monkeypatch, *, cab_req_vendedor=0):
    _mock_fk_resolvers_passthrough(monkeypatch)
    tipo = SimpleNamespace(
        id=7,
        codigo="FCP",
        descripcion="Factura de Compra",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        activo=True,
        cab_req_vendedor=cab_req_vendedor,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.get",
        lambda **_k: tipo,
    )
    bodega = SimpleNamespace(id=1, prefijo="01", descripcion="Principal", activo=True)
    monkeypatch.setattr(
        "ewoa.inventory.models.bodega.Bodega.objects.get",
        lambda **_k: bodega,
    )
    return tipo


def test_factura_http_compra_mapea_costo_unitario(monkeypatch):
    _tipo_y_bodega_compra(monkeypatch)
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_crear_factura_http",
        classmethod(lambda **_k: {"status": "created"}),
    )
    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_compra",
        params={
            "documento": {
                "tercero": 10,
                "tipo_de_documento": 7,
                "fecha": "2026-09-02",
            },
            "items": [
                {
                    "producto": 7,
                    "bodega": 1,
                    "cantidad": "1",
                    "precio_unitario": "1000",
                }
            ],
        },
    )
    item = result["accion_propuesta"]["params"]["items"][0]
    assert item["costo_unitario"] == "1000"
    assert "precio_unitario" not in item


def test_factura_http_exige_vendedor_si_tipo_lo_requiere(monkeypatch):
    _tipo_y_bodega_compra(monkeypatch, cab_req_vendedor=1)
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_factura_compra",
            params={
                "documento": {
                    "tercero": 10,
                    "tipo_de_documento": 7,
                    "fecha": "2026-09-02",
                },
                "items": [
                    {
                        "producto": 7,
                        "bodega": 1,
                        "cantidad": "1",
                        "precio_unitario": "1000",
                    }
                ],
            },
        )
    assert "vendedor" in _mensaje_desde_exc(exc.value).lower()


def test_factura_http_usa_vendedor_predeterminado(monkeypatch):
    _tipo_y_bodega_compra(monkeypatch, cab_req_vendedor=1)

    def fake_defaults(cls, *, user, documento, tipo):
        del cls, user, tipo
        documento["vendedor"] = 7

    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_aplicar_defaults_cabecera",
        classmethod(fake_defaults),
    )
    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_crear_factura_http",
        classmethod(lambda **_k: {"status": "created"}),
    )
    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_compra",
        params={
            "documento": {
                "tercero": 10,
                "tipo_de_documento": 7,
                "fecha": "2026-09-02",
            },
            "items": [
                {
                    "producto": 7,
                    "bodega": 1,
                    "cantidad": "1",
                    "precio_unitario": "1000",
                }
            ],
        },
    )
    assert result["accion_propuesta"]["params"]["documento"]["vendedor"] == 7


def test_factura_http_compra_confirmada_con_costo_unitario(monkeypatch):
    """Confirmar compra con ítem que solo trae costo_unitario NO debe fallar."""
    _tipo_y_bodega_compra(monkeypatch)

    def fake_crear(cls, *, user, documento, items, resumen):
        del cls, user, documento
        assert items[0]["costo_unitario"] == "1500"
        assert "precio_unitario" not in items[0]
        return {
            "status": "created",
            "message": "Factura 01-9 creada correctamente.",
            "entidad": "factura",
            "documento_id": 9,
            "numero_documento": "01-9",
            "total": "1500.00",
            "estado_pago": "Sin pagar",
            "resumen": resumen,
        }

    monkeypatch.setattr(
        IaEntidadCreacionService,
        "_crear_factura_http",
        classmethod(fake_crear),
    )
    result = IaEntidadCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_compra",
        params={
            "documento": {
                "tercero": 10,
                "tipo_de_documento": 7,
                "fecha": "2026-09-02",
            },
            "items": [
                {
                    "producto": 7,
                    "bodega": 1,
                    "cantidad": "1",
                    "costo_unitario": "1500",
                }
            ],
            "confirmado": True,
        },
    )
    assert result["status"] == "created"
    assert result["numero_documento"] == "01-9"


def test_factura_http_venta_exige_vendedor_si_cab_req(monkeypatch):
    """En venta con cab_req_vendedor=1, debe pedir vendedor de forma propositiva."""
    _mock_fk_resolvers_passthrough(monkeypatch)
    tipo = SimpleNamespace(
        id=12,
        codigo="FV",
        descripcion="Factura venta",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        activo=True,
        cab_req_vendedor=1,
    )
    monkeypatch.setattr(
        "ewoa.inventory.models.tipo_documento.TipoDocumento.objects.get",
        lambda **_k: tipo,
    )
    bodega = SimpleNamespace(id=1, prefijo="PRE", descripcion="Principal", activo=True)
    monkeypatch.setattr(
        "ewoa.inventory.models.bodega.Bodega.objects.get",
        lambda **_k: bodega,
    )
    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_factura_venta",
            params={
                "documento": {
                    "tercero": 10,
                    "tipo_de_documento": 12,
                    "fecha": "2026-09-02",
                },
                "items": [
                    {
                        "producto": 5,
                        "bodega": 1,
                        "cantidad": "1",
                        "precio_unitario": "1000",
                    }
                ],
            },
        )
    assert "vendedor" in _mensaje_desde_exc(exc.value).lower()


def test_crear_factura_http_mensaje_amigable_resolucion_fep(monkeypatch):
    """Bug 18: error de resolución FEP/consecutivo → mensaje proactivo, no triple-stack."""
    from ewoa.inventory.errors.errores_consecutivo import ConsecutivoCreateError

    resumen = {
        "tipo_operacion": "venta",
        "tipo_documento": {"id": 4, "codigo": "FEP", "descripcion": "Factura venta"},
        "bodega": {"id": 1, "prefijo": "PRE", "descripcion": "Principal"},
    }

    def fake_crear_documento(*_a, **_k):
        raise ConsecutivoCreateError(
            mensaje=(
                "No existe resolución de facturación configurada para el tipo "
                "de documento 'FEP' y bodega 'Principal'"
            ),
            solucion="Configure una resolución de facturación.",
        )

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoService.crear_documento",
        fake_crear_documento,
    )
    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.DocumentoItemService.crear_item",
        lambda *_a, **_k: None,
    )

    with pytest.raises(IaAccionNoEjecutableError) as exc:
        IaEntidadCreacionService._crear_factura_http(
            user=SimpleNamespace(id=1),
            documento={
                "tipo_de_documento": 4,
                "prefijo": "PRE",
                "fecha": "2026-09-02",
                "tercero": 10,
            },
            items=[
                {
                    "producto": 5,
                    "bodega": 1,
                    "cantidad": "1",
                    "precio_unitario": "1000",
                }
            ],
            resumen=resumen,
        )

    motivo = str(exc.value.motivo)
    assert "No hay resolución de facturación configurada" in motivo
    assert "tipo FEP" in motivo
    assert "bodega Principal" in motivo
    assert "Configúrala en el ERP" in motivo
    assert "Error al gestionar consecutivo" not in motivo
