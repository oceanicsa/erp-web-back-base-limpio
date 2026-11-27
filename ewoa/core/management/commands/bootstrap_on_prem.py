"""Instala catálogo on-prem: un Suscriptor y una SuscriptorEmpresa en la misma BD."""

from django.core.management.base import BaseCommand, CommandError

from ewoa.core.services.on_prem_bootstrap import (
    bootstrap_on_prem_catalog,
    default_database_meta,
    link_users_to_empresa,
)


class Command(BaseCommand):
    help = (
        "Crea o alinea Suscriptor + SuscriptorEmpresa en DATABASE default "
        "(ERP_SINGLE_TENANT). Ejecutar tras migrate."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--nit",
            default="900000001",
            help="NIT de la empresa (default: 900000001).",
        )
        parser.add_argument(
            "--razon-social",
            default="Empresa On-Prem",
            help="Razón social.",
        )
        parser.add_argument(
            "--suscriptor-id",
            default="ONPREM001",
            help="Identificación del suscriptor.",
        )
        parser.add_argument(
            "--suscriptor-nombre",
            default="Instalación On-Prem",
            help="Nombre del suscriptor.",
        )
        parser.add_argument(
            "--suscriptor-email",
            default="suscriptor@empresa.local",
            help="Email del suscriptor.",
        )
        parser.add_argument(
            "--empresa-email",
            default="empresa@empresa.local",
            help="Email de la empresa.",
        )
        parser.add_argument(
            "--subdominio",
            default="onprem",
            help="Subdominio lógico (no crea Route53 en on-prem).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Actualiza NIT/razón social si ya existe empresa.",
        )
        parser.add_argument(
            "--link-superusers",
            action="store_true",
            help="Asigna empresa_id a usuarios sin empresa.",
        )
        parser.add_argument(
            "--link-email",
            default="",
            help="Asigna empresa_id solo a este email (opcional).",
        )
        parser.add_argument(
            "--admin-email",
            default="",
            help="Tras bootstrap, crea admin local (ensure_on_prem_administrator).",
        )
        parser.add_argument(
            "--admin-password",
            default="",
            help="Clave del admin (no commitear).",
        )

    def handle(self, *args, **options):
        try:
            suscriptor, empresa = bootstrap_on_prem_catalog(
                nit=options["nit"],
                razon_social=options["razon_social"],
                suscriptor_identificacion=options["suscriptor_id"],
                suscriptor_nombre=options["suscriptor_nombre"],
                suscriptor_email=options["suscriptor_email"],
                empresa_email=options["empresa_email"],
                subdominio=options["subdominio"],
                force=options["force"],
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        meta = default_database_meta()
        self.stdout.write(
            self.style.SUCCESS(
                f"Suscriptor id={suscriptor.id} | Empresa id={empresa.id} "
                f"NIT={empresa.nit} | BD={meta['bd_schema']}@{meta['bd_host']}"
            )
        )

        if options["link_superusers"]:
            linked = link_users_to_empresa(
                empresa.id,
                email=options["link_email"] or None,
            )
            self.stdout.write(f"Usuarios vinculados a empresa_id={empresa.id}: {linked}")

        admin_email = (options["admin_email"] or "").strip()
        admin_password = (options["admin_password"] or "").strip()
        if admin_email and admin_password:
            from ewoa.core.services.on_prem_admin_service import (
                ensure_on_prem_administrator,
            )

            admin = ensure_on_prem_administrator(
                email=admin_email,
                password=admin_password,
                empresa_id=empresa.id,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Administrador: id={admin.id} email={admin.email}"
                )
            )