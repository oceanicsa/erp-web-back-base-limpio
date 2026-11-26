"""
Sincroniza pos_qr_table_token_index (admin) desde pos_qr_table_token (BD empresa).

Útil si el índice quedó vacío o desfasado tras crear tokens antes de la tabla admin.

  python manage.py sync_pos_qr_token_index 15
  python manage.py sync_pos_qr_token_index
"""

from django.core.management.base import BaseCommand

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.pos_qr.models import QrTableToken, QrTableTokenIndex
from ewoa.pos_qr.services.tenant_context import bind_tenant_context_for_empresa


class Command(BaseCommand):
    help = "Replica tokens QR activos de cada BD empresa al índice global (default)."

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            nargs="?",
            type=int,
            default=None,
            help="ID SuscriptorEmpresa. Sin argumento: todas las empresas activas.",
        )

    def handle(self, *args, **options):
        empresa_id = options.get("empresa_id")
        qs = SuscriptorEmpresa.objects.using("default").filter(activo=True)
        if empresa_id is not None:
            qs = qs.filter(pk=empresa_id)

        if not qs.exists():
            raise SystemExit("No hay empresas que sincronizar.")

        total = 0
        for empresa in qs.iterator():
            bind_tenant_context_for_empresa(empresa)
            for qr in QrTableToken.objects.select_related("mesa").iterator():
                index, created = QrTableTokenIndex.objects.using(
                    "default"
                ).get_or_create(
                    empresa_id=empresa.id,
                    mesa_id=qr.mesa_id,
                    defaults={
                        "token": qr.token,
                        "is_active": qr.is_active,
                        "regenerated_at": qr.regenerated_at,
                    },
                )
                if not created and (
                    index.token != qr.token
                    or index.is_active != qr.is_active
                    or index.regenerated_at != qr.regenerated_at
                ):
                    index.token = qr.token
                    index.is_active = qr.is_active
                    index.regenerated_at = qr.regenerated_at
                    index.save(
                        using="default",
                        update_fields=["token", "is_active", "regenerated_at"],
                    )
                total += 1
                self.stdout.write(
                    f"  empresa {empresa.id} mesa {qr.mesa_id} "
                    f"{'creado' if created else 'actualizado'}"
                )

        self.stdout.write(self.style.SUCCESS(f"Listo: {total} registro(s) en índice."))
