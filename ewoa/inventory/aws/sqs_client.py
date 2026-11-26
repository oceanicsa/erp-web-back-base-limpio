"""Cliente SQS para Faclatam: el ERP solo envía mensajes a la cola de peticiones.

El consumidor de la cola es la Lambda (faclatam-request-processor), no el ERP.
"""
from django.utils.translation import gettext as _

import json
import logging
from typing import Dict, Optional

import boto3
from botocore.exceptions import ClientError
from django.conf import settings

logger = logging.getLogger(__name__)


class SQSClient:
    """Cliente para enviar mensajes a la cola SQS de peticiones Faclatam."""

    def __init__(self):
        """Inicializa el cliente SQS."""
        self.region_name = getattr(settings, "FACLATAM_SQS_REGION", "us-east-2")
        self.access_key_id = getattr(settings, "AWS_ACCESS_KEY_ID", None)
        self.secret_access_key = getattr(settings, "AWS_SECRET_ACCESS_KEY", None)

        if self.access_key_id and self.secret_access_key:
            self.sqs = boto3.client(
                "sqs",
                region_name=self.region_name,
                aws_access_key_id=self.access_key_id,
                aws_secret_access_key=self.secret_access_key,
            )
        else:
            self.sqs = boto3.client("sqs", region_name=self.region_name)

        self.request_queue_url = getattr(
            settings, "FACLATAM_SQS_REQUEST_QUEUE_URL", None
        )
        if not self.request_queue_url:
            raise ValueError(_("FACLATAM_SQS_REQUEST_QUEUE_URL no está configurado"))

    def enviar_mensaje(
        self,
        mensaje: Dict,
        queue_url: Optional[str] = None,
        delay_seconds: int = 0,
    ) -> Dict:
        """
        Envía un mensaje a la cola de peticiones Faclatam (consumida por la Lambda).

        Args:
            mensaje: Diccionario con peticion_id, documento_id, payload, callback_url, endpoint, etc.
            queue_url: Opcional; por defecto usa FACLATAM_SQS_REQUEST_QUEUE_URL.
            delay_seconds: Segundos de retraso (0-900).

        Returns:
            Dict con MessageId y metadatos de SQS.
        """
        url = queue_url or self.request_queue_url
        try:
            response = self.sqs.send_message(
                QueueUrl=url,
                MessageBody=json.dumps(mensaje),
                DelaySeconds=delay_seconds,
            )
            logger.info(
                "Mensaje enviado a SQS: %s - Queue: %s",
                response.get("MessageId"),
                url,
            )
            return response
        except ClientError as e:
            logger.error("Error al enviar mensaje a SQS: %s", str(e))
            raise
