"""
Lambda que recibe mensajes de la cola SQS de callback de Faclatam y hace POST al ERP
incluyendo el header X-Faclatam-Token para autenticación.

Configuración (variables de entorno en la Lambda):
- ERP_CALLBACK_URL: URL del endpoint de callback del ERP (ej. https://erp.tudominio.com/api/faclatam/callback/)
- FACLATAM_CALLBACK_TOKEN: Token que el ERP espera en el header X-Faclatam-Token

El mensaje SQS puede tener en el body:
- callback_url: (opcional) si viene en el mensaje, se usa en lugar de ERP_CALLBACK_URL
- Resto del body: se reenvía tal cual en el POST al ERP
"""

import json
import logging
import os
import urllib.request
import urllib.error

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def lambda_handler(event, context):
    """
    Invocada por SQS. Por cada mensaje, hace POST al ERP con el body del mensaje
    y el header X-Faclatam-Token.
    """
    callback_url = os.environ.get("ERP_CALLBACK_URL", "").strip()
    token = os.environ.get("FACLATAM_CALLBACK_TOKEN", "").strip()

    if not token:
        logger.error("FACLATAM_CALLBACK_TOKEN no está configurado en la Lambda")
        raise ValueError("FACLATAM_CALLBACK_TOKEN es requerido")

    failures = []
    for record in event.get("Records", []):
        try:
            body_str = record.get("body", "{}")
            body = json.loads(body_str) if isinstance(body_str, str) else body_str

            # URL: la del mensaje si viene, si no la de entorno
            url = (body.get("callback_url") or callback_url)
            if isinstance(url, str):
                url = url.strip()
            if not url:
                logger.error("No hay ERP_CALLBACK_URL ni callback_url en el mensaje")
                failures.append(record["messageId"])
                continue

            # Enviamos el body completo al ERP (sqs_message_id, response, etc.)
            data = json.dumps(body).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "X-Faclatam-Token": token,
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                status = resp.getcode()
                logger.info("POST %s -> %s", url, status)
                if status >= 400:
                    failures.append(record["messageId"])
        except urllib.error.HTTPError as e:
            logger.error("HTTP error al llamar al ERP: %s %s", e.code, e.reason)
            failures.append(record["messageId"])
        except Exception as e:
            logger.exception("Error procesando mensaje: %s", e)
            failures.append(record["messageId"])

    if failures:
        return {"batchItemFailures": [{"itemIdentifier": mid} for mid in failures]}
    return {"statusCode": 200}
