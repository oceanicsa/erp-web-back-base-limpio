"""Tests unitarios: confirmación de acciones de creación en el orquestador IA."""

from types import SimpleNamespace

import pytest

from ewoa.ia.errors import IaConfirmacionAccionInvalidaError
from ewoa.ia.models.auditoria import IaActionType
from ewoa.ia.serializers.conversacion import IaEnviarMensajeSerializer
from ewoa.ia.services.action_service import IaActionResolution, IaActionService
from ewoa.ia.services.chat_orchestrator_service import IaChatOrchestratorService


def _conversacion_mock_vacia(**extra):
    mensajes = SimpleNamespace(
        order_by=lambda *_a: [],
        filter=lambda **_kwargs: SimpleNamespace(
            order_by=lambda *_a: [],
            first=lambda: None,
        ),
    )
    return SimpleNamespace(mensajes=mensajes, **extra)


def _conv_con_propuesta(accion_propuesta):
    return SimpleNamespace(
        mensajes=SimpleNamespace(
            filter=lambda **_kwargs: SimpleNamespace(
                order_by=lambda *_a: SimpleNamespace(
                    first=lambda: SimpleNamespace(
                        metadata={
                            "type": "action",
                            "requires_confirmation": True,
                            "accion_propuesta": accion_propuesta,
                        }
                    )
                )
            )
        )
    )


def test_assert_accion_sin_mensaje_previo():
    conversacion = SimpleNamespace(
        mensajes=SimpleNamespace(
            filter=lambda **_k: SimpleNamespace(
                order_by=lambda *_a: SimpleNamespace(first=lambda: None)
            )
        )
    )
    with pytest.raises(IaConfirmacionAccionInvalidaError):
        IaChatOrchestratorService._assert_accion_confirmation_matches_last_proposal(
            conversacion=conversacion,
            accion_propuesta={"action_name": "crear_tercero", "params": {}},
        )


def test_assert_accion_no_pendiente():
    conversacion = SimpleNamespace(
        mensajes=SimpleNamespace(
            filter=lambda **_k: SimpleNamespace(
                order_by=lambda *_a: SimpleNamespace(
                    first=lambda: SimpleNamespace(
                        metadata={"type": "text", "requires_confirmation": False}
                    )
                )
            )
        )
    )
    with pytest.raises(IaConfirmacionAccionInvalidaError):
        IaChatOrchestratorService._assert_accion_confirmation_matches_last_proposal(
            conversacion=conversacion,
            accion_propuesta={"action_name": "crear_tercero", "params": {}},
        )


def test_assert_accion_nombre_distinto():
    conversacion = _conv_con_propuesta(
        {"action_name": "crear_tercero", "params": {"payload": {"nit": "1"}}}
    )
    with pytest.raises(IaConfirmacionAccionInvalidaError):
        IaChatOrchestratorService._assert_accion_confirmation_matches_last_proposal(
            conversacion=conversacion,
            accion_propuesta={
                "action_name": "crear_producto",
                "params": {"payload": {"nit": "1"}},
            },
        )


def test_assert_accion_acepta_params_editados():
    conversacion = _conv_con_propuesta(
        {
            "action_name": "crear_factura_compra",
            "params": {"items": [{"cantidad": "1", "precio_unitario": "1000"}]},
        }
    )
    IaChatOrchestratorService._assert_accion_confirmation_matches_last_proposal(
        conversacion=conversacion,
        accion_propuesta={
            "action_name": "crear_factura_compra",
            "params": {"items": [{"cantidad": "2", "costo_unitario": "1200"}]},
        },
    )


