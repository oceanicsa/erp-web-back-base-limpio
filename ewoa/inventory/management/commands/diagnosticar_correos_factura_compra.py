"""
Lista correos del buzón IMAP y muestra la decisión del detector sin procesarlos.

Uso:
  python manage.py diagnosticar_correos_factura_compra --empresa-id 317
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import CompanyDbResolver
from ewoa.inventory.models.correo_factura_compra import CorreoFacturaCompraConfig
from ewoa.inventory.services.correo_factura_compra.detector import CorreoFacturaDetector
from ewoa.inventory.services.correo_factura_compra.inbox_service import (
    CorreoInboxService,
)


class Command(BaseCommand):
    help = (
        "Diagnóstico dry-run: lista correos del buzón y evalúa el detector "
        "sin marcar leídos ni crear documentos."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--empresa-id",
            type=int,
            required=True,
            help="ID SuscriptorEmpresa (tenant)",
        )
        parser.add_argument(
            "--limite",
            type=int,
            default=50,
            help="Máximo de correos a mostrar (default 50)",
        )

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        limite = options["limite"]

        CompanyDbResolver.resolve_company_db(empresa_id)
        set_current_db_name(f"empresa_{empresa_id}")

        try:
            config = (
                CorreoFacturaCompraConfig.objects.filter(activo=True)
                .order_by("-id")
                .first()
            )
            if not config:
                self.stdout.write(
                    self.style.WARNING("Sin configuración activa de correo FC.")
                )
                return

            self.stdout.write(
                f"Buzón: {config.email} ({config.tipo_conexion}) "
                f"host={config.imap_host or 'default'}"
            )

            correos = CorreoInboxService.listar_nuevos(config)
            if not correos:
                self.stdout.write("No hay correos candidatos en INBOX.")
                return

            self.stdout.write(
                f"\n{'UID':<8} {'DECISIÓN':<12} {'MOTIVO':<22} "
                f"{'ADJUNTOS':<28} ASUNTO"
            )
            self.stdout.write("-" * 120)

            for correo in correos[:limite]:
                procesar, motivo, adjunto = CorreoFacturaDetector.evaluar_correo(correo)
                decision = "PROCESAR" if procesar else "DESCARTAR"
                nombres_adj = ", ".join(
                    (a.nombre or "?")[:20] for a in correo.adjuntos[:3]
                )
                if len(correo.adjuntos) > 3:
                    nombres_adj += f" (+{len(correo.adjuntos) - 3})"
                if not nombres_adj:
                    nombres_adj = "—"
                asunto = (
                    (correo.asunto or "").replace("\r", " ").replace("\n", " ")[:50]
                )
                uid = correo.uid or "?"
                motivo_txt = motivo or (adjunto.nombre if adjunto else "—")
                self.stdout.write(
                    f"{uid:<8} {decision:<12} {motivo_txt:<22} {nombres_adj:<28} {asunto}"
                )
                remitente = (correo.remitente or "")[:80]
                self.stdout.write(f"         remitente: {remitente}")

            if len(correos) > limite:
                self.stdout.write(
                    self.style.WARNING(
                        f"\n... {len(correos) - limite} correos adicionales omitidos."
                    )
                )

            procesables = sum(
                1 for c in correos if CorreoFacturaDetector.evaluar_correo(c)[0]
            )
            self.stdout.write(
                f"\nResumen: {len(correos)} candidatos, {procesables} procesables, "
                f"{len(correos) - procesables} descartables."
            )
        finally:
            clear_current_db_name()
