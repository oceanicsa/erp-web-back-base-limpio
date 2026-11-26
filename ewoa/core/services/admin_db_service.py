"""Servicio para conectar a la base de datos de Admin (solo lectura de credenciales)"""

import logging
import os

from django.conf import settings
from django.db import connections

logger = logging.getLogger(__name__)


class AdminDbService:
    """Servicio para conectar a la base de datos de Admin desde ERP Web.

    Solo se usa para leer credenciales de empresas, no para guardar datos.
    """

    ADMIN_DB_NAME = "admin_db"

    @classmethod
    def _ensure_admin_connection(cls) -> None:
        """
        Asegura que la conexión a Admin DB esté configurada en settings.DATABASES.
        Usa ADMIN_DATABASE_URL de variables de entorno.
        """
        if cls.ADMIN_DB_NAME in connections.databases:
            return

        admin_db_url = os.environ.get("ADMIN_DATABASE_URL")
        if not admin_db_url:
            raise ValueError(
                "ADMIN_DATABASE_URL no está configurado en variables de entorno"
            )

        # Parsear la URL de la base de datos
        # Formato esperado: postgresql://user:password@host:port/dbname
        from urllib.parse import urlparse

        parsed = urlparse(admin_db_url)

        settings.DATABASES[cls.ADMIN_DB_NAME] = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": parsed.path[1:],  # Remover el '/' inicial
            "USER": parsed.username,
            "PASSWORD": parsed.password,
            "HOST": parsed.hostname,
            "PORT": parsed.port or "5432",
            "ATOMIC_REQUESTS": True,
            "CONN_MAX_AGE": getattr(settings, "CONN_MAX_AGE", 60),
            "TIME_ZONE": "America/Bogota",
            "CONN_HEALTH_CHECKS": True,
            "AUTOCOMMIT": True,
            "OPTIONS": {"options": "-c search_path=public"},
        }

        logger.info(
            f"Conexión a Admin DB configurada: {parsed.hostname}/{parsed.path[1:]}"
        )
