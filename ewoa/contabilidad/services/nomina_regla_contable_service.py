"""
CRUD y resumen — reglas contables de nómina.
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction
from django.db.models import Q

from ewoa.contabilidad.constants.nomina_contabilidad import (
    CODIGO_CONTRAPARTIDA_DIFERENCIA,
)
from ewoa.contabilidad.errors.errores_nomina_regla_contable import (
    NominaReglaContableDatoRequeridoError,
    NominaReglaContableDuplicadaError,
    NominaReglaContableNoEncontradaError,
    NominaReglaContablePermissionError,
)
from ewoa.contabilidad.models.nomina_regla_contable import NominaReglaContable
from ewoa.contabilidad.services.nomina_contabilidad_catalogo_service import (
    NominaContabilidadCatalogoService,
)

_PERM_VIEW = "contabilidad.view_nominareglacontable"
_PERM_CHANGE = "contabilidad.change_nominareglacontable"


class NominaReglaContableService:
    @staticmethod
    def _q_regla_configurada() -> Q:
        contrapartida_ok = Q(
            codigo_concepto=CODIGO_CONTRAPARTIDA_DIFERENCIA,
            cuenta_contable__isnull=False,
        )
        estandar_ok = (
            ~Q(codigo_concepto=CODIGO_CONTRAPARTIDA_DIFERENCIA)
            & Q(cuenta_contable__isnull=False)
            & ~Q(naturaleza="")
            & ~Q(tercero_modo="")
        )
        return contrapartida_ok | estandar_ok

    @staticmethod
    def _q_regla_pendiente() -> Q:
        contrapartida_pend = Q(
            codigo_concepto=CODIGO_CONTRAPARTIDA_DIFERENCIA,
            cuenta_contable__isnull=True,
        )
        estandar_pend = ~Q(codigo_concepto=CODIGO_CONTRAPARTIDA_DIFERENCIA) & (
            Q(cuenta_contable__isnull=True) | Q(naturaleza="") | Q(tercero_modo="")
        )
        return contrapartida_pend | estandar_pend

    @classmethod
    def validar_permiso_ver(cls, user: AbstractUser) -> None:
        if not user or not user.is_authenticated or not user.has_perm(_PERM_VIEW):
            raise NominaReglaContablePermissionError("consultar")

    @classmethod
    def validar_permiso_cambio(cls, user: AbstractUser) -> None:
        if not user or not user.is_authenticated or not user.has_perm(_PERM_CHANGE):
            raise NominaReglaContablePermissionError("registrar")

    @classmethod
    def queryset_listado(cls, *, bloque: str | None = None, solo_pendientes: bool):
        qs = NominaReglaContable.objects.select_related(
            "centro_costo",
            "cuenta_contable",
            "nomina_concepto",
        )
        if bloque:
            qs = qs.filter(bloque=bloque)
        if solo_pendientes:
            qs = qs.filter(cls._q_regla_pendiente())
        return qs

    @classmethod
    def resumen(cls) -> dict[str, Any]:
        esperadas = NominaContabilidadCatalogoService.reglas_esperadas()
        n_cc = NominaContabilidadCatalogoService.centros_costo_activos().count()
        total = n_cc * len(esperadas) if n_cc else 0
        configuradas = NominaReglaContable.objects.filter(
            cls._q_regla_configurada()
        ).count()
        pendientes = max(total - configuradas, 0)
        return {
            "reglas_esperadas_por_cc": len(esperadas),
            "centros_costo_activos": n_cc,
            "total_reglas": total,
            "configuradas": configuradas,
            "pendientes": pendientes,
        }

    @classmethod
    @transaction.atomic
    def guardar(cls, user: AbstractUser, payload: dict) -> NominaReglaContable:
        cls.validar_permiso_cambio(user)
        for campo in (
            "centro_costo",
            "bloque",
            "codigo_concepto",
            "tipo_regla",
        ):
            if not payload.get(campo):
                raise NominaReglaContableDatoRequeridoError(campo)
        regla_id = payload.get("id")
        defaults = {
            "nomina_concepto_id": payload.get("nomina_concepto"),
            "cuenta_contable_id": payload.get("cuenta_contable"),
            "naturaleza": (payload.get("naturaleza") or "").strip().upper()[:1],
            "tercero_modo": (payload.get("tercero_modo") or "").strip(),
            "activo": payload.get("activo", True),
        }
        try:
            if regla_id:
                regla = NominaReglaContable.objects.filter(pk=regla_id).first()
                if regla is None:
                    raise NominaReglaContableNoEncontradaError()
                for k, v in defaults.items():
                    setattr(regla, k, v)
                regla.save()
                return regla
            return NominaReglaContable.objects.create(
                centro_costo_id=int(payload["centro_costo"]),
                bloque=payload["bloque"],
                codigo_concepto=payload["codigo_concepto"],
                tipo_regla=payload["tipo_regla"],
                **defaults,
            )
        except IntegrityError as exc:
            if "uq_ctb_nomina_regla_cc_bloque_cod_tipo" in str(exc):
                raise NominaReglaContableDuplicadaError() from exc
            raise NominaReglaContableDatoRequeridoError("centro_costo") from exc
