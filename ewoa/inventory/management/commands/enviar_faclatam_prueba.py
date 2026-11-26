"""
Encola una petición Faclatam para un documento (prueba de colas).

Uso (con el documento_id que creaste):
  python manage.py enviar_faclatam_prueba <documento_id>
  python manage.py enviar_faclatam_prueba 123
"""

from django.core.management.base import BaseCommand

from ewoa.inventory.errors.errores_faclatam import (
    FaclatamDocumentoNotFoundError,
    FaclatamError,
    FaclatamValidationError,
)
from ewoa.inventory.services.faclatam_service import FaclatamService


class Command(BaseCommand):
    help = (
        "Encola una petición Faclatam para el documento_id indicado (prueba de colas)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "documento_id",
            type=int,
            help="ID del documento a enviar a la cola Faclatam.",
        )
        parser.add_argument(
            "--payload",
            type=str,
            default=None,
            help='Payload JSON opcional. Por defecto: {"documento_id": <id>}.',
        )

    def handle(self, *args, **options):
        documento_id = options["documento_id"]
        payload_str = options["payload"]

        if payload_str:
            import json

            try:
                payload = json.loads(payload_str)
            except json.JSONDecodeError as e:
                self.stdout.write(self.style.ERROR(f"Payload JSON inválido: {e}"))
                return
        else:
            payload = {"documento_id": documento_id}

        try:
            service = FaclatamService()
            result = service.enviar_peticion(
                documento_id=documento_id, payload=payload, user=None
            )
            self.stdout.write(
                self.style.SUCCESS("Petición encolada en SQS correctamente.")
            )
            self.stdout.write(f"  peticion_id: {result['id']}")
            self.stdout.write(f"  documento_id: {result['documento_id']}")
            self.stdout.write(f"  estado: {result['estado']}")
            self.stdout.write(
                f"  sqs_message_id: {result.get('sqs_message_id', 'N/A')}"
            )
            self.stdout.write("")
            self.stdout.write(
                "La Lambda (faclatam-request-processor) consume la cola, llama a Faclatam y notifica al ERP por callback."
            )
            self.stdout.write(
                f"Para consultar estado: GET /api/inventario/faclatam/{result['id']}/estado/"
            )
        except FaclatamDocumentoNotFoundError:
            self.stdout.write(
                self.style.ERROR(f"No existe el documento con id={documento_id}.")
            )
        except FaclatamValidationError as e:
            self.stdout.write(self.style.ERROR(str(e.detail)))
        except FaclatamError as e:
            self.stdout.write(self.style.ERROR(f"Error: {e.detail}"))