def test_ejecutar_accion_confirmada_tercero(monkeypatch):
    captured = {}

    def fake_resolve(*, user, action_name, params, erp_confirmed=False):
        captured["params"] = params
        captured["erp_confirmed"] = erp_confirmed
        return IaActionResolution(
            action_name=action_name,
            description="Crear tercero",
            required_params=["payload"],
            optional_params=[],
            provided_params=params,
            missing_params=[],
            execute_when_complete=True,
            handler="crear_entidad",
            category="documento",
            executed=True,
            result={
                "status": "created",
                "message": "Tercero creado",
                "entidad": "tercero",
                "entidad_id": 12,
                "resumen": {"id": 12},
            },
            result_message="Tercero creado",
        )

    def fake_guardar(_cls, *, user, conversacion, contenido, metadata, **_kwargs):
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

    result = IaChatOrchestratorService._ejecutar_accion_confirmada(
        user=SimpleNamespace(id=1),
        conversacion=_conversacion_mock_vacia(id=1, usuario=SimpleNamespace(id=1)),
        pregunta="Confirmar",
        accion_propuesta={
            "action_name": "crear_tercero",
            "params": {"payload": {"nit": "900"}},
        },
        contexto_negocio="",
        historial=[],
    )
    assert result == {"ok": True}
    assert captured["erp_confirmed"] is True
    assert "confirmado" not in captured["params"]
    assert captured["metadata"]["entidad"]["tipo"] == "tercero"
    assert captured["metadata"]["entidad"]["id"] == 12


def test_ejecutar_accion_confirmada_error_retryable(monkeypatch):
    from ewoa.ia.errors import IaAccionNoEjecutableError

    captured = {}

    def fake_resolve(*, user, action_name, params, erp_confirmed=False):
        raise IaAccionNoEjecutableError(motivo="periodo cerrado")

    monkeypatch.setattr(IaActionService, "resolve", staticmethod(fake_resolve))
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(
            lambda cls, *, user, conversacion, contenido, metadata, **_kwargs: captured.update(
                {"contenido": contenido, "metadata": metadata}
            )
            or {"ok": True}
        ),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_registrar_auditoria",
        staticmethod(lambda **kwargs: None),
    )

    result = IaChatOrchestratorService._ejecutar_accion_confirmada(
        user=SimpleNamespace(id=1),
        conversacion=SimpleNamespace(id=1, usuario=SimpleNamespace(id=1)),
        pregunta="Confirmar",
        accion_propuesta={"action_name": "crear_factura_venta", "params": {}},
        contexto_negocio="",
        historial=[],
    )
    assert result == {"ok": True}
    assert captured["metadata"]["retryable"] is True
    assert (
        captured["metadata"]["accion_propuesta"]["action_name"] == "crear_factura_venta"
    )
    assert "periodo" in captured["contenido"].lower()
    assert "Ajustemos ese dato" not in captured["contenido"]


def test_flujo_action_error_incluye_accion_propuesta(monkeypatch):
    from ewoa.ia.errors import IaAccionNoEjecutableError

    captured = {}

    def fake_resolve(*, user, action_name, params, erp_confirmed=False):
        raise IaAccionNoEjecutableError(
            motivo="indícame la tarifa de IVA (por ejemplo 19 % o 5 %)."
        )

    monkeypatch.setattr(IaActionService, "resolve", staticmethod(fake_resolve))
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(
            lambda cls, *, user, conversacion, contenido, metadata, **_kwargs: captured.update(
                {"contenido": contenido, "metadata": metadata}
            )
            or {"ok": True}
        ),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_registrar_auditoria",
        staticmethod(lambda **kwargs: None),
    )

    IaChatOrchestratorService._flujo_action(
        user=SimpleNamespace(id=1),
        conversacion=SimpleNamespace(modulo_activo="general"),
        pregunta="crea producto vestidos",
        respuesta={
            "type": "action",
            "action_name": "crear_producto",
            "params": {"payload": {"descripcion": "Vestidos"}},
        },
        contexto_negocio="",
        historial=[],
        depth=0,
    )
    assert captured["metadata"]["accion_propuesta"]["action_name"] == "crear_producto"
    assert (
        captured["metadata"]["accion_propuesta"]["params"]["payload"]["descripcion"]
        == "Vestidos"
    )
    assert "Para completar la acción, ajustemos esto" not in captured["contenido"]
    assert "Ajustemos ese dato" not in captured["contenido"]
    assert "tarifa de IVA" in captured["contenido"]


