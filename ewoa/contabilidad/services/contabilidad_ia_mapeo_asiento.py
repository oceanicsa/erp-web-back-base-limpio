"""
Mapeo de JSON LLM a respuesta API contabilización IA.
"""

from __future__ import annotations

from typing import Any


def mapear_asiento_llm(resultado: dict[str, Any], umbral: int) -> dict[str, Any]:
    confianza = resultado.get("confianza_global")
    try:
        conf_f = float(confianza) if confianza is not None else None
    except (TypeError, ValueError):
        conf_f = None
    lineas_raw = resultado.get("lineas") or []
    lineas = []
    for item in lineas_raw:
        if not isinstance(item, dict):
            continue
        origen_raw = str(item.get("origen") or "ia").lower()
        if origen_raw in {
            "linea_fija",
            "forma_pago",
            "motor_fiscal",
            "regla_impuesto",
        }:
            origen_api = "linea_fija"
        else:
            origen_api = "ia"
        detalle = str(item.get("razon") or item.get("concepto") or origen_raw)
        lineas.append(
            {
                "cuenta": str(item.get("cuenta") or ""),
                "naturaleza": item.get("naturaleza") or "D",
                "valor": float(item.get("valor") or 0),
                "origen": origen_api,
                "origen_detalle": detalle,
                "confianza": item.get("confianza"),
                "razon": str(item.get("razon") or ""),
                "centro_costo": item.get("centro_costo"),
            }
        )
    estado = "por_revisar"
    if conf_f is not None and conf_f >= (umbral / 100.0):
        estado = "contabilizado"
    elif conf_f is not None and conf_f < 0.5:
        estado = "descuadrado"
    return {
        "estado": estado,
        "confianza_global": conf_f,
        "pregunta_al_contador": resultado.get("pregunta_al_contador"),
        "alertas": list(resultado.get("alertas") or []),
        "prompt_version": str(resultado.get("_meta_prompt_version") or ""),
        "modelo": str(resultado.get("_meta_modelo") or ""),
        "lineas": lineas,
    }
