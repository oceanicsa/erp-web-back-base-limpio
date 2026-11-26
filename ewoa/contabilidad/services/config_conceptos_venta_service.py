"""
Servicios — configuración contable de conceptos de venta.
"""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser

from ewoa.contabilidad.errors.errores_config_conceptos_venta import (
    ConfigConceptosVentaDatosInvalidosError,
    ConfigConceptosVentaPermissionError,
)
from ewoa.contabilidad.models.config_conceptos_venta import (
    CONCEPTOS_VENTA_CAMPOS,
    ConfigConceptosVentaEmpresa,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.core.tenant_transaction import atomic_tenant

_PAYLOAD_A_CAMPO = {
    "propina": "cuenta_propina",
    "bolsa": "cuenta_bolsa",
    "domicilio": "cuenta_domicilio",
    "flete": "cuenta_flete",
    "ajuste_al_peso": "cuenta_ajuste_al_peso",
    "anticipo_cliente": "cuenta_anticipo_cliente",
}


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.view_configconceptosventaempresa"
    ):
        raise ConfigConceptosVentaPermissionError(action="consultar")


def _obtener_o_crear_registro() -> ConfigConceptosVentaEmpresa:
    registro = (
        ConfigConceptosVentaEmpresa.objects.select_related(*CONCEPTOS_VENTA_CAMPOS)
        .order_by("id")
        .first()
    )
    if registro is not None:
        return registro
    return ConfigConceptosVentaEmpresa.objects.create(registro_unico=True)


class ConfigConceptosVentaService:
    @staticmethod
    def obtener(user: AbstractUser | None) -> dict:
        _validar_permiso_ver(user)
        return _obtener_o_crear_registro().serializar_api()

    @staticmethod
    @atomic_tenant
    def guardar(user: AbstractUser | None, payload: dict) -> dict:
        if user is None or not (
            user.has_perm("contabilidad.change_configconceptosventaempresa")
            or user.has_perm("contabilidad.add_configconceptosventaempresa")
        ):
            raise ConfigConceptosVentaPermissionError(action="modificar")

        if not isinstance(payload, dict):
            raise ConfigConceptosVentaDatosInvalidosError(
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
            ConfigConceptosVentaEmpresa.objects.select_related(*CONCEPTOS_VENTA_CAMPOS)
            .get(pk=registro.pk)
            .serializar_api()
        )
