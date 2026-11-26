"""Envía el desprendible de nómina por correo. No adjunta otro documento."""

from __future__ import annotations

import base64
import logging
from typing import TYPE_CHECKING

from django.template.loader import render_to_string
from django.utils import timezone
from weasyprint import HTML

from ewoa.common.services.aws_ses_email_service import (
    AwsSesEmailError,
    enviar_correo_ses,
)
from ewoa.nomina.services.informe_nomina_service import (
    InformeNominaService,
    fecha_texto,
    nombre_archivo,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

logger = logging.getLogger(__name__)


def _pdf(fila: dict) -> bytes:
    html = render_to_string("nomina/desprendible.html", fila)
    return HTML(string=html).write_pdf()


class DesprendibleEmailService:
    @classmethod
    def enviar(
        cls,
        user: "AbstractUser",
        *,
        encabezado_id: int,
        empleado_id: int | None = None,
        reenviar: bool = False,
    ) -> dict:
        InformeNominaService._permiso(user)  # pylint: disable=protected-access
        encabezado = InformeNominaService.encabezado_liquidado(encabezado_id)
        detalles = list(
            InformeNominaService._detalles(  # pylint: disable=protected-access
                encabezado, empleado_id
            )
        )
        periodo = (
            f"{fecha_texto(encabezado.fecha_inicio)} a "
            f"{fecha_texto(encabezado.fecha_fin)}"
        )
        enviados = []
        omitidos = []
        for detalle, contexto in InformeNominaService.contextos(detalles, encabezado):
            resultado = cls._enviar_uno(detalle, contexto, periodo, reenviar=reenviar)
            if resultado["enviado"]:
                enviados.append(resultado["fila"])
            else:
                omitidos.append(resultado["fila"])
        return {"enviados": enviados, "omitidos": omitidos}

    @classmethod
    def _enviar_uno(cls, detalle, contexto, periodo: str, *, reenviar: bool) -> dict:
        empleado = detalle.empleado
        nombre = (empleado.nombre_completo or str(empleado)).strip()
        fila = {
            "empleado": empleado.pk,
            "identificacion": empleado.identificacion,
            "nombre": nombre,
        }
        if detalle.desprendible_enviado_en and not reenviar:
            fila["motivo"] = "ya enviado"
            return {"enviado": False, "fila": fila}
        correo = (empleado.email or "").strip()
        if not correo:
            fila["motivo"] = "sin correo"
            return {"enviado": False, "fila": fila}
        pdf = _pdf(contexto)
        adjunto = {
            "filename": (f"desprendible-{nombre_archivo(empleado.identificacion)}.pdf"),
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(pdf).decode("ascii"),
        }
        asunto = f"Desprendible de nómina {periodo}"
        cuerpo = f"Adjuntamos el desprendible de nómina del período {periodo}."
        try:
            enviar_correo_ses(
                to=correo,
                subject=asunto,
                html=f"<p>{cuerpo}</p>",
                text=cuerpo,
                attachments=[adjunto],
            )
        except AwsSesEmailError:
            logger.exception("No se envió el desprendible")
            fila["motivo"] = "no enviado"
            return {"enviado": False, "fila": fila}
        detalle.desprendible_enviado_en = timezone.now()
        detalle.save(update_fields=["desprendible_enviado_en", "updated_at"])
        return {"enviado": True, "fila": fila}
