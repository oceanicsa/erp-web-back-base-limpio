"""
Mensajes de cola IA orientados al usuario final (qué pasó + cómo corregir).
"""

from __future__ import annotations

from ewoa.contabilidad.services.contabilidad_ia_validador import (
    ContabilidadIaValidacionError,
)

_MAX_LEN = 1400
_SEP_CORREGIR = "\n\nQué puede hacer: "
_SEP_CORREGIR_LEGACY = "\n\nCómo corregir: "

_MODULO_ETIQUETA = {
    "inventario": "inventario",
    "cxc": "cartera (CxC)",
}


def formatear_mensaje_usuario(
    que_paso: str,
    como_corregir: str,
    *,
    referencia: str = "",
) -> str:
    que = que_paso.strip()
    sol = como_corregir.strip()
    if referencia:
        que = f"{referencia.strip()}. {que}"
    texto = f"{que}{_SEP_CORREGIR}{sol}"
    if len(texto) <= _MAX_LEN:
        return texto
    return texto[: _MAX_LEN - 3] + "..."


def referencia_documento_inventario(documento) -> str:
    from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (  # noqa: E501
        etiqueta_documento,
    )

    return etiqueta_documento(documento)


def referencia_recibo_cxc(recibo) -> str:
    from ewoa.contabilidad.services.motor_reglas_contables.mensajes_motor_contable import (  # noqa: E501
        etiqueta_recibo_cxc,
    )

    return etiqueta_recibo_cxc(recibo)


def _solucion_cola_ia(modulo: str) -> str:
    mod = _MODULO_ETIQUETA.get(modulo, modulo)
    return (
        f"Entre a Contabilidad → IA por revisar, abra el documento de {mod} "
        "y confirme o ajuste el asiento. Si no aparece allí, vuelva a intentar "
        "contabilizar el documento o pida apoyo a su contador."
    )


def _solucion_para_detalle_validacion(detalle: str, modulo: str) -> str:
    low = detalle.lower()
    cola = _solucion_cola_ia(modulo)
    reglas: tuple[tuple[tuple[str, ...], str], ...] = (
        (
            ("no devolvió líneas", "contrapartida"),
            (
                "Complete la parametrización contable del documento (productos, "
                "impuestos, formas de pago) y amplíe las instrucciones IA. "
            ),
        ),
        (
            ("no cuadra", "descuadr"),
            (
                "Verifique que el total del documento coincida con formas de pago "
                "e impuestos; luego reintente o contabilice manualmente. "
            ),
        ),
        (
            ("no está en el plan de cuentas permitido",),
            (
                "Use cuentas de detalle activas en el plan de cuentas o pida que "
                "amplíen el mapa de contexto IA (administración SaaS). "
            ),
        ),
        (
            ("inexistente o no detalle",),
            (
                "Cree o active la cuenta en Plan de cuentas (tipo detalle) o "
                "cambie la parametrización que la referencia. "
            ),
        ),
        (
            ("cartera cxc", "líneas ia"),
            (
                "Revise conceptos de cartera, formas de pago del recibo y "
                "parametrización CxC; el asiento debe salir de las reglas de "
                "cartera. "
            ),
        ),
        (
            ("comodín", "comodin"),
            (
                "Configure una cuenta comodín válida en el mapa IA o en método IA "
                "(bajo umbral). "
            ),
        ),
        (
            ("arreglo lineas", "no incluye arreglo"),
            (
                "El servicio de IA respondió en formato incorrecto; reintente más "
                "tarde o contabilice con parametrización. "
            ),
        ),
    )
    for fragmentos, prefijo in reglas:
        if all(frag in low for frag in fragmentos):
            return prefijo + cola
    return cola


def mensaje_desde_validacion_ia(
    exc: ContabilidadIaValidacionError,
    *,
    referencia: str,
    modulo: str,
) -> str:
    partes = [m.strip() for m in (exc.mensajes or []) if m and str(m).strip()]
    detalle = "; ".join(partes) if partes else "La validación contable falló."
    que = (
        "El asistente de contabilidad sugirió cuentas que el sistema no puede "
        f"aceptar tal como vienen: {detalle}"
    )
    sol = _solucion_para_detalle_validacion(detalle, modulo)
    return formatear_mensaje_usuario(que, sol, referencia=referencia)


