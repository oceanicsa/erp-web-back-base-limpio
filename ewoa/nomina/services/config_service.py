from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping

from django.utils.translation import gettext as _

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.nomina.errors.errores_nomina import (
    NominaPermissionError,
    NominaValidationError,
)
from ewoa.nomina.models import EntidadNomina, NominaEmpresaConfig
from ewoa.nomina.models.config_empresa import PLANTILLA_CERTIFICADO
from ewoa.nomina.services.archivo_bancario_service import FORMATOS_BANCOLOMBIA

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


def _arl(valor):
    if valor in (None, ""):
        return None
    entidad = EntidadNomina.objects.filter(pk=valor, es_arl=True).first()
    if entidad is None:
        raise NominaValidationError(
            _("La ARL por defecto no existe"),
            field="entidad_arl_defecto",
        )
    return entidad


PERMISO_VIEW = "nomina.view_nominaempresaconfig"
PERMISO_CHANGE = "nomina.change_nominaempresaconfig"


class NominaConfigService:
    @staticmethod
    def obtener(user: "AbstractUser") -> NominaEmpresaConfig:
        if not user.is_authenticated or not user.has_perm(PERMISO_VIEW):
            raise NominaPermissionError()
        config = NominaEmpresaConfig.obtener()
        if not config.plantilla_certificado:
            config.plantilla_certificado = PLANTILLA_CERTIFICADO
        return config

    @staticmethod
    @atomic_tenant
    def actualizar(
        user: "AbstractUser", data: Mapping[str, Any]
    ) -> NominaEmpresaConfig:
        if not user.is_authenticated or not user.has_perm(PERMISO_CHANGE):
            raise NominaPermissionError()
        config = NominaEmpresaConfig.obtener()
        campos: list[str] = []
        if "exoneracion_114_1" in data:
            config.exoneracion_114_1 = bool(data["exoneracion_114_1"])
            campos.append("exoneracion_114_1")
        if "formato_bancolombia" in data:
            formato = str(data["formato_bancolombia"] or "").strip().lower()
            if formato and formato not in FORMATOS_BANCOLOMBIA:
                raise NominaValidationError(
                    "Formato Bancolombia no válido.",
                    field="formato_bancolombia",
                )
            config.formato_bancolombia = formato
            campos.append("formato_bancolombia")
        if "cuenta_pagadora" in data:
            config.cuenta_pagadora = str(data["cuenta_pagadora"] or "")[:20]
            campos.append("cuenta_pagadora")
        if "tipo_cuenta_pagadora" in data:
            config.tipo_cuenta_pagadora = str(data["tipo_cuenta_pagadora"] or "")[:4]
            campos.append("tipo_cuenta_pagadora")
        if "entidad_arl_defecto" in data:
            config.entidad_arl_defecto = _arl(data["entidad_arl_defecto"])
            campos.append("entidad_arl_defecto")
        if "quincena_intereses_cesantias" in data:
            quincena = data["quincena_intereses_cesantias"]
            if quincena not in (1, 2):
                raise NominaValidationError(
                    _("La quincena de intereses debe ser 1 o 2."),
                    field="quincena_intereses_cesantias",
                )
            config.quincena_intereses_cesantias = quincena
            campos.append("quincena_intereses_cesantias")
        if "plantilla_certificado" in data:
            config.plantilla_certificado = data["plantilla_certificado"] or ""
            campos.append("plantilla_certificado")
        if campos:
            config.save(update_fields=[*campos, "updated_at"])
        return config
