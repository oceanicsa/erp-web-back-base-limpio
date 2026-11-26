"""Servicios — formas de pago / cuentas contables."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.contabilidad.constants.regla_documento_soporte import (
    regla_documento_soporte as payload_regla_documento_soporte,
)
from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_forma_pago_cuenta_contable import (
    FormaPagoCuentaContableDatoRequeridoError,
    FormaPagoCuentaContableDatosInvalidosError,
    FormaPagoCuentaContableEnUsoError,
    FormaPagoCuentaContableExistenteError,
    FormaPagoCuentaContableNoEncontradaError,
    FormaPagoCuentaContablePermissionError,
)
from ewoa.contabilidad.models.forma_pago_cuenta_contable import (
    CLASES_FORMA_PAGO_PARAMETRIZABLES,
    TEXTO_REGLA_NOTAS_FORMA_PAGO,
    FormaPagoCuentaContable,
    naturaleza_movimiento_desc,
    naturaleza_movimiento_por_clase,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_forma_pago import (
    FormaPagoInactiveError,
    FormaPagoNotFoundError,
)
from ewoa.inventory.models.forma_pago import FormaDePago


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise FormaPagoCuentaContableDatoRequeridoError(field=campo)


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_formapagocuentacontable"):
        raise FormaPagoCuentaContablePermissionError(action="consultar")


def _obtener_forma_pago(forma_pago_id: Any) -> FormaDePago:
    if forma_pago_id in (None, ""):
        raise FormaPagoCuentaContableDatoRequeridoError(field="forma_pago")
    if isinstance(forma_pago_id, bool):
        raise FormaPagoNotFoundError()
    try:
        pk = int(forma_pago_id)
    except (TypeError, ValueError) as exc:
        raise FormaPagoNotFoundError() from exc

    forma = FormaDePago.objects.filter(pk=pk).first()
    if forma is None:
        raise FormaPagoNotFoundError()
    if not forma.activo:
        raise FormaPagoInactiveError()
    return forma


def _obtener_cuenta_contable(cuenta_id: Any) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        raise FormaPagoCuentaContableDatoRequeridoError(field="cuenta_contable")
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


def _validar_clase_documento(valor: Any) -> int:
    if valor in (None, ""):
        raise FormaPagoCuentaContableDatoRequeridoError(field="clase_documento")
    if isinstance(valor, bool):
        raise FormaPagoCuentaContableDatosInvalidosError()
    try:
        clase = int(valor)
    except (TypeError, ValueError) as exc:
        raise FormaPagoCuentaContableDatosInvalidosError() from exc

    if clase not in CLASES_FORMA_PAGO_PARAMETRIZABLES:
        raise FormaPagoCuentaContableDatosInvalidosError(
            message=(
                "Solo se parametrizan Factura Venta y Factura Compra. "
                "Documento Soporte hereda las mismas reglas y cuentas de "
                "Factura Compra. Las Notas Crédito/Débito heredan la cuenta "
                "del documento base."
            ),
            field="clase_documento",
            solution=(
                "Configure la cuenta en Factura Venta o Factura Compra. "
                "Documento Soporte y las notas usarán esa cuenta "
                "automáticamente."
            ),
        )
    if naturaleza_movimiento_por_clase(clase) is None:
        raise FormaPagoCuentaContableDatosInvalidosError(
            message=(
                "El tipo de documento seleccionado no puede usarse en " "contabilidad."
            ),
            field="clase_documento",
            solution="Elija otro tipo de documento de la lista disponible.",
        )
    return clase


def _validar_unicidad(
    forma_pago: FormaDePago,
    clase_documento: int,
    *,
    exclude_id: int | None = None,
) -> None:
    qs = FormaPagoCuentaContable.objects.filter(
        forma_pago=forma_pago,
        clase_documento=clase_documento,
    )
    if exclude_id is not None:
        qs = qs.exclude(pk=exclude_id)
    if qs.exists():
        raise FormaPagoCuentaContableExistenteError()


def _cargar_con_relaciones(registro_id: int) -> FormaPagoCuentaContable:
    return FormaPagoCuentaContable.objects.select_related(
        "forma_pago",
        "cuenta_contable",
    ).get(pk=registro_id)


def _obtener_registro(registro_id: int) -> FormaPagoCuentaContable:
    registro = (
        FormaPagoCuentaContable.objects.select_related(
            "forma_pago",
            "cuenta_contable",
        )
        .filter(pk=registro_id)
        .first()
    )
    if registro is None:
        raise FormaPagoCuentaContableNoEncontradaError()
    return registro


class FormaPagoCuentaContableService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def listar_clases_documento() -> list[dict]:
        items = []
        for clase in sorted(CLASES_FORMA_PAGO_PARAMETRIZABLES):
            nat = naturaleza_movimiento_por_clase(clase)
            if nat is None:
                continue
            items.append(
                {
                    "value": clase,
                    "text": TipoDocumentoConstants.get_clase_documento_display(clase),
                    "naturaleza": nat,
                    "naturaleza_desc": naturaleza_movimiento_desc(clase),
                    "parametrizable": True,
                }
            )
        return sorted(items, key=lambda x: str(x["text"]).lower())

    @staticmethod
    def regla_notas_forma_pago() -> dict:
        """Texto fijo informativo NC/ND (sin campo editable para el usuario)."""
        return {
            "texto": TEXTO_REGLA_NOTAS_FORMA_PAGO,
            "nc_invierte_naturaleza": True,
            "nd_repite_naturaleza": True,
            "hereda_cuenta_de": ["Factura Venta", "Factura Compra"],
        }

    @staticmethod
    def regla_documento_soporte() -> dict:
        return payload_regla_documento_soporte()

    @staticmethod
    def obtener(user: AbstractUser, registro_id: int) -> FormaPagoCuentaContable:
        _validar_permiso_ver(user)
        return _obtener_registro(registro_id)

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> FormaPagoCuentaContable:
        if validar_permiso and (
            user is None
            or not user.has_perm("contabilidad.add_formapagocuentacontable")
        ):
            raise FormaPagoCuentaContablePermissionError()

        for campo in ("forma_pago", "clase_documento", "cuenta_contable"):
            _campo_requerido(payload, campo)

        forma_pago = _obtener_forma_pago(payload["forma_pago"])
        clase_documento = _validar_clase_documento(payload["clase_documento"])
        cuenta_contable = _obtener_cuenta_contable(payload["cuenta_contable"])
        _validar_unicidad(forma_pago, clase_documento)

        try:
            registro = FormaPagoCuentaContable.objects.create(
                forma_pago=forma_pago,
                clase_documento=clase_documento,
                cuenta_contable=cuenta_contable,
            )
        except IntegrityError as exc:
            raise FormaPagoCuentaContableExistenteError() from exc
        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser | None,
        registro_id: int,
        payload: dict,
    ) -> FormaPagoCuentaContable:
        if user is None or not user.has_perm(
            "contabilidad.change_formapagocuentacontable"
        ):
            raise FormaPagoCuentaContablePermissionError(action="modificar")

        registro = _obtener_registro(registro_id)

        update_fields: list[str] = []

        if "cuenta_contable" in payload:
            registro.cuenta_contable = _obtener_cuenta_contable(
                payload["cuenta_contable"]
            )
            update_fields.append("cuenta_contable")

        if not update_fields:
            return _cargar_con_relaciones(registro.pk)

        update_fields.append("updated_at")
        try:
            registro.save(update_fields=update_fields)
        except IntegrityError as exc:
            raise FormaPagoCuentaContableExistenteError() from exc
        return _cargar_con_relaciones(registro.pk)

    @staticmethod
    @transaction.atomic
    def eliminar(user: AbstractUser | None, registro: FormaPagoCuentaContable) -> None:
        if user is None or not user.has_perm(
            "contabilidad.delete_formapagocuentacontable"
        ):
            raise FormaPagoCuentaContablePermissionError(action="eliminar")

        if FormaPagoCuentaContableService._registro_en_uso(registro):
            raise FormaPagoCuentaContableEnUsoError()

        registro.delete()

    @staticmethod
    def _registro_en_uso(registro: FormaPagoCuentaContable) -> bool:
        for relacion in FormaPagoCuentaContable._meta.related_objects:
            manager = getattr(registro, relacion.get_accessor_name(), None)
            if manager is not None and manager.exists():
                return True
        return False

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        if not user.has_perm("contabilidad.delete_formapagocuentacontable"):
            raise FormaPagoCuentaContablePermissionError(action="eliminar")

        if not FormaPagoCuentaContable.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        eliminados = 0
        no_eliminados = 0
        for registro in FormaPagoCuentaContable.objects.all().iterator():
            if FormaPagoCuentaContableService._registro_en_uso(registro):
                no_eliminados += 1
                continue
            registro.delete()
            eliminados += 1

        return {"eliminados": eliminados, "no_eliminados": no_eliminados}

    @staticmethod
    def delete_all(request) -> dict:
        resultado = FormaPagoCuentaContableService.eliminar_todos(user=request.user)
        return {
            "message": (
                "Las configuraciones de formas de pago se eliminaron correctamente"
            ),
            "data": resultado,
        }
