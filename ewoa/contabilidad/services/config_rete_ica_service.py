"""Servicios — config ReteICA (default empresa + overrides)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.contabilidad.errors.errores_config_rete_ica import (
    ConfigReteIcaDatoRequeridoError,
    ConfigReteIcaDatosInvalidosError,
    ConfigReteIcaExistenteError,
    ConfigReteIcaNoEncontradaError,
    ConfigReteIcaPermissionError,
)
from ewoa.contabilidad.models.config_rete_ica import (
    PCT_ICA_PORCENTAJE_DEFAULT,
    ConfigReteIca,
    ConfigReteIcaEmpresa,
    TipoConfigReteIca,
)
from ewoa.contabilidad.services.resolver_pct_ica import obtener_o_crear_config_empresa
from ewoa.inventory.errors.errores_gasto import GastoNotFoundError
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.tipo_inventario import TipoDeInventario


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise ConfigReteIcaDatoRequeridoError(field=campo)


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_configreteica"):
        raise ConfigReteIcaPermissionError(action="consultar")


def _parsear_pct_ica(valor: Any) -> Decimal:
    if valor in (None, ""):
        raise ConfigReteIcaDatoRequeridoError(field="pct_ica")
    try:
        pct = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ConfigReteIcaDatosInvalidosError(
            message="El porcentaje ICA no es válido.",
            field="pct_ica",
        ) from exc
    if pct < 0 or pct > 100:
        raise ConfigReteIcaDatosInvalidosError(
            message="El porcentaje ICA debe estar entre 0 y 100.",
            field="pct_ica",
        )
    return pct


def _validar_tipo(tipo: Any) -> str:
    if tipo in (None, ""):
        raise ConfigReteIcaDatoRequeridoError(field="tipo")
    valor = str(tipo).strip().lower()
    if valor not in TipoConfigReteIca.values:
        raise ConfigReteIcaDatosInvalidosError(
            message="El tipo debe ser 'gasto' o 'tipo_inventario'.",
            field="tipo",
        )
    return valor


def _validar_referencia(tipo: str, referencia_id: Any) -> int:
    if referencia_id in (None, ""):
        raise ConfigReteIcaDatoRequeridoError(field="referencia_id")
    try:
        pk = int(referencia_id)
    except (TypeError, ValueError) as exc:
        raise ConfigReteIcaDatosInvalidosError(
            message="La referencia no es válida.",
            field="referencia_id",
        ) from exc

    if tipo == TipoConfigReteIca.GASTO:
        gasto = Gasto.objects.filter(pk=pk).first()
        if gasto is None:
            raise GastoNotFoundError()
        if not gasto.activo:
            raise ConfigReteIcaDatosInvalidosError(
                message="El gasto está inactivo y no puede parametrizarse.",
                field="referencia_id",
            )
    else:
        tipo_inv = TipoDeInventario.objects.filter(pk=pk).first()
        if tipo_inv is None:
            raise ConfigReteIcaDatosInvalidosError(
                message="El tipo de inventario no existe.",
                field="referencia_id",
                solution="Elija un tipo de inventario activo del catálogo.",
            )
        if not tipo_inv.activo:
            raise ConfigReteIcaDatosInvalidosError(
                message="El tipo de inventario está inactivo.",
                field="referencia_id",
            )
    return pk


class ConfigReteIcaEmpresaService:
    @staticmethod
    def obtener(user: AbstractUser | None) -> dict:
        _validar_permiso_ver(user)
        registro = obtener_o_crear_config_empresa()
        return registro.serializar_api()

    @staticmethod
    @transaction.atomic
    def guardar(user: AbstractUser | None, payload: dict) -> dict:
        if user is None or not (
            user.has_perm("contabilidad.change_configreteicaempresa")
            or user.has_perm("contabilidad.add_configreteicaempresa")
        ):
            raise ConfigReteIcaPermissionError(action="modificar")

        registro = obtener_o_crear_config_empresa()
        from decimal import Decimal

        if "valor_por_1000" in payload and payload["valor_por_1000"] is not None:
            vpm = Decimal(str(payload["valor_por_1000"]))
            if vpm < 0:
                raise ConfigReteIcaDatoRequeridoError(field="valor_por_1000")
            registro.valor_por_1000 = vpm
            registro.pct_ica = (vpm / Decimal("10")).quantize(Decimal("0.000001"))
        elif "pct_ica" in payload:
            pct = _parsear_pct_ica(payload["pct_ica"])
            registro.pct_ica = pct
            registro.valor_por_1000 = (pct * Decimal("10")).quantize(
                Decimal("0.000001")
            )
        else:
            _campo_requerido(payload, "pct_ica")

        if "monto_minimo" in payload and payload["monto_minimo"] is not None:
            registro.monto_minimo = Decimal(str(payload["monto_minimo"]))

        update_fields = [
            "pct_ica",
            "valor_por_1000",
            "monto_minimo",
            "modificado_por_usuario",
            "updated_at",
        ]

        from ewoa.contabilidad.services.plan_de_cuentas_service import (
            PlanDeCuentasService,
        )

        for campo in ("cuenta_reteica_fc", "cuenta_reteica_fv"):
            if campo not in payload:
                continue
            raw = payload[campo]
            if raw in (None, ""):
                setattr(registro, campo, None)
            else:
                setattr(
                    registro,
                    campo,
                    PlanDeCuentasService.resolver_cuenta_detalle_activa(raw),
                )
            update_fields.append(campo)

        registro.modificado_por_usuario = True
        registro.save(update_fields=update_fields)
        return registro.serializar_api()


class ConfigReteIcaService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def listar(user: AbstractUser | None, params: dict | None = None) -> list[dict]:
        _validar_permiso_ver(user)
        params = params or {}
        qs = ConfigReteIca.objects.all().order_by("tipo", "referencia_id")
        tipo = params.get("tipo")
        if tipo not in (None, ""):
            qs = qs.filter(tipo=_validar_tipo(tipo))
        return [r.serializar_api() for r in qs]

    @staticmethod
    def obtener(user: AbstractUser | None, registro_id: int) -> dict:
        _validar_permiso_ver(user)
        registro = ConfigReteIca.objects.filter(pk=registro_id).first()
        if registro is None:
            raise ConfigReteIcaNoEncontradaError()
        return registro.serializar_api()

    @staticmethod
    def resolver(
        user: AbstractUser | None,
        *,
        tipo: str | None = None,
        referencia_id: int | None = None,
    ) -> dict:
        """Endpoint de diagnóstico: qué % aplicaría el motor."""
        from ewoa.contabilidad.services.resolver_pct_ica import (
            resolver_pct_ica,
            resolver_pct_ica_porcentaje,
            resolver_valor_por_1000_ica,
        )

        _validar_permiso_ver(user)
        tipo_norm = None
        if tipo not in (None, ""):
            tipo_norm = _validar_tipo(tipo)
        fraccion = resolver_pct_ica(tipo_norm, referencia_id)
        return {
            "tipo": tipo_norm,
            "referencia_id": referencia_id,
            "pct_ica": str(resolver_pct_ica_porcentaje(tipo_norm, referencia_id)),
            "pct_ica_fraccion": str(fraccion),
            "valor_por_1000": str(
                resolver_valor_por_1000_ica(tipo_norm, referencia_id)
            ),
            "origen": _origen_resolucion(tipo_norm, referencia_id),
        }

    @staticmethod
    @transaction.atomic
    def adicionar(user: AbstractUser | None, payload: dict) -> dict:
        if user is None or not user.has_perm("contabilidad.add_configreteica"):
            raise ConfigReteIcaPermissionError()

        tipo = _validar_tipo(payload.get("tipo"))
        referencia_id = _validar_referencia(tipo, payload.get("referencia_id"))
        pct = _parsear_pct_ica(payload.get("pct_ica"))

        if ConfigReteIca.objects.filter(
            tipo=tipo, referencia_id=referencia_id
        ).exists():
            raise ConfigReteIcaExistenteError()

        try:
            registro = ConfigReteIca.objects.create(
                tipo=tipo,
                referencia_id=referencia_id,
                pct_ica=pct,
            )
        except IntegrityError as exc:
            raise ConfigReteIcaExistenteError() from exc
        return registro.serializar_api()

    @staticmethod
    @transaction.atomic
    def modificar(user: AbstractUser | None, registro_id: int, payload: dict) -> dict:
        if user is None or not user.has_perm("contabilidad.change_configreteica"):
            raise ConfigReteIcaPermissionError(action="modificar")

        registro = ConfigReteIca.objects.filter(pk=registro_id).first()
        if registro is None:
            raise ConfigReteIcaNoEncontradaError()

        update_fields: list[str] = []
        if "pct_ica" in payload:
            registro.pct_ica = _parsear_pct_ica(payload["pct_ica"])
            update_fields.append("pct_ica")

        if "tipo" in payload or "referencia_id" in payload:
            tipo = _validar_tipo(payload.get("tipo", registro.tipo))
            referencia_id = _validar_referencia(
                tipo, payload.get("referencia_id", registro.referencia_id)
            )
            if (
                ConfigReteIca.objects.filter(tipo=tipo, referencia_id=referencia_id)
                .exclude(pk=registro.pk)
                .exists()
            ):
                raise ConfigReteIcaExistenteError()
            registro.tipo = tipo
            registro.referencia_id = referencia_id
            update_fields.extend(["tipo", "referencia_id"])

        if not update_fields:
            return registro.serializar_api()

        update_fields.append("updated_at")
        try:
            registro.save(update_fields=update_fields)
        except IntegrityError as exc:
            raise ConfigReteIcaExistenteError() from exc
        return registro.serializar_api()

    @staticmethod
    @transaction.atomic
    def eliminar(user: AbstractUser | None, registro_id: int) -> dict:
        if user is None or not user.has_perm("contabilidad.delete_configreteica"):
            raise ConfigReteIcaPermissionError(action="eliminar")
        registro = ConfigReteIca.objects.filter(pk=registro_id).first()
        if registro is None:
            raise ConfigReteIcaNoEncontradaError()
        data = registro.serializar_api()
        registro.delete()
        return data

    @staticmethod
    def delete_all(request) -> dict:
        user = request.user
        if not user.has_perm("contabilidad.delete_configreteica"):
            raise ConfigReteIcaPermissionError(action="eliminar")
        eliminados, _ = ConfigReteIca.objects.all().delete()
        return {
            "message": "Configs ReteICA eliminadas exitosamente",
            "data": {"eliminados": eliminados, "no_eliminados": 0},
        }


def _origen_resolucion(tipo: str | None, referencia_id: int | None) -> str:
    if tipo and referencia_id is not None:
        if ConfigReteIca.objects.filter(
            tipo=tipo, referencia_id=referencia_id
        ).exists():
            return "override"
    empresa = ConfigReteIcaEmpresa.objects.first()
    if empresa is not None:
        return "empresa"
    return "default_sistema"