def test_flujo_action_quita_confirmado_de_nefer(monkeypatch):
    seen = {}

    def fake_resolve(*, user, action_name, params, erp_confirmed=False):
        seen["params"] = params
        seen["erp_confirmed"] = erp_confirmed
        return IaActionResolution(
            action_name=action_name,
            description="",
            required_params=["payload"],
            optional_params=[],
            provided_params=params,
            missing_params=[],
            execute_when_complete=True,
            handler="crear_entidad",
            category="documento",
            executed=True,
            result={
                "status": "pending_confirmation",
                "message": "ok",
                "accion_propuesta": {"action_name": action_name, "params": params},
            },
            result_message="ok",
        )

    monkeypatch.setattr(IaActionService, "resolve", staticmethod(fake_resolve))
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(lambda cls, **kwargs: {"ok": True}),
    )
    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_registrar_auditoria",
        staticmethod(lambda **kwargs: None),
    )

    IaChatOrchestratorService._flujo_action(
        user=SimpleNamespace(id=1),
        conversacion=SimpleNamespace(modulo_activo="general"),
        pregunta="crea",
        respuesta={
            "type": "action",
            "action_name": "crear_producto",
            "params": {"payload": {"descripcion": "X"}, "confirmado": True},
        },
        contexto_negocio="",
        historial=[],
        depth=0,
    )
    # El orquestador ya no hace pop local; resolve debe recibir erp_confirmed=False.
    # El fake ve params crudos; la garantía real está en IaActionService.resolve.
    assert seen["erp_confirmed"] is False


def test_infer_action_type_documento():
    resolution = IaActionResolution(
        action_name="crear_tercero",
        description="",
        required_params=[],
        optional_params=[],
        provided_params={},
        missing_params=[],
        execute_when_complete=True,
        category="documento",
    )
    assert (
        IaChatOrchestratorService._infer_action_type_from_resolution(resolution)
        == IaActionType.DOCUMENTO
    )


def test_serializer_acepta_confirmar_accion():
    ser = IaEnviarMensajeSerializer(
        data={
            "pregunta": "",
            "confirmar_accion": True,
            "accion_propuesta": {
                "action_name": "crear_tercero",
                "params": {"payload": {"nit": "1"}},
            },
        }
    )
    assert ser.is_valid(), ser.errors
    assert ser.validated_data["confirmar_accion"] is True
    assert ser.validated_data["accion_propuesta"]["action_name"] == "crear_tercero"


def test_serializer_defaults_confirmacion():
    ser = IaEnviarMensajeSerializer(data={"pregunta": "hola"})
    assert ser.is_valid(), ser.errors
    assert ser.validated_data["confirmar_accion"] is False
    assert ser.validated_data["accion_propuesta"] == {}


def test_confirmacion_duplicada_responde_amigable(monkeypatch):
    accion = {
        "action_name": "crear_producto",
        "params": {"payload": {"descripcion": "Papaya", "tarifa_iva": 1}},
    }
    conversacion = SimpleNamespace(
        id=1,
        mensajes=SimpleNamespace(
            filter=lambda **_kwargs: SimpleNamespace(
                order_by=lambda *_a: [
                    SimpleNamespace(
                        metadata={
                            "type": "action",
                            "requires_confirmation": False,
                            "confirmation_status": "confirmed",
                            "accion_propuesta": accion,
                        }
                    ),
                    SimpleNamespace(
                        metadata={
                            "type": "text",
                            "requires_confirmation": False,
                        }
                    ),
                ]
            )
        ),
    )
    captured = {}

    monkeypatch.setattr(
        IaChatOrchestratorService,
        "_guardar_respuesta_asistente",
        classmethod(
            lambda cls, *, user, conversacion, contenido, metadata, **_kwargs: captured.update(
                {"contenido": contenido, "metadata": metadata}
            )
            or {"ok": True}
        ),
    )

    result = IaChatOrchestratorService._respuesta_accion_ya_procesada(
        user=SimpleNamespace(id=1),
        conversacion=conversacion,
        accion_propuesta=accion,
    )
    assert result == {"ok": True}
    assert "ya está confirmada" in captured["contenido"].lower()
    assert captured["metadata"]["already_confirmed"] is True
