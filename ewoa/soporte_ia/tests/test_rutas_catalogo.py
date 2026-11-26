"""Validación de acciones sugeridas por el agente."""

from ewoa.soporte_ia.services.rutas_catalogo import (
    asegurar_accion_navegacion,
    filtrar_acciones_validas,
    route_key_desde_slug,
)


def test_filtrar_descarta_route_key_inventado():
    acciones = [
        {"label": "Ir", "route_key": "RutaInexistente"},
        {"label": "Suscripción", "route_key": "Suscripcion"},
    ]
    salida = filtrar_acciones_validas(acciones)
    assert len(salida) == 1
    assert salida[0]["route_key"] == "Suscripcion"
    assert salida[0]["vue_route_name"] == "Suscripcion"


def test_factura_venta_incluye_menu_key_shortcut():
    assert route_key_desde_slug("factura-venta") == "FacturaVenta"
    acciones = filtrar_acciones_validas(
        asegurar_accion_navegacion([], "FacturaVenta")
    )
    assert len(acciones) == 1
    assert acciones[0]["menu_key"] == "shortcut-factura-venta"
    assert acciones[0]["vue_route_name"] == "MovimientoGenericDisenoB"


def test_terceros_apunta_a_modal_activo():
    acciones = filtrar_acciones_validas(
        asegurar_accion_navegacion([], "Terceros")
    )
    assert acciones[0]["vue_route_name"] == "TercerosModalView"
