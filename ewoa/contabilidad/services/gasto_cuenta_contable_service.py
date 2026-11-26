"""
Servicios — gastos / cuentas contables (HU-04).
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction
from django.db.models import Q

from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_gasto_cuenta_contable import (
    GastoCuentaContableDatoRequeridoError,
    GastoCuentaContableDatosInvalidosError,
    GastoCuentaContableEnUsoError,
    GastoCuentaContableExistenteError,
    GastoCuentaContableNoEncontradaError,
    GastoCuentaContablePermissionError,
    GastoImpuestoConsumoNoConfiguradoError,
    GastoImpuestoIbuaNoConfiguradoError,
    GastoImpuestoIcuiNoConfiguradoError,
)
from ewoa.contabilidad.models.gasto_cuenta_contable import (
    EstadoConfiguracionGastoChoices,
    GastoCuentaContable,
    GastoImpuestoConsumoCuentaContable,
    GastoImpuestoIbuaCuentaContable,
    GastoImpuestoIcuiCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.errors.errores_gasto import GastoNotFoundError
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise GastoCuentaContableDatoRequeridoError(field=campo)


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_gastocuentacontable"):
        raise GastoCuentaContablePermissionError(action="consultar")


def _obtener_gasto(gasto_id: Any) -> Gasto:
    if gasto_id in (None, ""):
        raise GastoCuentaContableDatoRequeridoError(field="gasto")
    if isinstance(gasto_id, bool):
        raise GastoNotFoundError()
    try:
        pk = int(gasto_id)
    except (TypeError, ValueError) as exc:
        raise GastoNotFoundError() from exc

    gasto = Gasto.objects.filter(pk=pk).select_related("categoria").first()
    if gasto is None:
        raise GastoNotFoundError()
    if not gasto.activo:
        raise GastoCuentaContableDatosInvalidosError(
            message="El gasto está inactivo y no puede parametrizarse.",
            field="gasto",
            solution="Active el gasto en Facturación → Datos → Gastos o elija otro.",
        )
    return gasto


def _obtener_cuenta_contable(cuenta_id: Any, *, field: str) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        raise GastoCuentaContableDatoRequeridoError(field=field)
    try:
        pk = int(cuenta_id)
    except (TypeError, ValueError) as exc:
        raise PlanDeCuentasNoEncontradaError() from exc

    cuenta = PlanDeCuentas.objects.filter(pk=pk).first()
    if cuenta is None:
        raise PlanDeCuentasNoEncontradaError()
    if not cuenta.activo:
        raise PlanDeCuentasInactivaError()
    if not cuenta.es_tipo_detalle:
        raise PlanDeCuentasTipoMovimientoRequeridaError()
    return cuenta


def _obtener_cuenta_contrapartida_opcional(payload: dict) -> PlanDeCuentas | None:
    if "cuenta_contable_contrapartida" not in payload:
        return None
    valor = payload.get("cuenta_contable_contrapartida")
    if valor in (None, ""):
        return None
    return _obtener_cuenta_contable(
        valor,
        field="cuenta_contable_contrapartida",
    )


def _obtener_cuenta_iva_opcional(payload: dict) -> PlanDeCuentas | None:
    if "cuenta_contable_iva" not in payload:
        return None
    valor = payload.get("cuenta_contable_iva")
    if valor in (None, ""):
        return None
    return _obtener_cuenta_contable(valor, field="cuenta_contable_iva")


def _cargar_con_relaciones(registro_id: int) -> GastoCuentaContable:
    return GastoCuentaContable.objects.select_related(
        "gasto",
        "gasto__categoria",
        "cuenta_contable_gasto",
        "cuenta_contable_iva",
        "cuenta_contable_contrapartida",
    ).get(pk=registro_id)


def _obtener_registro(registro_id: int) -> GastoCuentaContable:
    registro = (
        GastoCuentaContable.objects.select_related(
            "gasto",
            "gasto__categoria",
            "cuenta_contable_gasto",
            "cuenta_contable_iva",
            "cuenta_contable_contrapartida",
        )
        .filter(pk=registro_id)
        .first()
    )
    if registro is None:
        raise GastoCuentaContableNoEncontradaError()
    return registro


def _serializar_fila_catalogo(gasto: Gasto, regla: GastoCuentaContable | None) -> dict:
    if regla is None:
        return {
            "gasto_id": gasto.id,
            "codigo": gasto.codigo,
            "nombre": gasto.nombre,
            "categoria_nombre": gasto.categoria_nombre,
            "activo": gasto.activo,
            "tiene_regla": False,
            "estado_configuracion": EstadoConfiguracionGastoChoices.PENDIENTE,
            "regla_id": None,
            "cuenta_contable_gasto": None,
            "cuenta_contable_gasto_cuenta": None,
            "cuenta_contable_gasto_desc": None,
            "cuenta_contable_iva": None,
            "cuenta_contable_iva_cuenta": None,
            "cuenta_contable_iva_desc": None,
            "cuenta_contable_contrapartida": None,
            "cuenta_contable_contrapartida_cuenta": None,
            "cuenta_contable_contrapartida_desc": None,
        }

    configurado = (
        regla.cuenta_contable_gasto_id is not None
        and regla.cuenta_contable_contrapartida_id is not None
    )
    return {
        "gasto_id": gasto.id,
        "codigo": gasto.codigo,
        "nombre": gasto.nombre,
        "categoria_nombre": gasto.categoria_nombre,
        "activo": gasto.activo,
        "tiene_regla": configurado,
        "estado_configuracion": (
            EstadoConfiguracionGastoChoices.CONFIGURADO
            if configurado
            else EstadoConfiguracionGastoChoices.PENDIENTE
        ),
        "regla_id": regla.id,
        "cuenta_contable_gasto": regla.cuenta_contable_gasto_id,
        "cuenta_contable_gasto_cuenta": regla.cuenta_contable_gasto_cuenta,
        "cuenta_contable_gasto_desc": regla.cuenta_contable_gasto_desc,
        "cuenta_contable_iva": regla.cuenta_contable_iva_id,
        "cuenta_contable_iva_cuenta": regla.cuenta_contable_iva_cuenta or None,
        "cuenta_contable_iva_desc": regla.cuenta_contable_iva_desc or None,
        "cuenta_contable_contrapartida": regla.cuenta_contable_contrapartida_id,
        "cuenta_contable_contrapartida_cuenta": (
            regla.cuenta_contable_contrapartida_cuenta or None
        ),
        "cuenta_contable_contrapartida_desc": (
            regla.cuenta_contable_contrapartida_desc or None
        ),
    }


class GastoCuentaContableService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def obtener(user: AbstractUser, registro_id: int) -> GastoCuentaContable:
        _validar_permiso_ver(user)
        return _obtener_registro(registro_id)

    @staticmethod
    def listar_catalogo(user: AbstractUser, params: dict | None = None) -> list[dict]:
        """
        Catálogo de gastos con semáforo de configuración contable.
        """
        _validar_permiso_ver(user)
        params = params or {}

        qs = Gasto.objects.select_related("categoria").order_by("nombre", "codigo")

        search = str(params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(codigo__icontains=search)
                | Q(nombre__icontains=search)
                | Q(categoria__nombre__icontains=search)
            )

        activo = params.get("activo")
        if activo is not None and str(activo).strip() != "":
            val = str(activo).strip().lower()
            if val in ("true", "1", "si", "sí"):
                qs = qs.filter(activo=True)
            elif val in ("false", "0", "no"):
                qs = qs.filter(activo=False)

        reglas = {
            r.gasto_id: r
            for r in GastoCuentaContable.objects.select_related(
                "cuenta_contable_gasto",
                "cuenta_contable_iva",
                "cuenta_contable_contrapartida",
            )
        }

        filas = [_serializar_fila_catalogo(g, reglas.get(g.id)) for g in qs]

        estado = str(params.get("estado_configuracion") or "").strip().upper()
        if estado in {
            EstadoConfiguracionGastoChoices.CONFIGURADO,
            EstadoConfiguracionGastoChoices.PENDIENTE,
        }:
            filas = [f for f in filas if f["estado_configuracion"] == estado]

        tiene_regla = params.get("tiene_regla")
        if tiene_regla is not None and str(tiene_regla).strip() != "":
            val = str(tiene_regla).strip().lower()
            if val in ("true", "1", "si", "sí"):
                filas = [f for f in filas if f["tiene_regla"]]
            elif val in ("false", "0", "no"):
                filas = [f for f in filas if not f["tiene_regla"]]

        return filas

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> GastoCuentaContable:
        if validar_permiso and (
            user is None or not user.has_perm("contabilidad.add_gastocuentacontable")
        ):
            raise GastoCuentaContablePermissionError()

        for campo in ("gasto", "cuenta_contable_gasto"):
            _campo_requerido(payload, campo)

        gasto = _obtener_gasto(payload["gasto"])
        cuenta_gasto = _obtener_cuenta_contable(
            payload["cuenta_contable_gasto"],
            field="cuenta_contable_gasto",
        )
        cuenta_iva = _obtener_cuenta_iva_opcional(payload)
        cuenta_contrapartida = _obtener_cuenta_contrapartida_opcional(payload)

        if GastoCuentaContable.objects.filter(gasto=gasto).exists():
            raise GastoCuentaContableExistenteError()

        try:
            registro = GastoCuentaContable.objects.create(
                gasto=gasto,
                cuenta_contable_gasto=cuenta_gasto,
                cuenta_contable_iva=cuenta_iva,
                cuenta_contable_contrapartida=cuenta_contrapartida,
            )
        except IntegrityError as exc:
            raise GastoCuentaContableExistenteError() from exc
        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def modificar(  # pylint: disable=too-many-branches
        user: AbstractUser | None,
        registro_id: int,
        payload: dict,
    ) -> GastoCuentaContable:
        if user is None or not user.has_perm("contabilidad.change_gastocuentacontable"):
            raise GastoCuentaContablePermissionError(action="modificar")

        registro = _obtener_registro(registro_id)
        update_fields: list[str] = []

        if "cuenta_contable_gasto" in payload:
            registro.cuenta_contable_gasto = _obtener_cuenta_contable(
                payload["cuenta_contable_gasto"],
                field="cuenta_contable_gasto",
            )
            update_fields.append("cuenta_contable_gasto")

        if "cuenta_contable_iva" in payload:
            valor = payload.get("cuenta_contable_iva")
            if valor in (None, ""):
                registro.cuenta_contable_iva = None
            else:
                registro.cuenta_contable_iva = _obtener_cuenta_contable(
                    valor,
                    field="cuenta_contable_iva",
                )
            update_fields.append("cuenta_contable_iva")

        if "cuenta_contable_contrapartida" in payload:
            valor = payload.get("cuenta_contable_contrapartida")
            if valor in (None, ""):
                registro.cuenta_contable_contrapartida = None
            else:
                registro.cuenta_contable_contrapartida = _obtener_cuenta_contable(
                    valor,
                    field="cuenta_contable_contrapartida",
                )
            update_fields.append("cuenta_contable_contrapartida")

        if "gasto" in payload and payload["gasto"] not in (None, ""):
            nuevo_gasto = _obtener_gasto(payload["gasto"])
            if nuevo_gasto.id != registro.gasto_id:
                if GastoCuentaContable.objects.filter(gasto=nuevo_gasto).exists():
                    raise GastoCuentaContableExistenteError()
                registro.gasto = nuevo_gasto
                update_fields.append("gasto")

        if not update_fields:
            return _cargar_con_relaciones(registro.pk)

        update_fields.append("updated_at")
        try:
            registro.save(update_fields=update_fields)
        except IntegrityError as exc:
            raise GastoCuentaContableExistenteError() from exc
        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def eliminar(user: AbstractUser | None, registro: GastoCuentaContable) -> None:
        if user is None or not user.has_perm("contabilidad.delete_gastocuentacontable"):
            raise GastoCuentaContablePermissionError(action="eliminar")

        if GastoCuentaContableService._registro_en_uso(registro):
            raise GastoCuentaContableEnUsoError()
        registro.delete()

    @staticmethod
    def _registro_en_uso(registro: GastoCuentaContable) -> bool:
        # Las líneas viven en GastoDocumento → Gasto, no como FK a esta parametrización.
        if GastoDocumento.objects.filter(gasto_id=registro.gasto_id).exists():
            return True
        for relacion in GastoCuentaContable._meta.related_objects:
            manager = getattr(registro, relacion.get_accessor_name(), None)
            if manager is not None and hasattr(manager, "exists") and manager.exists():
                return True
        return False

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        if not user.has_perm("contabilidad.delete_gastocuentacontable"):
            raise GastoCuentaContablePermissionError(action="eliminar")

        if not GastoCuentaContable.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        eliminados = 0
        no_eliminados = 0
        for registro in GastoCuentaContable.objects.all().iterator():
            if GastoCuentaContableService._registro_en_uso(registro):
                no_eliminados += 1
                continue
            registro.delete()
            eliminados += 1
        return {"eliminados": eliminados, "no_eliminados": no_eliminados}

    @staticmethod
    def delete_all(request) -> dict:
        resultado = GastoCuentaContableService.eliminar_todos(user=request.user)
        return {
            "message": (
                "Las configuraciones contables de gastos se eliminaron correctamente"
            ),
            "data": resultado,
        }


class GastoImpuestoConsumoCuentaContableService:
    """
    Singleton RN-13: una sola cuenta global de impuesto al consumo.
    """

    @staticmethod
    def obtener(user: AbstractUser | None) -> GastoImpuestoConsumoCuentaContable:
        _validar_permiso_ver(user)
        registro = (
            GastoImpuestoConsumoCuentaContable.objects.select_related("cuenta_contable")
            .order_by("id")
            .first()
        )
        if registro is None:
            raise GastoImpuestoConsumoNoConfiguradoError()
        return registro

    @staticmethod
    def obtener_opcional() -> GastoImpuestoConsumoCuentaContable | None:
        return (
            GastoImpuestoConsumoCuentaContable.objects.select_related("cuenta_contable")
            .order_by("id")
            .first()
        )

    @staticmethod
    @atomic_tenant
    def guardar(
        user: AbstractUser | None,
        payload: dict,
    ) -> GastoImpuestoConsumoCuentaContable:
        if user is None or (
            not user.has_perm("contabilidad.add_gastocuentacontable")
            and not user.has_perm("contabilidad.change_gastocuentacontable")
        ):
            raise GastoCuentaContablePermissionError(action="modificar")

        _campo_requerido(payload, "cuenta_contable")
        cuenta = _obtener_cuenta_contable(
            payload["cuenta_contable"],
            field="cuenta_contable",
        )

        existentes = list(
            GastoImpuestoConsumoCuentaContable.objects.select_for_update().order_by(
                "id"
            )
        )
        if not existentes:
            registro = GastoImpuestoConsumoCuentaContable.objects.create(
                cuenta_contable=cuenta,
                registro_unico=True,
            )
        else:
            registro = existentes[0]
            registro.cuenta_contable = cuenta
            registro.registro_unico = True
            registro.save(
                update_fields=["cuenta_contable", "registro_unico", "updated_at"]
            )
            if len(existentes) > 1:
                GastoImpuestoConsumoCuentaContable.objects.exclude(
                    pk=registro.pk
                ).delete()

        return GastoImpuestoConsumoCuentaContable.objects.select_related(
            "cuenta_contable"
        ).get(pk=registro.pk)

    @staticmethod
    @atomic_tenant
    def eliminar(user: AbstractUser | None) -> None:
        if user is None or not user.has_perm("contabilidad.delete_gastocuentacontable"):
            raise GastoCuentaContablePermissionError(action="eliminar")
        GastoImpuestoConsumoCuentaContable.objects.all().delete()


class _GastoImpuestoGlobalCuentaContableServiceBase:
    _model: type
    _error_no_configurado: type

    @classmethod
    def obtener(cls, user: AbstractUser | None):
        _validar_permiso_ver(user)
        registro = (
            cls._model.objects.select_related("cuenta_contable").order_by("id").first()
        )
        if registro is None:
            raise cls._error_no_configurado()
        return registro

    @classmethod
    def obtener_opcional(cls):
        return (
            cls._model.objects.select_related("cuenta_contable").order_by("id").first()
        )

    @classmethod
    @atomic_tenant
    def guardar(cls, user: AbstractUser | None, payload: dict):
        if user is None or (
            not user.has_perm("contabilidad.add_gastocuentacontable")
            and not user.has_perm("contabilidad.change_gastocuentacontable")
        ):
            raise GastoCuentaContablePermissionError(action="modificar")

        _campo_requerido(payload, "cuenta_contable")
        cuenta = _obtener_cuenta_contable(
            payload["cuenta_contable"],
            field="cuenta_contable",
        )

        existentes = list(cls._model.objects.select_for_update().order_by("id"))
        if not existentes:
            registro = cls._model.objects.create(
                cuenta_contable=cuenta,
                registro_unico=True,
            )
        else:
            registro = existentes[0]
            registro.cuenta_contable = cuenta
            registro.registro_unico = True
            registro.save(
                update_fields=["cuenta_contable", "registro_unico", "updated_at"]
            )
            if len(existentes) > 1:
                cls._model.objects.exclude(pk=registro.pk).delete()

        return cls._model.objects.select_related("cuenta_contable").get(pk=registro.pk)

    @classmethod
    @atomic_tenant
    def eliminar(cls, user: AbstractUser | None) -> None:
        if user is None or not user.has_perm("contabilidad.delete_gastocuentacontable"):
            raise GastoCuentaContablePermissionError(action="eliminar")
        cls._model.objects.all().delete()


class GastoImpuestoIcuiCuentaContableService(
    _GastoImpuestoGlobalCuentaContableServiceBase
):
    _model = GastoImpuestoIcuiCuentaContable
    _error_no_configurado = GastoImpuestoIcuiNoConfiguradoError


class GastoImpuestoIbuaCuentaContableService(
    _GastoImpuestoGlobalCuentaContableServiceBase
):
    _model = GastoImpuestoIbuaCuentaContable
    _error_no_configurado = GastoImpuestoIbuaNoConfiguradoError
