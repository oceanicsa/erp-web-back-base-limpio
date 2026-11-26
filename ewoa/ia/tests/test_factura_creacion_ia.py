"""Tests del flujo OceanicIA de creación de facturas pendientes."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from ewoa.ia.errors import IaAccionNoEjecutableError, IaConfirmacionAccionInvalidaError
from ewoa.ia.services.action_service import IaActionService
from ewoa.ia.services.chat_orchestrator_service import IaChatOrchestratorService
from ewoa.ia.services.factura_creacion_service import IaFacturaCreacionService
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants


def test_action_service_ejecuta_handler_crear_factura(monkeypatch):
    monkeypatch.setattr(
        IaActionService,
        "_load_catalog",
        staticmethod(
            lambda: {
                "crear_factura_venta": {
                    "description": "Crear FV",
                    "handler": "crear_entidad",
                    "method": "LOCAL",
                    "required_params": ["documento", "items"],
                    "optional_params": ["tercero_id", "confirmado"],
                    "defaults": {},
                    "category": "documento",
                    "execute_when_complete": True,
                    "requires_user_confirmation": True,
                }
            }
        ),
    )

    captured = {}

    def fake_ejecutar(*, user, action_name, params):
        captured["user"] = user
        captured["action_name"] = action_name
        captured["params"] = params
        return {
            "status": "pending_confirmation",
            "message": "¿Confirmas?",
            "resumen": {"total_estimado": "1000"},
            "accion_propuesta": {
                "action_name": action_name,
                "params": {"tercero_id": 1, "items": params["items"]},
            },
        }

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.IaEntidadCreacionService.ejecutar",
        staticmethod(fake_ejecutar),
    )

    resolution = IaActionService.resolve(
        user=SimpleNamespace(id=7),
        action_name="crear_factura_venta",
        params={
            "documento": {"tercero": 1, "tipo_de_documento": 12},
            "items": [{"producto": 2, "bodega": 1, "cantidad": 1}],
        },
    )

    assert resolution.executed is True
    assert resolution.category == "documento"
    assert resolution.result["status"] == "pending_confirmation"
    assert captured["action_name"] == "crear_factura_venta"
    assert captured["params"]["items"][0]["producto"] == 2


def test_flujo_action_devuelve_requires_confirmation(monkeypatch):
    captured = {}

    def fake_resolve(*, user, action_name, params, erp_confirmed=False):
        del user, params, erp_confirmed
        from ewoa.ia.services.action_service import IaActionResolution

        return IaActionResolution(
            action_name=action_name,
            description="Crear FV",
            required_params=["documento", "items"],
            optional_params=[],
            provided_params={
                "documento": {"tercero": 9},
                "items": [{"producto": 1, "bodega": 1, "cantidad": 1}],
            },
            missing_params=[],
            execute_when_complete=True,
            handler="crear_entidad",
            category="documento",
            executed=True,
            result={
                "status": "pending_confirmation",
                "message": "Resumen de prueba",
                "resumen": {"total_estimado": "5000"},
                "accion_propuesta": {
                    "action_name": "crear_factura_venta",
                    "params": {
                        "documento": {"tercero": 9},
                        "items": [{"producto": 1, "bodega": 1, "cantidad": "1"}],
                    },
                },
            },
            result_message="Resumen de prueba",
        )

    def fake_guardar(_cls, *, user, conversacion, contenido, metadata, **_kwargs):
        del user, conversacion
        captured["contenido"] = contenido
        captured["metadata"] = metadata
        return {"ok": True}

    def fake_audit(**kwargs):
        captured["audit"] = kwargs

    monkeypatch.setattr(IaActionService, "resolve", staticmethod(fake_resolve))
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(fake_guardar),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_registrar_auditoria",
        staticmethod(fake_audit),
    )

    result = IaChatOrchestratorService._flujo_action(
        user=SimpleNamespace(id=1),
        conversacion=SimpleNamespace(modulo_activo="inventario"),
        pregunta="crea factura",
        respuesta={
            "type": "action",
            "action_name": "crear_factura_venta",
            "params": {"items": [{"producto_id": 1, "cantidad": 1}]},
        },
        contexto_negocio="",
        historial=[],
        depth=0,
    )

    assert result == {"ok": True}
    assert captured["contenido"] == "Resumen de prueba"
    assert captured["metadata"]["requires_confirmation"] is True
    assert (
        captured["metadata"]["accion_propuesta"]["action_name"] == "crear_factura_venta"
    )
    assert captured["audit"]["action_type"] == "chat"


def test_assert_accion_confirmation_ok():
    conversacion = SimpleNamespace(
        mensajes=SimpleNamespace(
            filter=lambda **_kwargs: SimpleNamespace(
                order_by=lambda *_a: SimpleNamespace(
                    first=lambda: SimpleNamespace(
                        metadata={
                            "type": "action",
                            "requires_confirmation": True,
                            "accion_propuesta": {
                                "action_name": "crear_factura_venta",
                                "params": {
                                    "tercero_id": 1,
                                    "items": [{"producto_id": 2}],
                                },
                            },
                        }
                    )
                )
            )
        )
    )
    IaChatOrchestratorService._assert_accion_confirmation_matches_last_proposal(
        conversacion=conversacion,
        accion_propuesta={
            "action_name": "crear_factura_venta",
            "params": {"tercero_id": 1, "items": [{"producto_id": 2}]},
        },
    )


def test_assert_accion_confirmation_raises_on_mismatch():
    conversacion = SimpleNamespace(
        mensajes=SimpleNamespace(
            filter=lambda **_kwargs: SimpleNamespace(
                order_by=lambda *_a: SimpleNamespace(
                    first=lambda: SimpleNamespace(
                        metadata={
                            "type": "action",
                            "requires_confirmation": True,
                            "accion_propuesta": {
                                "action_name": "crear_factura_venta",
                                "params": {"tercero_id": 1},
                            },
                        }
                    )
                )
            )
        )
    )
    with pytest.raises(IaConfirmacionAccionInvalidaError):
        IaChatOrchestratorService._assert_accion_confirmation_matches_last_proposal(
            conversacion=conversacion,
            accion_propuesta={
                "action_name": "crear_factura_compra",
                "params": {"tercero_id": 1},
            },
        )


def test_entidad_tercero_requiere_payload():
    from ewoa.ia.services.entidad_creacion_service import IaEntidadCreacionService

    with pytest.raises(IaAccionNoEjecutableError):
        IaEntidadCreacionService.ejecutar(
            user=SimpleNamespace(id=1),
            action_name="crear_tercero",
            params={},
        )


def test_factura_service_items_debe_ser_lista():
    with pytest.raises(IaAccionNoEjecutableError):
        IaFacturaCreacionService._resolver_items(
            "no-lista",
            bodega_default=SimpleNamespace(id=1, activo=True),
            es_compra=False,
        )


@pytest.mark.django_db
def test_entidad_producto_preview_valida_serializer(monkeypatch):
    from ewoa.ia.services.entidad_creacion_service import IaEntidadCreacionService
    from ewoa.inventory.tests.factories import DianTarifaIvaFactory

    tarifa_iva = DianTarifaIvaFactory(porcentaje=Decimal("19"), activo=True)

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
            return True

        @property
        def errors(self):
            return {}

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.ProductoSerializer",
        FakeSer,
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
                "descripcion": "Demo",
                "tarifa_iva": tarifa_iva.id,
                "activo": True,
                "maneja_existencias": True,
                "usar_en_facturacion": True,
            }
        },
    )
    assert result["status"] == "pending_confirmation"
    assert result["accion_propuesta"]["action_name"] == "crear_producto"


def test_flujo_action_devuelve_error_retryable(monkeypatch):
    from ewoa.ia.errors import IaAccionNoEjecutableError

    captured = {}

    def fake_resolve(*, user, action_name, params, erp_confirmed=False):
        del user, action_name, params
        raise IaAccionNoEjecutableError(motivo="identificación duplicada")

    def fake_guardar(_cls, *, user, conversacion, contenido, metadata, **_kwargs):
        del user, conversacion
        captured["contenido"] = contenido
        captured["metadata"] = metadata
        return {"ok": True}

    monkeypatch.setattr(IaActionService, "resolve", staticmethod(fake_resolve))
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(fake_guardar),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_registrar_auditoria",
        staticmethod(lambda **kwargs: None),
    )

    result = IaChatOrchestratorService._flujo_action(
        user=SimpleNamespace(id=1),
        conversacion=SimpleNamespace(
            modulo_activo="inventario",
            mensajes=SimpleNamespace(
                order_by=lambda *_a: [],
                filter=lambda **_kwargs: SimpleNamespace(
                    order_by=lambda *_a: [],
                    first=lambda: None,
                ),
            ),
        ),
        pregunta="crea tercero",
        respuesta={"type": "action", "action_name": "crear_tercero", "params": {}},
        contexto_negocio="",
        historial=[],
        depth=0,
    )
    assert result == {"ok": True}
    assert captured["metadata"]["retryable"] is True
    assert "duplicada" in captured["contenido"].lower()


def test_factura_service_preview_sin_crear(monkeypatch):
    tipo = SimpleNamespace(
        id=10,
        codigo="FV",
        descripcion="Factura venta",
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
        cab_req_vendedor=0,
        activo=True,
    )
    tercero = SimpleNamespace(
        id=5,
        identificacion="900",
        nombre_completo="Cliente Demo",
        activo=True,
    )
    bodega = SimpleNamespace(id=3, descripcion="Principal", prefijo="PRE", activo=True)
    producto = SimpleNamespace(
        id=8,
        codigo="P1",
        descripcion="Producto 1",
        activo=True,
        costo_ultimo=Decimal("0"),
    )
    item = SimpleNamespace(
        producto=producto,
        cantidad=Decimal("2"),
        precio_unitario=Decimal("1000"),
        bodega=bodega,
    )

    monkeypatch.setattr(
        IaFacturaCreacionService,
        "_resolver_contexto",
        classmethod(
            lambda cls, *, user, clase_documento, params: {
                "clase_documento": clase_documento,
                "tipo_documento": tipo,
                "tercero": tercero,
                "vendedor": None,
                "bodega": bodega,
                "prefijo": "PRE",
                "fecha": __import__("datetime").date(2026, 8, 21),
                "items": [item],
                "observaciones": "",
                "documento_externo": "",
                "forma_de_pago_id": None,
            }
        ),
    )

    created = {"called": False}

    def fake_crear(*_a, **_k):
        created["called"] = True
        raise AssertionError("No debe crear sin confirmación")

    monkeypatch.setattr(
        IaFacturaCreacionService, "_crear_documento", classmethod(fake_crear)
    )

    result = IaFacturaCreacionService.ejecutar(
        user=SimpleNamespace(id=1),
        action_name="crear_factura_venta",
        params={"tercero_id": 5, "items": [{"producto_id": 8, "cantidad": 2}]},
    )

    assert created["called"] is False
    assert result["status"] == "pending_confirmation"
    assert result["accion_propuesta"]["params"]["tercero_id"] == 5
    assert result["resumen"]["total_estimado"] == "2000.00"
