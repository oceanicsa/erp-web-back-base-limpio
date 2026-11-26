"""Servicio de configuración CxC."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Dict

from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.cxc.errors.errores_catalogos_cxc import CxcCatalogoError

# pylint: disable=no-member



CONFIG_KEY_AJUSTE_PESO = "cxc_ajuste_al_peso"
CONFIG_KEY_AJUSTE_PESO_LEGACY = "ajuste_al_peso"


class ConfiguracionCxcService:
    """Gestión de configuración funcional de CxC."""

    @staticmethod
    def _validate_permission(user, action: str) -> None:
        permiso = "cxc.view_recibocaja" if action == "view" else "cxc.change_recibocaja"
        if not user or not user.is_authenticated or not user.has_perm(permiso):
            raise CxcCatalogoError(
                code="CXCREC_001",
                message="No tiene permiso.",
                solution="Solicite permisos al administrador del sistema.",
                field="configuracion_cxc",
                status_code=403,
            )

    @staticmethod
    def _parse_ajuste(raw: Any) -> Decimal:
        try:
            valor = Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError):
            raise CxcCatalogoError(
                code="CFG-012",
                message="El valor de ajuste al peso no es válido.",
                solution="Ingrese un número mayor o igual a cero.",
                field="ajuste_al_peso",
            ) from None
        if valor < 0:
            raise CxcCatalogoError(
                code="CFG-012",
                message="El valor de ajuste al peso debe ser mayor o igual a cero.",
                solution="Ingrese un valor de ajuste al peso mayor o igual a cero.",
                field="ajuste_al_peso",
            )
        return valor

    @classmethod
    def get_ajuste_al_peso(cls) -> Decimal:
        config = (
            ConfiguracionGeneral.objects.filter(
                configuracion__in=[
                    CONFIG_KEY_AJUSTE_PESO,
                    CONFIG_KEY_AJUSTE_PESO_LEGACY,
                ]
            )
            .order_by("-id")
            .first()
        )
        if not config:
            return Decimal("0")
        if config.valor_texto not in (None, ""):
            try:
                valor = Decimal(config.valor_texto)
            except (InvalidOperation, TypeError, ValueError):
                return Decimal("0")
            return valor if valor >= 0 else Decimal("0")
        if config.valor_numero is not None:
            return (
                Decimal(str(config.valor_numero))
                if config.valor_numero >= 0
                else Decimal("0")
            )
        return Decimal("0")

    @classmethod
    def registrar(cls, user, payload: Dict[str, Any]) -> Dict[str, Any]:
        cls._validate_permission(user, "change")
        if "ajuste_al_peso" not in payload:
            raise CxcCatalogoError(
                code="CFG-012",
                message="Debe enviar el ajuste al peso.",
                solution="Envíe el campo ajuste_al_peso con un valor mayor o igual a cero.",
                field="ajuste_al_peso",
            )
        valor = cls._parse_ajuste(payload.get("ajuste_al_peso"))
        config = (
            ConfiguracionGeneral.objects.filter(configuracion=CONFIG_KEY_AJUSTE_PESO)
            .order_by("-id")
            .first()
        )
        if config:
            config.valor_texto = str(valor)
            config.valor_numero = None
            config.valor_booleano = None
            config.save(update_fields=["valor_texto", "valor_numero", "valor_booleano"])
        else:
            ConfiguracionGeneral.objects.create(
                configuracion=CONFIG_KEY_AJUSTE_PESO,
                valor_texto=str(valor),
                valor_numero=None,
                valor_booleano=None,
            )
        return {
            "message": "Configuración registrada exitosamente",
            "data": {"ajuste_al_peso": valor},
        }

    @classmethod
    def obtener(cls, user) -> Dict[str, Any]:
        cls._validate_permission(user, "view")
        return {
            "message": "Configuraciones CxC",
            "data": {"ajuste_al_peso": cls.get_ajuste_al_peso()},
        }
