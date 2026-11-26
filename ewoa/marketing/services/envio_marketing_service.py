"""
Envío de un correo de campaña.

Cada envío queda registrado en EnvioMarketing antes de salir, con la llave
(regla, tercero, periodo) como candado de idempotencia: si el job se repite, el
IntegrityError evita el segundo correo.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlencode

from django.conf import settings
from django.db import IntegrityError, transaction

from ewoa.common.services.aws_ses_email_service import (
    AwsSesEmailError,
    enviar_correo_ses,
)
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.models.opt_out import OptOutMarketing
from ewoa.marketing.models.regla import ReglaCampania
from ewoa.marketing.services.evento_campania_service import registrar_envio
from ewoa.marketing.services.marketing_config_service import obtener_texto_legal_baja
from ewoa.marketing.services.plantilla_render_service import (
    construir_valores,
    renderizar_mensaje,
)
from ewoa.marketing.services.tracking_email_service import (
    generar_token_seguimiento,
    inyectar_seguimiento_html,
)

logger = logging.getLogger(__name__)


@dataclass
class ResultadoEnvio:
    enviado: bool
    motivo: str = ""
    envio: Optional[EnvioMarketing] = None


def _url_baja(email: str, empresa_id: Optional[int]) -> str:
    """URL pública de baja firmada; vacía si no hay dominio configurado."""
    base = (getattr(settings, "ERP_PUBLIC_API_URL", "") or "").strip().rstrip("/")
    if not base or not empresa_id:
        return ""
    from ewoa.marketing.services.public_token_service import firmar_enlace_baja

    correo = (email or "").strip().lower()
    token = firmar_enlace_baja(correo, empresa_id)
    params = {
        "email": correo,
        "empresa": str(empresa_id),
        "token": token,
    }
    return f"{base}/api/marketing/public/baja/?{urlencode(params)}"


def esta_dado_de_baja(email: str) -> bool:
    return OptOutMarketing.objects.filter(email__iexact=(email or "").strip()).exists()


def enviar_correo_campania(
    regla: ReglaCampania,
    tercero,
    email: str,
    periodo_clave: str,
    cupon: Optional[Cupon] = None,
    empresa_nombre: str = "",
    empresa_id: Optional[int] = None,
    visitas: Optional[int] = None,
    dias_inactividad: Optional[int] = None,
    configuracion: Optional[ConfiguracionMarketing] = None,
    es_excedente: bool = False,
) -> ResultadoEnvio:
    """
    Renderiza y envía el correo. No lanza excepciones de red: el fallo queda
    guardado en el registro de envío para que el motor pueda continuar.
    """
    destino = (email or "").strip()
    if not destino:
        return ResultadoEnvio(enviado=False, motivo="sin_email")
    if esta_dado_de_baja(destino):
        return ResultadoEnvio(enviado=False, motivo="opt_out")

    config = configuracion or ConfiguracionMarketing.obtener()
    if regla.canal != "EMAIL":
        return ResultadoEnvio(enviado=False, motivo="canal_no_soportado")

    valores = construir_valores(
        nombre_cliente=getattr(tercero, "nombre_persona_o_empresa", str(tercero)),
        empresa_nombre=empresa_nombre,
        visitas=visitas,
        dias_inactividad=dias_inactividad,
    )
    mensaje = renderizar_mensaje(
        plantilla=regla.plantilla,
        valores=valores,
        empresa_nombre=empresa_nombre,
        url_baja=_url_baja(destino, empresa_id),
        texto_legal_baja=obtener_texto_legal_baja(),
        visitas_acumuladas=visitas,
        tipo_presentacion=regla.tipo,
    )

    html_final = mensaje.html
    token = generar_token_seguimiento()

    periodo_filtro = {
        "regla": regla,
        "tercero": tercero,
        "periodo_clave": periodo_clave,
    }

    if EnvioMarketing.objects.filter(**periodo_filtro, exito=True).exists():
        return ResultadoEnvio(enviado=False, motivo="ya_enviado")

    try:
        with transaction.atomic():
            EnvioMarketing.objects.filter(**periodo_filtro, exito=False).delete()
            envio = EnvioMarketing.objects.create(
                tercero=tercero,
                regla=regla,
                cupon=cupon,
                email=destino,
                asunto=mensaje.asunto,
                periodo_clave=periodo_clave,
                exito=False,
                es_excedente=es_excedente,
                token_seguimiento=token,
            )
    except IntegrityError:
        if EnvioMarketing.objects.filter(**periodo_filtro, exito=True).exists():
            return ResultadoEnvio(enviado=False, motivo="ya_enviado")
        logger.warning(
            "Conflicto al reservar envío regla=%s tercero=%s periodo=%s",
            regla.id,
            tercero.id,
            periodo_clave,
        )
        return ResultadoEnvio(enviado=False, motivo="error_reserva")

    html_final = inyectar_seguimiento_html(html_final, envio, empresa_id=empresa_id)

    try:
        message_id = enviar_correo_ses(
            to=destino,
            subject=mensaje.asunto,
            html=html_final,
            text=mensaje.texto,
            from_email=config.remitente_email or None,
            from_name=config.remitente_nombre or empresa_nombre or None,
        )
    except (AwsSesEmailError, Exception) as exc:  # noqa: BLE001
        envio.error = str(exc)[:2000]
        envio.save(update_fields=["error", "updated_at"])
        logger.warning("Fallo envío de campaña a %s: %s", destino, exc)
        return ResultadoEnvio(enviado=False, motivo="error_envio", envio=envio)

    envio.exito = True
    envio.message_id = (message_id or "")[:255]
    envio.save(update_fields=["exito", "message_id", "updated_at"])
    registrar_envio(envio)
    return ResultadoEnvio(enviado=True, envio=envio)


def enviar_correo_programa_visita(
    programa,
    tercero,
    email: str,
    cupon: Cupon,
    visitas: int,
    empresa_nombre: str = "",
    empresa_id: Optional[int] = None,
    configuracion: Optional[ConfiguracionMarketing] = None,
) -> ResultadoEnvio:
    """Envía el correo al completar un programa de visitas (sin registro de campaña)."""
    destino = (email or "").strip()
    if not destino:
        return ResultadoEnvio(enviado=False, motivo="sin_email")
    if esta_dado_de_baja(destino):
        return ResultadoEnvio(enviado=False, motivo="opt_out")
    if not programa.plantilla_id:
        return ResultadoEnvio(enviado=False, motivo="sin_plantilla")

    config = configuracion or ConfiguracionMarketing.obtener()
    plantilla = programa.plantilla

    valores = construir_valores(
        nombre_cliente=getattr(tercero, "nombre_persona_o_empresa", str(tercero)),
        empresa_nombre=empresa_nombre,
        visitas=visitas,
    )
    mensaje = renderizar_mensaje(
        plantilla=plantilla,
        valores=valores,
        empresa_nombre=empresa_nombre,
        url_baja=_url_baja(destino, empresa_id),
        texto_legal_baja=obtener_texto_legal_baja(),
        visitas_acumuladas=visitas,
    )

    try:
        enviar_correo_ses(
            to=destino,
            subject=mensaje.asunto,
            html=mensaje.html,
            text=mensaje.texto,
            from_email=config.remitente_email or None,
            from_name=config.remitente_nombre or empresa_nombre or None,
        )
    except (AwsSesEmailError, Exception) as exc:  # noqa: BLE001
        logger.warning("Fallo envío programa visitas a %s: %s", destino, exc)
        return ResultadoEnvio(enviado=False, motivo="error_envio")

    return ResultadoEnvio(enviado=True)
