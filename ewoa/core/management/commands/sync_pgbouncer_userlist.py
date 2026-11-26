"""
Sincroniza el userlist de PgBouncer con usuarios de empresa (RDS: pg_authid no accesible).

Lee SuscriptorEmpresa desde default (admin DB), desencripta contraseñas y escribe
/app/pgbouncer_userlist/userlist.txt. Opcionalmente recarga PgBouncer (SIGHUP).

Uso:
    python manage.py sync_pgbouncer_userlist
    python manage.py sync_pgbouncer_userlist --no-reload
"""

import os

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connections

from ewoa.core.services.admin_db_service import AdminDbService


class Command(BaseCommand):
    help = (
        "Sincroniza PgBouncer userlist con postgres + usuarios de empresa. "
        "RDS: pg_authid no es accesible, usar auth_file dinámico."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-reload",
            action="store_true",
            help="No enviar SIGHUP a PgBouncer tras actualizar (útil si no hay docker.sock).",
        )
        parser.add_argument(
            "--direct-db",
            action="store_true",
            help="Conectar directo a RDS (POSTGRES_HOST) con SSL, sin PgBouncer. Obligatorio cuando PgBouncer aún no puede autenticar.",
        )

    def handle(self, *args, **options):
        import psycopg2
        from cryptography.fernet import Fernet

        # Usar las MISMAS variables que Django (ADMIN_POSTGRES_*) para evitar desincronía
        postgres_user = os.environ.get("ADMIN_POSTGRES_USER") or os.environ.get(
            "POSTGRES_USER", "postgres"
        )
        postgres_pass = os.environ.get("ADMIN_POSTGRES_PASSWORD") or os.environ.get(
            "POSTGRES_PASSWORD", ""
        )
        if not postgres_pass:
            self.stderr.write(
                self.style.ERROR(
                    "ADMIN_POSTGRES_PASSWORD o POSTGRES_PASSWORD no definido"
                )
            )
            return

        lines = [f'"{postgres_user}" "{postgres_pass}"']

        fernet_key = settings.FERNET_KEY
        if isinstance(fernet_key, str):
            fernet_key = fernet_key.encode()
        fernet = Fernet(fernet_key)

        query = """
            SELECT s.bd_user_name, s.bd_password_user
            FROM core_suscriptorempresa se
            INNER JOIN core_suscriptor s ON se.suscriptor_id = s.id
            WHERE s.bd_user_name IS NOT NULL AND s.bd_user_name != ''
              AND s.bd_password_user IS NOT NULL AND s.bd_password_user != ''
        """

        if options.get("direct_db"):
            # Conectar directo a RDS (evita chicken-egg con PgBouncer)
            host = os.environ.get("POSTGRES_HOST")
            port = os.environ.get("POSTGRES_PORT", "5432")
            dbname = os.environ.get("POSTGRES_DB", "ewoa_test")
            if not host:
                self.stderr.write(
                    self.style.ERROR("--direct-db requiere POSTGRES_HOST")
                )
                return
            try:
                conn = psycopg2.connect(
                    host=host,
                    port=port,
                    dbname=dbname,
                    user=postgres_user,
                    password=postgres_pass,
                    sslmode="require",
                )
                try:
                    with conn.cursor() as cursor:
                        cursor.execute(query)
                        for row in cursor.fetchall():
                            username, enc_pass = row[0], row[1]
                            if not username or not enc_pass:
                                continue
                            try:
                                password = fernet.decrypt(enc_pass.encode()).decode()
                                lines.append(f'"{username}" "{password}"')
                            except Exception:
                                self.stdout.write(
                                    self.style.WARNING(
                                        f"No se pudo desencriptar pass de {username}"
                                    )
                                )
                finally:
                    conn.close()
            except Exception as e:
                self.stderr.write(
                    self.style.ERROR(f"Error conectando directo a RDS: {e}")
                )
                return
        else:
            try:
                AdminDbService._ensure_admin_connection()
                admin_db_name = AdminDbService.ADMIN_DB_NAME
            except ValueError:
                admin_db_name = "default"
            try:
                with connections[admin_db_name].cursor() as cursor:
                    cursor.execute(query)
                    for row in cursor.fetchall():
                        username, enc_pass = row[0], row[1]
                        if not username or not enc_pass:
                            continue
                        try:
                            password = fernet.decrypt(enc_pass.encode()).decode()
                            lines.append(f'"{username}" "{password}"')
                        except Exception:
                            self.stdout.write(
                                self.style.WARNING(
                                    f"No se pudo desencriptar pass de {username}"
                                )
                            )
            except Exception as e:
                self.stderr.write(self.style.ERROR(f"Error leyendo empresas: {e}"))
                return

        # Escribir userlist
        userlist_path = "/app/pgbouncer_userlist/userlist.txt"
        if not os.path.exists("/app/pgbouncer_userlist"):
            self.stderr.write(
                self.style.ERROR(
                    "No existe /app/pgbouncer_userlist (montar volumen pgbouncer_userlist)"
                )
            )
            return

        with open(userlist_path, "w") as f:
            f.write("\n".join(lines) + "\n")

        self.stdout.write(
            self.style.SUCCESS(
                f"Userlist actualizado: {len(lines)} usuarios en {userlist_path}"
            )
        )

        if options.get("no_reload"):
            return

        # Reload PgBouncer (SIGHUP) vía Python Docker SDK (no requiere binario docker)
        try:
            import docker

            client = docker.from_env()
            container = client.containers.get("ewoa_testing_pgbouncer")
            container.kill(signal="SIGHUP")
            self.stdout.write(self.style.SUCCESS("PgBouncer recargado (SIGHUP)"))
        except Exception as e:
            self.stdout.write(
                self.style.WARNING(
                    f"No se pudo recargar PgBouncer (¿docker.sock montado?): {e}"
                )
            )
