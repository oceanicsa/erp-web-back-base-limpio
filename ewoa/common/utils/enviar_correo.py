import logging
from typing import List, Optional

from ewoa.common.services.correo_transaccional import enviar_correo_transaccional

logger = logging.getLogger(__name__)


def enviar_correo(
    destinatarios: List[str],
    asunto: str,
    cuerpo: str,
    pdf_bytes: Optional[bytes] = None,
    nombre_archivo: Optional[str] = None,
) -> dict:
    """
    Envía correo transaccional HTML/texto vía AWS SES.

    Mantiene la firma histórica para compatibilidad con llamadas existentes.
    """
    return enviar_correo_transaccional(
        destinatarios=destinatarios,
        asunto=asunto,
        cuerpo=cuerpo,
        pdf_bytes=pdf_bytes,
        nombre_archivo=nombre_archivo,
    )


class EnvioCorreo:

    @staticmethod
    def enviar_correo_servidor_oceanic(
        correos: List[str],
        asunto: str,
        mensaje: str,
        pdf_bytes: Optional[bytes] = None,
        nombre_archivo: Optional[str] = None,
        tercero_nombre: Optional[str] = None,
        empresa_correo: Optional[str] = None,
    ):
        """
        Envía correo vía AWS SES con plantilla HTML.

        Args opcionales tercero_nombre/empresa_correo activan plantilla de documento adjunto.
        """
        try:
            return enviar_correo_transaccional(
                destinatarios=correos,
                asunto=asunto,
                cuerpo=mensaje,
                pdf_bytes=pdf_bytes,
                nombre_archivo=nombre_archivo,
                tercero_nombre=tercero_nombre,
                empresa_correo=empresa_correo,
                usar_plantilla_documento=bool(tercero_nombre or empresa_correo),
            )
        except Exception as exc:
            logger.exception("Error al enviar correo a %s", correos)
            from ewoa.common.services.email_user_errors import (
                MENSAJE_ENVIO_CORREO_USUARIO,
            )

            raise Exception(MENSAJE_ENVIO_CORREO_USUARIO) from exc
