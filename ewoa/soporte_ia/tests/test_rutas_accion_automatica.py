"""
Acciones de navegación inferidas desde artículos.
"""

from __future__ import annotations

from ewoa.soporte_ia.services.rutas_catalogo import (
    asegurar_accion_navegacion,
    filtrar_acciones_validas,
    resolver_route_key_desde_fuentes,
    route_key_desde_articulo,
)


def test_resolver_route_desde_articulo_terceros():
    articulos = [
        {
            "slug": "terceros",
            "title": "Terceros",
            "help_modules": {"slug": "facturacion"},
        }
    ]
    assert route_key_desde_articulo(articulos[0]) == "Terceros"
    assert resolver_route_key_desde_fuentes(articulos, []) == "Terceros"


def test_sources_llm_tienen_prioridad_sobre_rag():
    articulos = [
        {
            "slug": "banco-cajas",
            "title": "Banco",
            "help_modules": {"slug": "cxc"},
        }
    ]
    sources = [{"module": "contabilidad", "slug": "plan-de-cuentas", "title": "PUC"}]
    rk = resolver_route_key_desde_fuentes(
        articulos, sources, pregunta="cuenta contable"
    )
    assert rk == "ContabilidadPlanDeCuentas"


def test_asegurar_accion_si_modelo_no_la_envia():
    rk = "Terceros"
    acciones = asegurar_accion_navegacion([], rk)
    validas = filtrar_acciones_validas(acciones)
    assert len(validas) == 1
    assert validas[0]["route_key"] == "Terceros"
    assert validas[0]["vue_route_name"] == "TercerosModalView"


def test_asegurar_accion_no_antepone_si_llm_ya_envio_valida():
    inferida = "ContabilidadBancos"
    llm = [{"label": "Plan", "route_key": "ContabilidadPlanDeCuentas"}]
    acciones = asegurar_accion_navegacion(llm, inferida)
    validas = filtrar_acciones_validas(acciones)
    assert len(validas) == 1
    assert validas[0]["route_key"] == "ContabilidadPlanDeCuentas"


def test_cxc_nota_mapea_transacciones():
    art = {"slug": "nota", "help_modules": {"slug": "cxc"}}
    assert route_key_desde_articulo(art) == "CxcNotas"


def test_rag_prevalece_sobre_fuente_llm_incorrecta():
    articulos = [
        {
            "slug": "nota-credito-venta",
            "title": "Nota crédito de venta",
            "summary": "Crear notas crédito sobre facturas de venta.",
            "how_to_use": "1. Facturación 2. Notas de crédito 3. Adicionar.",
            "help_modules": {"slug": "facturacion"},
        },
        {
            "slug": "productos",
            "title": "Productos",
            "summary": "Catálogo de productos.",
            "help_modules": {"slug": "facturacion"},
        },
    ]
    sources = [{"module": "facturacion", "slug": "productos", "title": "Productos"}]
    rk = resolver_route_key_desde_fuentes(
        articulos,
        sources,
        pregunta="unanotacredito",
    )
    assert rk == "NotaCreditoVenta"
