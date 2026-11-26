"""
Ejecutar en el servidor (Ohio):
  docker exec -i ewoa_testing2_django python manage_prod.py shell < /tmp/benchmark_soporte_ia_e2e.py

Benchmark E2E sin consumir cupo ni persistir mensajes.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from ewoa.core.services.admin_api_soporte_ia_client import get_soporte_ia_config
from ewoa.soporte_ia.services.chat_service import _formatear_articulo
from ewoa.soporte_ia.services.help_corpus_service import (
    listar_articulos,
    recuperar_top_k,
)
from ewoa.soporte_ia.services.openrouter_client import completar_json
from ewoa.soporte_ia.services.rutas_catalogo import (
    asegurar_accion_navegacion,
    cargar_catalogo,
    filtrar_acciones_validas,
    resolver_route_key_desde_fuentes,
)

BENCHMARK = Path("/app/ewoa/soporte_ia/data/benchmark_preguntas.json")
OUT = Path("/tmp/soporte_ia_benchmark_e2e_report.json")

MALAS_FRASES = (
    "no incluye los pasos",
    "documentación proporcionada no",
    "no está en la documentación",
    "contacte al soporte",
    "contacta al soporte",
)


def _analizar_mensaje(texto: str) -> dict:
    t = texto.lower()
    return {
        "tiene_ruta": bool(
            re.search(r"\*\*ruta:\*\*|men[uú].*→|→", texto, re.I)
        ),
        "tiene_pasos": bool(re.search(r"(^|\n)\s*\d+\.\s", texto)),
        "frase_evitar": next((f for f in MALAS_FRASES if f in t), None),
        "longitud": len(texto),
    }


def _ejecutar_pregunta(pregunta: str, cfg: dict, articulos: list) -> dict:
    base_help = str(cfg.get("help_api_base_url") or "")
    top_k = int(cfg.get("articulos_top_k") or 6)
    relevantes = recuperar_top_k(
        pregunta,
        articulos,
        top_k,
        help_api_base_url=base_help,
    )
    bloques = [_formatear_articulo(a) for a in relevantes]
    catalogo = cargar_catalogo()
    route_keys = ", ".join(sorted(catalogo.keys()))
    prompt_sys = (cfg.get("prompt") or {}).get("contenido") or ""
    user_payload = {
        "pregunta": pregunta,
        "documentacion": "\n\n".join(bloques),
        "route_keys_validos": route_keys,
    }
    user_prompt = json.dumps(user_payload, ensure_ascii=False)
    parsed, tokens = completar_json(
        cfg,
        system_prompt=prompt_sys,
        user_prompt=user_prompt,
    )
    mensaje = str(parsed.get("message") or "").strip()
    sources = parsed.get("sources") if isinstance(parsed.get("sources"), list) else []
    rk = resolver_route_key_desde_fuentes(
        relevantes,
        sources,
        pregunta=pregunta,
    )
    acciones_raw = parsed.get("actions")
    if not isinstance(acciones_raw, list):
        acciones_raw = []
    acciones = filtrar_acciones_validas(
        asegurar_accion_navegacion(acciones_raw, rk),
    )
    return {
        "retrieved_slugs": [a.get("slug") for a in relevantes],
        "mensaje": mensaje,
        "analisis": _analizar_mensaje(mensaje),
        "acciones": [a.get("route_key") for a in acciones],
        "sources": sources,
        "tokens": tokens,
        "error": None,
    }


def main() -> None:
    cfg = get_soporte_ia_config()
    if not cfg:
        raise SystemExit("Sin config soporte IA desde admin")
    articulos = listar_articulos(
        str(cfg.get("help_api_base_url") or ""),
        int(cfg.get("corpus_cache_segundos") or 900),
    )
    casos = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    resultados: list[dict] = []
    t0 = time.time()
    for i, caso in enumerate(casos, 1):
        pregunta = caso["pregunta"]
        fila = {
            "id": caso.get("id"),
            "pregunta": pregunta,
            "expected_slugs": caso.get("expected_slugs") or [],
            "expected_route_key": caso.get("expected_route_key"),
        }
        try:
            ej = _ejecutar_pregunta(pregunta, cfg, articulos)
            fila.update(ej)
            exp = set(fila["expected_slugs"])
            got = set(fila.get("retrieved_slugs") or [])
            fila["retrieval_ok"] = bool(not exp or (got & exp))
            exp_rk = fila.get("expected_route_key")
            acciones = fila.get("acciones") or []
            fila["route_ok"] = (not exp_rk) or (exp_rk in acciones)
        except Exception as exc:  # noqa: BLE001
            fila["error"] = str(exc)
            fila["retrieval_ok"] = False
            fila["route_ok"] = False
        resultados.append(fila)
        if i % 10 == 0:
            print(f"... {i}/{len(casos)}", flush=True)
        time.sleep(0.35)

    retrieval_ok = sum(1 for r in resultados if r.get("retrieval_ok"))
    route_ok = sum(1 for r in resultados if r.get("route_ok"))
    con_ruta = sum(1 for r in resultados if (r.get("analisis") or {}).get("tiene_ruta"))
    con_pasos = sum(1 for r in resultados if (r.get("analisis") or {}).get("tiene_pasos"))
    malas = [r for r in resultados if (r.get("analisis") or {}).get("frase_evitar")]
    errores = [r for r in resultados if r.get("error")]

    resumen = {
        "total": len(resultados),
        "duracion_seg": round(time.time() - t0, 1),
        "articulos_corpus": len(articulos),
        "retrieval_ok": retrieval_ok,
        "route_ok": route_ok,
        "mensaje_con_ruta": con_ruta,
        "mensaje_con_pasos": con_pasos,
        "frase_evitar_count": len(malas),
        "errores_count": len(errores),
        "help_api": cfg.get("help_api_base_url"),
        "modelo": cfg.get("modelo"),
    }
    reporte = {"resumen": resumen, "malas_frases": malas, "errores": errores, "detalle": resultados}
    OUT.write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    print(f"Reporte: {OUT}")


main()
