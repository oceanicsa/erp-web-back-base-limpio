"""Directrices de tono para análisis IA de informes (acciones estratégicas)."""

from __future__ import annotations

from typing import Any, Dict, Tuple

_MAX_TEXTO_RESUMEN = 8000
_MAX_DIRECTRICES_RAIZ = 2000
_MARCA_DATOS = "=== DATOS DEL INFORME ==="

DIRECTRICES_ACCIONES_ESTRATEGICAS = """
- retroalimentacion: interpreta hechos y cifras del informe (qué pasó).
- acciones: 3 a 5 pasos de gestión comercial u operación del negocio.
- Cada acción debe ser concreta, medible y anclada a datos del informe.
- Habla al dueño o gerente como empresa, no al operador del ERP.
- Prioriza: metas de ventas, ticket promedio, mix de productos, horarios,
  promociones, domicilios, propinas o equipo, flujo de caja como decisión.
- No uses acciones de backoffice ni de auditoría del sistema.
- Prohibido en acciones: verificar en el sistema, cerrar el día en ERP,
  conciliar o consignar, revisar comprobantes o soportes, completar cierre
  de caja como checklist técnico, validar movimientos en pantallas.
""".strip()


def bloque_instrucciones_informe(
    *,
    informe_codigo: str,
    informe_titulo: str,
    modulo_activo: str,
) -> str:
    codigo = (informe_codigo or "").strip() or "informe"
    titulo = (informe_titulo or "").strip() or "Informe"
    modulo = (modulo_activo or "reportes").strip() or "reportes"
    return (
        "=== INSTRUCCIONES PARA EL MODELO ===\n"
        f"Informe: {titulo} (codigo {codigo}, modulo {modulo}).\n"
        f"{DIRECTRICES_ACCIONES_ESTRATEGICAS}\n"
        "Separa claramente retroalimentacion (analisis) de acciones (estrategia).\n"
        "=== FIN INSTRUCCIONES ==="
    )


def aplicar_directrices_a_datos(
    datos: Dict[str, Any],
    *,
    informe_codigo: str,
    informe_titulo: str,
    modulo_activo: str,
    max_texto_resumen: int = _MAX_TEXTO_RESUMEN,
) -> Tuple[Dict[str, Any], str]:
    """Inyecta directrices en texto_resumen; devuelve copia de datos y bloque raíz."""
    bloque = bloque_instrucciones_informe(
        informe_codigo=informe_codigo,
        informe_titulo=informe_titulo,
        modulo_activo=modulo_activo,
    )
    directrices_raiz = bloque[:_MAX_DIRECTRICES_RAIZ]
    previo = (datos.get("texto_resumen") or "").strip()
    prefijo = f"{bloque}\n\n{_MARCA_DATOS}\n"
    max_previo = max(0, max_texto_resumen - len(prefijo))
    previo_trunc = previo[:max_previo]
    out = dict(datos)
    out["texto_resumen"] = (prefijo + previo_trunc).strip()
    return out, directrices_raiz
