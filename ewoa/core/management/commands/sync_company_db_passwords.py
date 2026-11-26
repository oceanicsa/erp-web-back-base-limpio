"""
Sincroniza las contraseñas en RDS con las guardadas (encriptadas) en el admin.

Lee bd_password_user desde Admin DB, desencripta y ejecuta ALTER USER en RDS.
Útil si hay desincronización (password authentication failed).

Uso:
    python manage.py sync_company_db_passwords
    python manage.py sync_company_db_passwords --company-id 123
"""

import os

import psycopg2
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connections
from psycopg2 import sql

from ewoa.core.services.admin_db_service import AdminDbService


class Command(BaseCommand):
    help = "Sincroniza contraseñas de usuarios de BD en RDS con las del admin."

    def add_arguments(self, parser):
        parser.add_argument(
            "--company-id",
            type=int,
            help="ID de SuscriptorEmpresa (solo esa empresa).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Mostrar qué se haría sin ejecutar.",
        )
        parser.add_argument(
            "--direct-rds",
            action="store_true",
            help="Conectar directo a RDS (POSTGRES_HOST) con SSL, sin PgBouncer. Útil cuando PgBouncer falla.",
        )

    def handle(self, *args, **options):
        from cryptography.fernet import Fernet

        # Conexión: directa a RDS (bypass PgBouncer) o vía default
        direct_rds = options.get("direct_rds")
        if direct_rds:
            host = os.environ.get("POSTGRES_HOST")
            port = os.environ.get("POSTGRES_PORT", "5432")
            dbname = os.environ.get("POSTGRES_DB", "ewoa_test")
            user = os.environ.get("POSTGRES_USER") or os.environ.get(
                "ADMIN_POSTGRES_USER"
            )
            password = os.environ.get("POSTGRES_PASSWORD") or os.environ.get(
                "ADMIN_POSTGRES_PASSWORD"
            )
            sslmode = "require"
        else:
            try:
                AdminDbService._ensure_admin_connection()
                admin_db_name = AdminDbService.ADMIN_DB_NAME
            except ValueError:
                admin_db_name = "default"
            default_db = settings.DATABASES.get("default", {})
            host = default_db.get("HOST")
            port = default_db.get("PORT", 5432)
            dbname = default_db.get("NAME", "ewoa_test")
            user = default_db.get("USER")
            password = default_db.get("PASSWORD")
            sslmode = default_db.get("OPTIONS", {}).get("sslmode") or os.environ.get(
                "COMPANY_DB_SSLMODE"
            )

        if not host or not user or not password:
            self.stderr.write(
                self.style.ERROR(
                    "Config incompleta. Con --direct-rds use POSTGRES_HOST, POSTGRES_USER, POSTGRES_PASSWORD"
                )
            )
            return

        fernet_key = settings.FERNET_KEY
        if isinstance(fernet_key, str):
            fernet_key = fernet_key.encode()
        fernet = Fernet(fernet_key)

        query = """
            SELECT se.id, s.bd_user_name, s.bd_password_user
            FROM core_suscriptorempresa se
            INNER JOIN core_suscriptor s ON se.suscriptor_id = s.id
            WHERE s.bd_user_name IS NOT NULL AND s.bd_user_name != ''
              AND s.bd_password_user IS NOT NULL AND s.bd_password_user != ''
        """
        params = []
        if options.get("company_id"):
            query += " AND se.id = %s"
            params.append(options["company_id"])

        conn_params = {
            "host": host,
            "port": port,
            "dbname": dbname,
            "user": user,
            "password": password,
        }
        if sslmode:
            conn_params["sslmode"] = sslmode

        try:
            conn = psycopg2.connect(**conn_params)
            conn.autocommit = True
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"No se pudo conectar: {e}"))
            return

        try:
            with conn.cursor() as cur:
                cur.execute(query, params or None)
                rows = cur.fetchall()
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Error leyendo admin: {e}"))
            conn.close()
            return

        if not rows:
            self.stdout.write("No hay empresas con credenciales.")
            conn.close()
            return

        if options.get("dry_run"):
            self.stdout.write(self.style.WARNING("Modo dry-run (no se ejecuta):"))

        ok = 0
        err = 0
        try:
            with conn.cursor() as cur:
                for company_id, bd_user, enc_pass in rows:
                    try:
                        plain_pass = fernet.decrypt(enc_pass.encode()).decode()
                    except Exception as e:
                        self.stderr.write(
                            self.style.WARNING(
                                f"Empresa {company_id}: no se pudo desencriptar: {e}"
                            )
                        )
                        err += 1
                        continue

                    if options.get("dry_run"):
                        self.stdout.write(
                            f'  ALTER USER "{bd_user}" (empresa {company_id}) -> OK'
                        )
                        ok += 1
                        continue

                    try:
                        cur.execute(
                            sql.SQL("ALTER USER {} WITH PASSWORD %s LOGIN").format(
                                sql.Identifier(bd_user)
                            ),
                            [plain_pass],
                        )
                        self.stdout.write(
                            self.style.SUCCESS(
                                f"Empresa {company_id}: {bd_user} actualizado"
                            )
                        )
                        ok += 1
                    except Exception as e:
                        self.stderr.write(
                            self.style.ERROR(f"Empresa {company_id}: {bd_user} -> {e}")
                        )
                        err += 1
        finally:
            conn.close()

        self.stdout.write(f"\nResumen: {ok} OK, {err} errores")
