"""
Orquestación IA — recibos de caja CxC (líneas fijas desde motor cartera).
"""

# pylint: disable=protected-access,duplicate-code

from __future__ import annotations

import logging
from typing import Any

from ewoa.contabilidad.models.contabilidad_metodo_ia import ContabilidadMetodoIa
from ewoa.contabilidad.services.contabilidad_ia_contexto_cxc import (
    armar_user_prompt_cxc,
    construir_contexto_json_cxc,
    preparar_lineas_fijas_json,
    preparar_paquete_ia_cxc,
    validar_operacion_cxc_ia,
)
from ewoa.contabilidad.services.contabilidad_ia_cuentas_candidatas import (
    listar_cuentas_candidatas,
)
from ewoa.contabilidad.services.contabilidad_ia_mapeo_asiento import mapear_asiento_llm
from ewoa.contabilidad.services.contabilidad_ia_openrouter_client import (
    ContabilidadIaOpenRouterClient,
)
from ewoa.contabilidad.services.contabilidad_ia_validador import (
    ContabilidadIaValidacionError,
    validar_respuesta_ia,
)
from ewoa.cxc.models.recibo import ReciboCaja

logger = logging.getLogger(__name__)


class ContabilidadIaCxcProponerService:
    @classmethod
    def proponer(  # pylint: disable=too-many-locals
        cls,
        recibo: ReciboCaja,
        cfg: ContabilidadMetodoIa,
    ) -> dict[str, Any]:
        admin_cfg = ContabilidadIaOpenRouterClient._config()
        _, operacion = preparar_paquete_ia_cxc(recibo)
        validar_operacion_cxc_ia(operacion)

        lineas_fijas, fijas_json = preparar_lineas_fijas_json(recibo)
        from ewoa.contabilidad.services.contabilidad_ia_contexto_inventario import (
            cargar_cuentas_lineas,
        )

        cuentas_map = cargar_cuentas_lineas(lineas_fijas)
        codigos_fijas = {c.cuenta_contable for c in cuentas_map.values()}
        mapa = list(admin_cfg.get("mapa_contexto") or [])
        top_k = int(admin_cfg.get("top_k_cuentas") or 40)
        candidatas, comodin = listar_cuentas_candidatas(
            operacion=operacion,
            mapa_contexto=mapa,
            top_k=top_k,
            codigos_fijas=codigos_fijas,
        )
        codigos_permitidos = {str(c["codigo"]) for c in candidatas} | codigos_fijas

        contexto = construir_contexto_json_cxc(recibo, operacion)
        system = str((admin_cfg.get("prompt") or {}).get("contenido") or "").strip()
        if not system:
            system = "Eres un asistente contable. Responde solo JSON."

        user_prompt = armar_user_prompt_cxc(
            instrucciones=cfg.instrucciones or "",
            contexto=contexto,
            candidatas=candidatas,
            fijas=fijas_json,
        )
        reintentos = int(admin_cfg.get("reintentos") or 1)
        max_intentos = 1 + max(reintentos, 0)
        ultimo_error = ""
        resultado: dict[str, Any] | None = None
        tokens = {"entrada": 0, "salida": 0}
        iteraciones = 0

        for intento in range(max_intentos):
            iteraciones += 1
            prompt = user_prompt
            if ultimo_error:
                prompt += (
                    "\n\nLa propuesta anterior falló validación: "
                    f"{ultimo_error}. Corrige y responde solo JSON."
                )
            try:
                resultado, tokens = ContabilidadIaOpenRouterClient.completar_json(
                    system_prompt=system,
                    user_prompt=prompt,
                )
                validar_respuesta_ia(
                    resultado=resultado,
                    lineas_fijas=lineas_fijas,
                    codigos_permitidos=codigos_permitidos,
                    solo_lineas_fijas=True,
                )
                break
            except ContabilidadIaValidacionError as exc:
                ultimo_error = "; ".join(exc.mensajes)
                logger.info(
                    "Validación IA cxc recibo=%s intento=%s: %s",
                    recibo.pk,
                    intento + 1,
                    ultimo_error,
                )
                resultado = None
        if resultado is None:
            raise ContabilidadIaValidacionError(
                [ultimo_error or "Sin respuesta válida."]
            )

        mapeado = mapear_asiento_llm(resultado, cfg.umbral)
        mapeado["_tokens_entrada"] = tokens.get("entrada", 0)
        mapeado["_tokens_salida"] = tokens.get("salida", 0)
        mapeado["_iteraciones"] = iteraciones
        mapeado["_lineas_propuesta"] = list(lineas_fijas)
        mapeado["_resultado_raw"] = resultado
        mapeado["_operacion"] = operacion
        mapeado["_comodin"] = comodin
        mapeado["_aplico_cuenta_comodin"] = False
        mapeado["confianza_global"] = resultado.get("confianza_global")
        return mapeado
