"""
Servicio de configuración de credenciales DIAN.

CRUD sobre ConsultasDianConfig (singleton por tenant):
  - obtener_config → GET respuesta pública (sin contraseña)
  - guardar_config → PATCH creando/actualizando el registro
"""

from __future__ import annotations

import logging

from ewoa.contabilidad.errors.errores_consultas_dian import (
    ConsultasDianDatoRequeridoError,
    ConsultasDianDatosInvalidosError,
    ConsultasDianPermissionError,
)
from ewoa.contabilidad.models.consultas_dian_config import ConsultasDianConfig

logger = logging.getLogger(__name__)


class ConsultasDianConfigService:
    """Gestión de credenciales DIAN para Consultas DIAN."""

    # ──────────────────────────────────────────────────────────────────
    # Permisos
    # ──────────────────────────────────────────────────────────────────

    @staticmethod
    def _validar_permiso_admin(user) -> None:
        if not user or not user.is_authenticated:
            raise ConsultasDianPermissionError()
        if not (
            getattr(user, "is_staff", False) or getattr(user, "is_superuser", False)
        ):
            raise ConsultasDianPermissionError()

    @classmethod
    def _validar_permiso_lectura(cls, user) -> None:
        cls._validar_permiso_admin(user)

    @classmethod
    def _validar_permiso_escritura(cls, user) -> None:
        cls._validar_permiso_admin(user)

    # ──────────────────────────────────────────────────────────────────
    # Lectura
    # ──────────────────────────────────────────────────────────────────

    @classmethod
    def obtener_config(cls, user) -> dict:
        """Devuelve config pública (nunca expone la contraseña)."""
        cls._validar_permiso_lectura(user)
        config = ConsultasDianConfig.objects.order_by("-id").first()
        return cls._serializar_config(config)

    @staticmethod
    def _serializar_config(config: ConsultasDianConfig | None) -> dict:
        if config is None:
            return {
                "message": "Configuración DIAN no registrada.",
                "data": {
                    "cedula_representante": "",
                    "nit_tercero": "",
                    "correo_electronico": "",
                    "enviar_por_correo": False,
                    "tiene_contrasena": False,
                },
            }
        return {
            "message": "Configuración DIAN obtenida correctamente.",
            "data": {
                "cedula_representante": config.cedula_representante,
                "nit_tercero": config.nit_tercero,
                "correo_electronico": config.correo_electronico,
                "enviar_por_correo": config.enviar_por_correo,
                "tiene_contrasena": config.tiene_contrasena,
            },
        }

    # ──────────────────────────────────────────────────────────────────
    # Escritura
    # ──────────────────────────────────────────────────────────────────

    @classmethod
    def guardar_config(cls, user, data: dict) -> dict:
        """Crea o actualiza la configuración DIAN."""
        cls._validar_permiso_escritura(user)
        cls._validar_datos(data)

        config = ConsultasDianConfig.objects.order_by("-id").first()
        if config is None:
            config = ConsultasDianConfig()

        config.cedula_representante = data["cedula_representante"].strip()
        config.nit_tercero = (data.get("nit_tercero") or "").strip()
        config.correo_electronico = (data.get("correo_electronico") or "").strip()
        config.enviar_por_correo = bool(data.get("enviar_por_correo", False))

        contrasena = (data.get("contrasena") or "").strip()
        if contrasena:
            config.establecer_contrasena(contrasena)

        config.save()
        logger.info("[ConsultasDianConfig] config guardada id=%s", config.pk)
        return {
            "message": "Configuración DIAN guardada correctamente.",
            "data": cls._serializar_config(config)["data"],
        }

    @staticmethod
    def _validar_datos(data: dict) -> None:
        cedula = (data.get("cedula_representante") or "").strip()
        if not cedula:
            raise ConsultasDianDatoRequeridoError("cedula_representante")

        correo = (data.get("correo_electronico") or "").strip()
        if correo:
            import re

            if not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", correo):
                raise ConsultasDianDatosInvalidosError(
                    "El correo electrónico no tiene un formato válido.",
                    field="correo_electronico",
                )

    # ──────────────────────────────────────────────────────────────────
    # Acceso interno (para ConsultasDianService)
    # ──────────────────────────────────────────────────────────────────

    @staticmethod
    def obtener_credenciales() -> ConsultasDianConfig:
        """Devuelve el registro de config o lanza si está incompleto."""
        config = ConsultasDianConfig.objects.order_by("-id").first()
        if config is None:
            raise ConsultasDianDatoRequeridoError(
                "config",
                "No hay configuración DIAN registrada. Configure las credenciales primero.",
            )

        campos_faltantes = []
        if not config.cedula_representante:
            campos_faltantes.append("cédula del representante")
        if not config.tiene_contrasena:
            campos_faltantes.append("contraseña")

        if campos_faltantes:
            from ewoa.contabilidad.errors.errores_consultas_dian import (
                ConsultasDianConfigIncompletaError,
            )

            raise ConsultasDianConfigIncompletaError(campos_faltantes)

        return config
