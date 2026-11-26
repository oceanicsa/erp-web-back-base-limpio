"""
Servicio para la gestión de bases de datos de suscriptores.
"""

import logging

from django.conf import settings

logger = logging.getLogger(__name__)


class DatabaseService:
    """Servicio para gestionar bases de datos de suscriptores."""

    def __init__(self):
        self.main_db_settings = settings.DATABASES["default"]
