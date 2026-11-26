"""
Orquestación: contexto, OpenRouter, validación y líneas de asiento IA.
"""

# pylint: disable=protected-access

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.errors.errores_contabilizar_documento import (
    ContabilizarDocumentoReglaError,
)
from ewoa.contabilidad.models.contabilidad_metodo_ia import (
    ContabilidadMetodoIa,
    RespaldoBajoUmbralChoices,
)
from ewoa.contabilidad.models.documento_ct_item import DebitoCreditoChoices
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.services.contabilidad_ia_contexto_inventario import (
    cargar_cuentas_lineas,
    construir_contexto_json,
    generar_lineas_fijas,
    lineas_fijas_a_json,
    preparar_paquete_ia,
    serializar_bloque,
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
    _sumar_naturaleza,
    validar_respuesta_ia,
)
from ewoa.contabilidad.services.motor_reglas_contables.forma_pago_reglas_v1 import (
    LineaAsientoPropuesta,
)
from ewoa.contabilidad.utils.montos_contables import normalizar_monto_contable
from ewoa.inventory.models.documentos import Documento

logger = logging.getLogger(__name__)


class ContabilidadIaInventarioProponerService:
    @classmethod
    def proponer(  # pylint: disable=too-many-locals,too-many-statements
        cls,
        documento: Documento,
        cfg: ContabilidadMetodoIa,
    ) -> dict[str, Any]:
        admin_cfg = ContabilidadIaOpenRouterClient._config()
        ctx, operacion = preparar_paquete_ia(documento)
        if operacion == "otro":
            raise ContabilizarDocumentoReglaError(
                "CTBIA_012",
                "Tipo de documento no soportado para contabilización IA.",
            )

        lineas_fijas = generar_lineas_fijas(documento, ctx)
        cuentas_fijas = cargar_cuentas_lineas(lineas_fijas)
        codigos_fijas = {c.cuenta_contable for c in cuentas_fijas.values()}
        mapa = list(admin_cfg.get("mapa_contexto") or [])
        top_k = int(admin_cfg.get("top_k_cuentas") or 40)
        candidatas, comodin = listar_cuentas_candidatas(
            operacion=operacion,
            mapa_contexto=mapa,
            top_k=top_k,
            codigos_fijas=codigos_fijas,
        )
        codigos_permitidos = {str(c["codigo"]) for c in candidatas} | codigos_fijas
        if comodin:
            codigos_permitidos.add(comodin)
            if not PlanDeCuentas.objects.filter(
                cuenta_contable=comodin,
                tipo_cuenta=TipoCuentaChoices.DETALLE,
            ).exists():
                raise ContabilidadIaValidacionError(
                    [
                        f"La cuenta comodín {comodin} del mapa IA no existe en el "
                        "PUC como detalle. Créela en Plan de cuentas o cambie el "
                        "mapa en admin SaaS."
                    ]
                )

        contexto = construir_contexto_json(documento, ctx, operacion)
        fijas_json = lineas_fijas_a_json(lineas_fijas, cuentas_fijas)
        system = str((admin_cfg.get("prompt") or {}).get("contenido") or "").strip()
        if not system:
            system = "Eres un asistente contable. Responde solo JSON."

        user_prompt = cls._armar_user_prompt(
            instrucciones=cfg.instrucciones or "",
            contexto=contexto,
            candidatas=candidatas,
            fijas=fijas_json,
            lineas_fijas=lineas_fijas,
        )
        reintentos = int(admin_cfg.get("reintentos") or 1)
        max_intentos = 1 + max(reintentos, 0)
        ultimo_error = ""
        cuadre_comodin_automatico = False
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
                )
                break
            except ContabilidadIaValidacionError as exc:
                ultimo_error = "; ".join(exc.mensajes)
                logger.info(
                    "Validación IA doc=%s intento=%s: %s",
                    documento.pk,
                    intento + 1,
                    ultimo_error,
                )
                resultado = None
        if resultado is None:
            deb_f, cred_f = _sumar_naturaleza(lineas_fijas)
            resultado = cls._propuesta_cuadre_comodin(
                deb_f - cred_f,
                comodin=comodin,
                codigos_permitidos=codigos_permitidos,
            )
            if resultado is not None:
                validar_respuesta_ia(
                    resultado=resultado,
                    lineas_fijas=lineas_fijas,
                    codigos_permitidos=codigos_permitidos,
                )
                cuadre_comodin_automatico = True
                logger.info(
                    "IA inventario doc=%s cuadre comodín %s",
                    documento.pk,
                    comodin,
                )
        if resultado is None:
            raise ContabilidadIaValidacionError(
                [ultimo_error or "Sin respuesta válida."]
            )

        lineas_ia = cls._lineas_ia_desde_resultado(
            resultado,
            documento=documento,
            comodin=comodin,
            cfg=cfg,
        )
        lineas_totales = list(lineas_fijas) + lineas_ia
        lineas_totales, cuadre_comodin_automatico = cls._cuadrar_residual_si_aplica(
            lineas_totales,
            cuadre_comodin_automatico=cuadre_comodin_automatico,
            comodin=comodin,
            codigos_permitidos=codigos_permitidos,
            documento=documento,
            cfg=cfg,
        )
        umbral_ratio = cfg.umbral / 100.0
        conf_raw = resultado.get("confianza_global")
        try:
            conf_propuesta = float(conf_raw) if conf_raw is not None else 0.0
        except (TypeError, ValueError):
            conf_propuesta = 0.0
        aplico_comodin = cuadre_comodin_automatico or (
            cfg.bajo_umbral == RespaldoBajoUmbralChoices.CUENTA_COMODIN
            and conf_propuesta < umbral_ratio
            and bool(comodin)
        )
        mapeado = mapear_asiento_llm(resultado, cfg.umbral)
        mapeado["_tokens_entrada"] = tokens.get("entrada", 0)
        mapeado["_tokens_salida"] = tokens.get("salida", 0)
        mapeado["_iteraciones"] = iteraciones
        mapeado["_lineas_propuesta"] = lineas_totales
        mapeado["_resultado_raw"] = resultado
        mapeado["_operacion"] = operacion
        mapeado["_comodin"] = comodin
        mapeado["_aplico_cuenta_comodin"] = aplico_comodin
        mapeado["confianza_global"] = resultado.get("confianza_global")
        return mapeado

    @staticmethod
    def _diff_debitos_creditos(lineas: list[LineaAsientoPropuesta]) -> Decimal:
        deb = cred = Decimal("0")
        for ln in lineas:
            if ln.debito_credito == DebitoCreditoChoices.DEBITO:
                deb += ln.valor_movimiento
            else:
                cred += ln.valor_movimiento
        return deb - cred

    @classmethod
    def _cuadrar_residual_si_aplica(
        cls,
        lineas_totales: list[LineaAsientoPropuesta],
        *,
        cuadre_comodin_automatico: bool,
        comodin: str,
        codigos_permitidos: set[str],
        documento: Documento,
        cfg: ContabilidadMetodoIa,
    ) -> tuple[list[LineaAsientoPropuesta], bool]:
        from ewoa.contabilidad.services.motor_reglas_contables.inventario_v1 import (
            MotorReglasInventarioV1,
        )

        diff = cls._diff_debitos_creditos(lineas_totales)
        if abs(diff) <= Decimal("0.01"):
            return lineas_totales, cuadre_comodin_automatico

        ajuste = cls._propuesta_cuadre_comodin(
            diff,
            comodin=comodin,
            codigos_permitidos=codigos_permitidos,
        )
        if ajuste is None:
            try:
                MotorReglasInventarioV1._validar_cuadrado(lineas_totales, documento)
            except ContabilizarDocumentoReglaError as exc:
                raise ContabilidadIaValidacionError([exc.message]) from exc
            return lineas_totales, cuadre_comodin_automatico

        extra = cls._lineas_ia_desde_resultado(
            ajuste,
            documento=documento,
            comodin=comodin,
            cfg=cfg,
        )
        if not extra:
            raise ContabilidadIaValidacionError(
                ["No se pudo cuadrar el asiento con cuenta comodín."]
            )
        nuevas = list(lineas_totales) + extra
        MotorReglasInventarioV1._validar_cuadrado(nuevas, documento)
        logger.info(
            "IA inventario doc=%s ajuste residual comodín %s diff=%s",
            documento.pk,
            comodin,
            diff,
        )
        return nuevas, True

    @staticmethod
    def _propuesta_cuadre_comodin(
        diff: Decimal,
        *,
        comodin: str,
        codigos_permitidos: set[str],
    ) -> dict[str, Any] | None:
        if not comodin or comodin not in codigos_permitidos:
            return None
        valor = normalizar_monto_contable(abs(diff))
        if valor <= Decimal("0.01"):
            return None
        naturaleza = "C" if diff > 0 else "D"
        return {
            "lineas": [
                {
                    "origen": "ia",
                    "cuenta": comodin,
                    "naturaleza": naturaleza,
                    "valor": str(valor),
                }
            ],
            "confianza_global": 0.91,
            "pregunta_al_contador": (
                "Cuadre automático con cuenta comodín tras fallos del modelo."
            ),
        }

    @staticmethod
    def _armar_user_prompt(
        *,
        instrucciones: str,
        contexto: dict[str, Any],
        candidatas: list[dict[str, Any]],
        fijas: list[dict[str, Any]],
        lineas_fijas: list[LineaAsientoPropuesta],
    ) -> str:
        deb_f, cred_f = _sumar_naturaleza(lineas_fijas)
        diff = deb_f - cred_f
        if diff > 0:
            cuadre = (
                f"Saldo pendiente: faltan CRÉDITOS por {int(diff)} pesos "
                f"(débitos fijos {int(deb_f)} − créditos fijos {int(cred_f)})."
            )
        elif diff < 0:
            cuadre = (
                f"Saldo pendiente: faltan DÉBITOS por {int(abs(diff))} pesos "
                f"(débitos fijos {int(deb_f)} − créditos fijos {int(cred_f)})."
            )
        else:
            cuadre = (
                "Las líneas fijas ya cuadran; no agregues líneas IA salvo "
                "ajuste mínimo."
            )
        return (
            f"<instrucciones_empresa>\n{instrucciones}\n</instrucciones_empresa>\n\n"
            f"<contexto>\n{serializar_bloque(contexto)}\n</contexto>\n\n"
            f"<cuentas_candidatas>\n{serializar_bloque(candidatas)}"
            "\n</cuentas_candidatas>\n\n"
            f"<lineas_fijas>\n{serializar_bloque(fijas)}\n</lineas_fijas>\n\n"
            f"<cuadre_pendiente>\n{cuadre}\n</cuadre_pendiente>\n\n"
            "<ejemplos_memoria>\n[]\n</ejemplos_memoria>\n\n"
            "Propón solo las líneas de contrapartida (origen ia) que faltan; "
            "no repitas las líneas fijas. El asiento total debe cuadrar "
            "(tolerancia 1 peso). Responde en el formato JSON acordado."
        )

    @classmethod
    def _lineas_ia_desde_resultado(  # pylint: disable=too-many-locals
        cls,
        resultado: dict[str, Any],
        *,
        documento: Documento,
        comodin: str,
        cfg: ContabilidadMetodoIa,
    ) -> list[LineaAsientoPropuesta]:
        umbral_ratio = cfg.umbral / 100.0
        conf_global = resultado.get("confianza_global")
        try:
            conf_f = float(conf_global) if conf_global is not None else 0.0
        except (TypeError, ValueError):
            conf_f = 0.0
        aplicar_comodin = (
            cfg.bajo_umbral == RespaldoBajoUmbralChoices.CUENTA_COMODIN
            and conf_f < umbral_ratio
            and comodin
        )
        lineas: list[LineaAsientoPropuesta] = []
        for item in resultado.get("lineas") or []:
            if not isinstance(item, dict):
                continue
            origen = str(item.get("origen") or "ia").lower()
            if origen in {"linea_fija", "forma_pago", "motor_fiscal", "regla_impuesto"}:
                continue
            cuenta_codigo = str(item.get("cuenta") or "").strip()
            if aplicar_comodin:
                cuenta_codigo = comodin
            cuenta = PlanDeCuentas.objects.filter(
                cuenta_contable=cuenta_codigo,
                tipo_cuenta=TipoCuentaChoices.DETALLE,
            ).first()
            if cuenta is None:
                continue
            nat = str(item.get("naturaleza") or "D").upper()
            dc = (
                DebitoCreditoChoices.DEBITO
                if nat == "D"
                else DebitoCreditoChoices.CREDITO
            )
            valor = normalizar_monto_contable(item.get("valor") or 0)
            tercero_id = cls._resolver_tercero_id(item.get("tercero"), documento)
            cc_id = cls._resolver_centro_costo_id(item.get("centro_costo"), documento)
            lineas.append(
                LineaAsientoPropuesta(
                    cuenta_contable_id=cuenta.pk,
                    valor_movimiento=valor,
                    debito_credito=dc,
                    tercero_id=tercero_id,
                    centro_costo_id=cc_id,
                    regla_motor={"capa": "ia", "razon": str(item.get("razon") or "")},
                )
            )
        return lineas

    @staticmethod
    def _resolver_tercero_id(raw, documento: Documento) -> int | None:
        if not raw:
            return documento.tercero_id
        nit = str(raw).strip()
        if not nit:
            return documento.tercero_id
        tercero = Tercero.objects.filter(nit=nit).first()
        return tercero.pk if tercero else documento.tercero_id

    @staticmethod
    def _resolver_centro_costo_id(raw, documento: Documento) -> int | None:
        if raw in (None, ""):
            return None
        texto = str(raw).strip()
        if texto.isdigit():
            return int(texto)
        cc = CentroDeCosto.objects.filter(descripcion=texto).first()
        return cc.pk if cc else None
