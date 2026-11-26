"""Lectura y guardado de credenciales MUISCA del wizard de resoluciones."""

from __future__ import annotations

import logging

from ewoa.core.models.credencial_dian_habilitacion import CredencialDianHabilitacion

logger = logging.getLogger(__name__)


class CredencialDianHabilitacionService:
    """Singleton de credenciales DIAN en la BD de la empresa."""

    @staticmethod
    def _registro() -> CredencialDianHabilitacion | None:
        return CredencialDianHabilitacion.objects.order_by("-id").first()

    @classmethod
    def obtener(cls) -> dict:
        return cls._serializar(cls._registro())

    @classmethod
    def guardar(cls, data: dict) -> dict:
        registro = cls._registro() or CredencialDianHabilitacion()
        registro.modo_login = data["modo_login"]
        registro.tipo_identificacion = data.get("tipo_identificacion") or "13"
        registro.nit_representante = (data.get("nit_representante") or "").strip()
        registro.nit_empresa = (data.get("nit_empresa") or "").strip()
        password = (data.get("password") or "").strip()
        if password:
            registro.establecer_contrasena(password)
        registro.save()
        logger.info(
            "[habilitacion-dian][credenciales] guardadas modo=%s",
            registro.modo_login,
        )
        return cls._serializar(registro)

    @staticmethod
    def _serializar(registro: CredencialDianHabilitacion | None) -> dict:
        if registro is None:
            return {
                "modo_login": "tercero",
                "tipo_identificacion": "13",
                "nit_representante": "",
                "nit_empresa": "",
                "password": "",
                "tiene_contrasena": False,
            }
        return {
            "modo_login": registro.modo_login,
            "tipo_identificacion": registro.tipo_identificacion,
            "nit_representante": registro.nit_representante,
            "nit_empresa": registro.nit_empresa,
            "password": registro.obtener_contrasena(),
            "tiene_contrasena": registro.tiene_contrasena,
        }