def mensaje_desde_fallo_propuesta(
    exc: BaseException,
    *,
    referencia: str,
    modulo: str,
) -> str:
    mod = _MODULO_ETIQUETA.get(modulo, modulo)
    detail = str(exc).strip() or type(exc).__name__
    low = detail.lower()
    if "timeout" in low or "timed out" in low:
        causa = "el servicio de IA no respondió a tiempo"
    elif "openrouter" in low or "503" in low or "502" in low:
        causa = "el proveedor de IA no está disponible temporalmente"
    elif "json" in low or "parse" in low:
        causa = "la respuesta del modelo no tiene formato válido"
    else:
        causa = "hubo un inconveniente técnico al consultar el asistente"
    que = (
        f"No se pudo completar la contabilización automática de {mod}: "
        f"{causa}."
    )
    sol = (
        "Espere unos minutos y pulse Reintentar en este evento, o vuelva a "
        "contabilizar el documento desde el módulo habitual. "
        + _solucion_cola_ia(modulo)
    )
    return formatear_mensaje_usuario(que, sol, referencia=referencia)


def mensaje_cupo_agotado(*, referencia: str, modulo: str) -> str:
    mod = _MODULO_ETIQUETA.get(modulo, modulo)
    que = (
        "Su empresa ya usó todas las contabilizaciones automáticas con "
        "asistente previstas para este mes."
    )
    sol = (
        "Puede contabilizar con la parametrización habitual (sin asistente), "
        "esperar al próximo mes o contactar a soporte para ampliar el plan. "
        + _solucion_cola_ia(modulo)
    )
    return formatear_mensaje_usuario(que, sol, referencia=referencia)


def mensaje_umbral_bajo(
    *,
    referencia: str,
    confianza_ratio: float,
    umbral_pct: int,
    observacion_modelo: str | None,
    modulo: str,
) -> str:
    conf_pct = round(confianza_ratio * 100, 1)
    que = (
        "El asistente revisó el documento y preparó un borrador de asiento, "
        f"pero no alcanzó el nivel de seguridad que exige su empresa "
        f"({conf_pct}% de {umbral_pct}% requerido). "
        "Por eso no se guardó el comprobante automáticamente."
    )
    if observacion_modelo and observacion_modelo.strip():
        que += f" Comentario del asistente: {observacion_modelo.strip()}"
    sol = (
        "Revise y confirme el asiento en Contabilidad → IA por revisar. "
        "Si su empresa lo permite, un administrador puede bajar el nivel de "
        "exigencia en Configuración → Método de contabilización. "
        + _solucion_cola_ia(modulo)
    )
    return formatear_mensaje_usuario(que, sol, referencia=referencia)


def mensaje_asiento_descuadrado(*, referencia: str, modulo: str) -> str:
    mod = _MODULO_ETIQUETA.get(modulo, modulo)
    que = (
        f"El borrador del asistente no coincide con el total del documento "
        f"de {mod} (débitos y créditos o valores no cuadran)."
    )
    sol = (
        "Revise totales, impuestos y formas de pago del documento; corríjalo "
        "y vuelva a contabilizar, o registre el asiento manualmente. "
        + _solucion_cola_ia(modulo)
    )
    return formatear_mensaje_usuario(que, sol, referencia=referencia)


def resumen_corto_para_lista(mensaje: str, max_len: int = 220) -> str:
    """
    Primera parte del mensaje (sin bloque de acciones) para tablas.
    """
    texto = (mensaje or "").strip()
    for sep in (_SEP_CORREGIR, _SEP_CORREGIR_LEGACY):
        if sep in texto:
            texto = texto.split(sep, 1)[0].strip()
            break
    if len(texto) <= max_len:
        return texto
    return texto[: max_len - 3] + "..."


def es_fallo_sin_propuesta_automatica(mensaje: str) -> bool:
    low = (mensaje or "").lower()
    return any(
        frag in low
        for frag in (
            "no se pudo completar la contabilización automática",
            "no pudo generar un asiento automático",
            "propuesta del modelo",
            "sin respuesta válida",
            "proveedor de ia no está disponible",
            "no respondió a tiempo",
            "inconveniente técnico al consultar el asistente",
        )
    )


# Compatibilidad con llamadas previas
def mensaje_por_revisar_ia(
    exc: BaseException,
    *,
    modulo: str,
    referencia: str = "",
) -> str:
    if isinstance(exc, ContabilidadIaValidacionError):
        return mensaje_desde_validacion_ia(exc, referencia=referencia, modulo=modulo)
    return mensaje_desde_fallo_propuesta(exc, referencia=referencia, modulo=modulo)
