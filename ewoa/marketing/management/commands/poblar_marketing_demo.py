"""
Pobla la BD tenant con datos demo realistas del módulo Servicio al Cliente.

Uso:
    python manage.py poblar_marketing_demo 13
    python manage.py poblar_marketing_demo 13 --sin-limpiar
    python manage.py poblar_marketing_demo 13 --extra-terceros 60 --cupones 150

Docker:
    docker exec ewoa_testing2_django python manage.py poblar_marketing_demo 13 --noinput
"""

from django.core.management.base import BaseCommand

from ewoa.core.middleware import clear_current_db_name, set_current_db_name
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.marketing.services.poblar_marketing_demo_service import poblar_marketing_demo


class Command(BaseCommand):
    help = (
        "Pobla tablas mkt_* con campaña demo realista "
        "(plantillas, reglas, segmentos, cupones, envíos, eventos, visitas, bajas)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "empresa_id",
            type=int,
            help="ID SuscriptorEmpresa (ej.: 13).",
        )
        parser.add_argument(
            "--sin-limpiar",
            action="store_true",
            help="No borra datos marketing previos (puede fallar por unicidad).",
        )
        parser.add_argument(
            "--extra-terceros",
            type=int,
            default=40,
            help="Clientes adicionales sintéticos además de los 5 correos principales.",
        )
        parser.add_argument(
            "--cupones",
            type=int,
            default=120,
            help="Cantidad de cupones a generar.",
        )
        parser.add_argument(
            "--envios",
            type=int,
            default=100,
            help="Cantidad de envíos a generar.",
        )
        parser.add_argument(
            "--visitas",
            type=int,
            default=75,
            help="Cantidad de visitas a generar.",
        )
        parser.add_argument(
            "--noinput",
            action="store_true",
            help="Omite la confirmación antes de borrar tablas mkt_*.",
        )

    def handle(self, *args, **options):
        empresa_id = options["empresa_id"]
        db_alias = get_company_db_name(empresa_id)
        if not db_alias:
            self.stderr.write(
                self.style.ERROR(
                    f"No existe SuscriptorEmpresa id={empresa_id} o no se resolvió BD tenant."
                )
            )
            return

        if not options["sin_limpiar"] and not options["noinput"]:
            confirmacion = input(
                "ADVERTENCIA: esto borrará todas las tablas mkt_* de la empresa. "
                "Escriba 'si' para continuar: "
            )
            if confirmacion.strip().lower() != "si":
                self.stdout.write(self.style.WARNING("Operación cancelada."))
                return

        self.stdout.write(
            f"Poblando marketing demo en {db_alias} (empresa_id={empresa_id})..."
        )

        set_current_db_name(db_alias)
        try:
            resumen = poblar_marketing_demo(
                limpiar=not options["sin_limpiar"],
                cantidad_extra_terceros=options["extra_terceros"],
                cantidad_cupones=options["cupones"],
                cantidad_envios=options["envios"],
                cantidad_visitas=options["visitas"],
            )
        finally:
            clear_current_db_name()

        for clave, valor in resumen.como_dict().items():
            self.stdout.write(f"  {clave}: {valor}")

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo marketing lista en {db_alias}. "
                f"Clientes demo: {', '.join(f'demo{i}@example.com' for i in range(1, 6))}"
            )
        )
