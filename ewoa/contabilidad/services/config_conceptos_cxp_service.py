"""Servicios — configuración contable de conceptos CxP."""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser

from ewoa.contabilidad.errors.errores_config_conceptos_cxp import (
    ConfigConceptosCxpDatosInvalidosError,
    ConfigConceptosCxpPermissionError,
)
from ewoa.contabilidad.models.config_conceptos_cxp import (
    CONCEPTOS_CXP_CAMPOS,
    ConfigConceptosCxpEmpresa,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.core.tenant_transaction import atomic_tenant

_PAYLOAD_A_CAMPO = {
    "ajuste_al_peso": "cuenta_ajuste_al_peso",
    "anticipo_proveedor": "cuenta_anticipo_proveedor",
}


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_configconceptoscxpempresa"):
        raise ConfigConceptosCxpPermissionError(action="consultar")


def _obtener_o_crear_registro() -> ConfigConceptosCxpEmpresa:
    registro = (
        ConfigConceptosCxpEmpresa.objects.select_related(
            "cuenta_ajuste_al_peso",
            "cuenta_anticipo_proveedor",
        )
        .order_by("id")
        .first()
    )
    if registro is not None:
        return registro
    return ConfigConceptosCxpEmpresa.objects.create(registro_unico=True)


class ConfigConceptosCxpService:
    @staticmethod
    def obtener(user: AbstractUser | None) -> dict:
        _validar_permiso_ver(user)
        return _obtener_o_crear_registro().serializar_api()

    @staticmethod
    @atomic_tenant
    def guardar(user: AbstractUser | None, payload: dict) -> dict:
        if user is None or not (
            user.has_perm("contabilidad.change_configconceptoscxpempresa")
            or user.has_perm("contabilidad.add_configconceptoscxpempresa")
        ):
            raise ConfigConceptosCxpPermissionError(action="modificar")

        if not isinstance(payload, dict):
            raise ConfigConceptosCxpDatosInvalidosError(
                "El cuerpo de la solicitud debe ser un objeto JSON."
            )

        registro = _obtener_o_crear_registro()
        update_fields: list[str] = ["updated_at"]

        for concepto, campo in _PAYLOAD_A_CAMPO.items():
            if concepto not in payload:
                continue
            raw = payload[concepto]
            if raw in (None, ""):
                setattr(registro, campo, None)
            else:
                setattr(
                    registro,
                    campo,
                    PlanDeCuentasService.resolver_cuenta_detalle_activa(raw),
                )
            update_fields.append(campo)

        registro.save(update_fields=list(dict.fromkeys(update_fields)))
        return (
            ConfigConceptosCxpEmpresa.objects.select_related(*CONCEPTOS_CXP_CAMPOS)
            .get(pk=registro.pk)
            .serializar_api()
        )
