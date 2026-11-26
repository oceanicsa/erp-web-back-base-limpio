"""Renderizado de plantillas de campaña: variables, HTML y texto plano."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, Optional

from django.template.loader import render_to_string

from ewoa.common.services.email_branding import contexto_correo_base
from ewoa.marketing.models.base import TipoCampaniaChoices, TipoDescuentoChoices
from ewoa.marketing.models.plantilla import PlantillaMensajeMarketing
from ewoa.marketing.services.plantilla_color_service import tema_desde_color_primario

PATRON_VARIABLE = re.compile(r"\{\{\s*(\w+)\s*\}\}")

PLANTILLA_HTML_POR_TIPO = {
    TipoCampaniaChoices.CUMPLEANOS: "emails/marketing/cupon_fecha_especial.html",
    TipoCampaniaChoices.FECHA_ESPECIAL: "emails/marketing/cupon_fecha_especial.html",
    TipoCampaniaChoices.INACTIVIDAD: "emails/marketing/cupon_te_extranamos.html",
    TipoCampaniaChoices.VISITAS: "emails/marketing/cupon_visitas.html",
}
PLANTILLA_TEXTO_POR_TIPO = {
    TipoCampaniaChoices.CUMPLEANOS: "emails/marketing/cupon_fecha_especial.txt",
    TipoCampaniaChoices.FECHA_ESPECIAL: "emails/marketing/cupon_fecha_especial.txt",
    TipoCampaniaChoices.INACTIVIDAD: "emails/marketing/cupon_te_extranamos.txt",
    TipoCampaniaChoices.VISITAS: "emails/marketing/cupon_visitas.txt",
}
PLANTILLA_TEXTO = "emails/marketing/cupon_generico.txt"


@dataclass
class MensajeRenderizado:
    asunto: str
    html: str
    texto: str


def formatear_descuento(tipo_descuento: str, valor: Decimal | float | int) -> str:
    """'15%' o '$ 20.000' según el tipo de descuento."""
    numero = Decimal(str(valor or 0))
    if tipo_descuento == TipoDescuentoChoices.PORCENTAJE:
        entero = numero.to_integral_value()
        texto = str(entero) if numero == entero else f"{numero.normalize():f}"
        return f"{texto}%"
    return f"$ {int(numero):,}".replace(",", ".")


def reemplazar_variables(texto: str, valores: Dict[str, str]) -> str:
    """Sustituye {{variable}} por su valor; las desconocidas quedan vacías."""

    def _sustituir(match: re.Match) -> str:
        return str(valores.get(match.group(1), ""))

    return PATRON_VARIABLE.sub(_sustituir, texto or "")


def construir_valores(
    nombre_cliente: str,
    empresa_nombre: str,
    visitas: Optional[int] = None,
    dias_inactividad: Optional[int] = None,
) -> Dict[str, str]:
    return {
        "cliente": nombre_cliente or "",
        "empresa": empresa_nombre or "",
        "visitas": str(visitas) if visitas is not None else "",
        "dias_inactividad": (
            str(dias_inactividad) if dias_inactividad is not None else ""
        ),
    }


def renderizar_mensaje(
    plantilla: PlantillaMensajeMarketing,
    valores: Dict[str, str],
    empresa_nombre: str,
    url_baja: str = "",
    texto_legal_baja: str = "",
    visitas_acumuladas: Optional[int] = None,
    tipo_presentacion: Optional[str] = None,
) -> MensajeRenderizado:
    """Aplica las variables al asunto y cuerpo, y arma el HTML y el texto plano."""
    asunto = reemplazar_variables(plantilla.asunto, valores).strip()
    cuerpo = reemplazar_variables(plantilla.cuerpo, valores)
    parrafos = [p.strip() for p in cuerpo.split("\n\n") if p.strip()]

    contexto = contexto_correo_base()
    contexto.update(tema_desde_color_primario(plantilla.color_primario))
    dias_inactividad_raw = valores.get("dias_inactividad", "")
    dias_inactividad = (
        int(dias_inactividad_raw) if str(dias_inactividad_raw).isdigit() else None
    )
    contexto.update(
        {
            "asunto": asunto,
            "parrafos": parrafos,
            "visitas_acumuladas": visitas_acumuladas,
            "dias_inactividad": dias_inactividad,
            "empresa_nombre": empresa_nombre,
            "url_baja": url_baja,
            "texto_legal_baja": texto_legal_baja,
        }
    )

    tipo_layout = tipo_presentacion or plantilla.tipo_campania
    template_html = PLANTILLA_HTML_POR_TIPO.get(
        tipo_layout, PLANTILLA_HTML_POR_TIPO[TipoCampaniaChoices.FECHA_ESPECIAL]
    )
    template_texto = PLANTILLA_TEXTO_POR_TIPO.get(tipo_layout, PLANTILLA_TEXTO)
    return MensajeRenderizado(
        asunto=asunto,
        html=render_to_string(template_html, contexto),
        texto=render_to_string(template_texto, contexto),
    )
