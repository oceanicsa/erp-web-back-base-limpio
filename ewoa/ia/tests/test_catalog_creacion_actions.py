"""Tests del catálogo OceanicIA: acciones de creación registradas."""

from types import SimpleNamespace

from ewoa.ia.services.action_service import IaActionService


def test_catalogo_incluye_pos_cuadre_caja_pdf():
    IaActionService.clear_catalog_cache()
    cfg = IaActionService._load_catalog()["pos_cuadre_caja_pdf"]
    assert cfg.get("endpoint") == "/api/pos/informe/cuadre-caja/"
    assert cfg.get("defaults", {}).get("imprimir") is True


def test_catalogo_incluye_acciones_creacion():
    catalog = IaActionService._load_catalog()
    for name in (
        "crear_tercero",
        "crear_producto",
        "crear_factura_venta",
        "crear_factura_compra",
    ):
        assert name in catalog, f"Falta acción {name} en report_catalog.yaml"
        cfg = catalog[name]
        assert cfg.get("handler") == "crear_entidad"
        assert cfg.get("category") == "documento"
        assert cfg.get("requires_user_confirmation") is True
        assert cfg.get("continue_with_microservice") is False


def test_catalogo_crear_tercero_requiere_payload():
    cfg = IaActionService._load_catalog()["crear_tercero"]
    assert "payload" in cfg["required_params"]


def test_catalogo_crear_producto_requiere_payload():
    cfg = IaActionService._load_catalog()["crear_producto"]
    assert "payload" in cfg["required_params"]


def test_catalogo_factura_requiere_documento_e_items():
    IaActionService.clear_catalog_cache()
    cfg = IaActionService._load_catalog()["crear_factura_venta"]
    assert "items" in cfg["required_params"]
    assert "documento" in cfg["required_params"]


def test_resolve_crear_tercero_missing_payload():
    resolution = IaActionService.resolve(
        user=SimpleNamespace(id=1),
        action_name="crear_tercero",
        params={},
    )
    assert resolution.executed is False
    assert "payload" in resolution.missing_params


def test_resolve_ignora_confirmado_sin_erp_confirmed(monkeypatch):
    """Nefer no puede forzar creación con confirmado=true."""
    called = {"confirmado": None}

    def _fake_ejecutar(*, user, action_name, params):
        called["confirmado"] = params.get("confirmado")
        return {
            "status": "pending_confirmation",
            "message": "preview",
            "accion_propuesta": {"action_name": action_name, "params": params},
        }

    monkeypatch.setattr(
        "ewoa.ia.services.entidad_creacion_service.IaEntidadCreacionService.ejecutar",
        _fake_ejecutar,
    )
    resolution = IaActionService.resolve(
        user=SimpleNamespace(id=1),
        action_name="crear_tercero",
        params={"payload": {"nit": "1", "docType": 1}, "confirmado": True},
        erp_confirmed=False,
    )
    assert resolution.executed is True
    assert called["confirmado"] is None
    assert resolution.result["status"] == "pending_confirmation"
