"""Servicios — grupos producto / retenciones / cuentas contables."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.contabilidad.constants.regla_documento_soporte import (
    regla_documento_soporte as payload_regla_documento_soporte,
)
from ewoa.contabilidad.errors.errores_contabilidad import (
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.errors.errores_tipo_inventario_retencion_cuenta_contable import (
    TipoInventarioRetencionCuentaContableDatoRequeridoError,
    TipoInventarioRetencionCuentaContableDatosInvalidosError,
    TipoInventarioRetencionCuentaContableEnUsoError,
    TipoInventarioRetencionCuentaContableNoEncontradaError,
    TipoInventarioRetencionCuentaContablePermissionError,
)
from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_inventario_retencion_cuenta_contable import (
    CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO,
    CUENTAS_API,
    TEXTO_REGLA_NOTAS_RETENCION,
    TipoInventarioRetencionCuentaContable,
)
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_grupo import GrupoInactivoError, GrupoNotFoundError
from ewoa.inventory.models.grupo import Grupo

_CUENTA_RELACIONES = list(CUENTAS_API)


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.view_tipoinventarioretencioncuentacontable"
    ):
        raise TipoInventarioRetencionCuentaContablePermissionError(action="consultar")


def _validar_clase_documento(clase: Any) -> int:
    if clase in (None, ""):
        raise TipoInventarioRetencionCuentaContableDatoRequeridoError(
            field="clase_documento"
        )
    if isinstance(clase, bool):
        raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
            message="El tipo de documento seleccionado no es válido.",
            field="clase_documento",
        )
    try:
        valor = int(clase)
    except (TypeError, ValueError) as exc:
        raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
            message="El tipo de documento seleccionado no es válido.",
            field="clase_documento",
        ) from exc
    if valor not in CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO:
        raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
            message=(
                "Solo se parametrizan Factura Venta y Factura Compra. "
                "Documento Soporte y su Nota de Ajuste heredan las mismas "
                "reglas y cuentas de Factura Compra. Las Notas Crédito y "
                "Débito (venta o compra) heredan las cuentas de Factura "
                "Venta o Factura Compra."
            ),
            field="clase_documento",
            solution=(
                "Configure Factura Venta o Factura Compra. Documento Soporte "
                "y las notas NC/ND usarán automáticamente las cuentas del "
                "documento base."
            ),
        )
    return valor


def _mapear_cuentas_detalle(cuenta_ids: set[int]) -> dict[int, PlanDeCuentas]:
    """Una sola query + validación de detalle/activo (evita N+1 por ítem)."""
    if not cuenta_ids:
        return {}
    encontradas = {c.pk: c for c in PlanDeCuentas.objects.filter(pk__in=cuenta_ids)}
    for cid in cuenta_ids:
        cuenta = encontradas.get(cid)
        if cuenta is None:
            raise PlanDeCuentasNoEncontradaError()
        if not cuenta.activo:
            raise PlanDeCuentasInactivaError()
        if not cuenta.es_tipo_detalle:
            raise PlanDeCuentasTipoMovimientoRequeridaError()
    return encontradas


def _validar_grupos_producto(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list) or not items:
        raise TipoInventarioRetencionCuentaContableDatoRequeridoError(
            field="grupos_producto"
        )

    filas_crudas: list[dict] = []
    grupo_ids: set[int] = set()
    concepto_ids: set[int] = set()
    cuenta_ids: set[int] = set()

    for item in items:
        if not isinstance(item, dict):
            raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
                message="Los grupos de producto no son válidos.",
                field="grupos_producto",
            )
        grupo_raw = item.get("grupo_producto")
        if grupo_raw in (None, ""):
            raise TipoInventarioRetencionCuentaContableDatoRequeridoError(
                field="grupo_producto"
            )
        try:
            grupo_id = int(grupo_raw)
        except (TypeError, ValueError) as exc:
            raise GrupoNotFoundError() from exc
        grupo_ids.add(grupo_id)

        concepto_raw = item.get("concepto_retencion")
        concepto_id = None
        if concepto_raw not in (None, ""):
            try:
                concepto_id = int(concepto_raw)
            except (TypeError, ValueError) as exc:
                raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
                    message="El concepto de retención seleccionado no es válido.",
                    field="concepto_retencion",
                    solution="Elija un concepto de la lista oficial del administrador.",
                ) from exc
            concepto_ids.add(concepto_id)

        cuentas_raw: dict[str, int | None] = {}
        for api_key in CUENTAS_API:
            raw = item.get(api_key)
            if raw in (None, ""):
                cuentas_raw[api_key] = None
                continue
            try:
                cid = int(raw)
            except (TypeError, ValueError) as exc:
                raise PlanDeCuentasNoEncontradaError() from exc
            cuentas_raw[api_key] = cid
            cuenta_ids.add(cid)

        filas_crudas.append(
            {
                "grupo_id": grupo_id,
                "concepto_id": concepto_id,
                "cuentas_raw": cuentas_raw,
            }
        )

    grupos = {g.pk: g for g in Grupo.objects.filter(pk__in=grupo_ids)}
    conceptos = {c.pk: c for c in ConceptoRetencion.objects.filter(pk__in=concepto_ids)}
    cuentas = _mapear_cuentas_detalle(cuenta_ids)

    vistos: set[int] = set()
    resultado: list[dict[str, Any]] = []
    for fila in filas_crudas:
        grupo = grupos.get(fila["grupo_id"])
        if grupo is None:
            raise GrupoNotFoundError()
        if not grupo.activo:
            raise GrupoInactivoError()
        if grupo.pk in vistos:
            raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
                message="Hay grupos de producto repetidos en la misma configuración.",
                field="grupos_producto",
            )
        vistos.add(grupo.pk)

        concepto = None
        if fila["concepto_id"] is not None:
            concepto = conceptos.get(fila["concepto_id"])
            if concepto is None:
                raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
                    message="El concepto de retención seleccionado no es válido.",
                    field="concepto_retencion",
                    solution="Elija un concepto de la lista oficial del administrador.",
                )

        cuentas_modelo: dict[str, PlanDeCuentas | None] = {
            api_key: (cuentas[cid] if cid is not None else None)
            for api_key, cid in fila["cuentas_raw"].items()
        }
        if concepto is None and not any(
            cuenta is not None for cuenta in cuentas_modelo.values()
        ):
            raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
                message=(
                    "Debe indicar concepto de retención o al menos una cuenta contable."
                ),
                field="grupos_producto",
            )

        resultado.append(
            {
                "grupo": grupo,
                "concepto_retencion": concepto,
                "cuentas": cuentas_modelo,
            }
        )
    return resultado


def _queryset_con_relaciones():
    return TipoInventarioRetencionCuentaContable.objects.select_related(
        "grupo",
        "concepto_retencion",
        *_CUENTA_RELACIONES,
    )


def _cargar_grupo(clase_documento: int) -> list[TipoInventarioRetencionCuentaContable]:
    return list(
        _queryset_con_relaciones()
        .filter(clase_documento=clase_documento)
        .order_by("grupo__descripcion")
    )


def _serializar_grupo(
    clase_documento: int,
    registros: list[TipoInventarioRetencionCuentaContable],
) -> dict:
    if not registros:
        raise TipoInventarioRetencionCuentaContableNoEncontradaError()
    return TipoInventarioRetencionCuentaContable.serializar_grupo(
        clase_documento,
        registros,
    )


def _resolver_clase_documento(registro_id: int) -> int:
    """
    El identificador en la URL es la clase de documento del grupo
    (``id = clase_documento``: FV=1, FC=4). No se interpreta como pk de fila.
    """
    if registro_id in CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO:
        return registro_id
    raise TipoInventarioRetencionCuentaContableNoEncontradaError()


def _persistir_configuracion(
    clase_documento: int,
    grupos_validados: list[dict[str, Any]],
) -> dict:
    grupos_ids = {item["grupo"].pk for item in grupos_validados}

    existentes = list(
        TipoInventarioRetencionCuentaContable.objects.filter(
            clase_documento=clase_documento
        )
    )
    en_uso = DeleteAllService.get_records_in_use(TipoInventarioRetencionCuentaContable)
    for registro in existentes:
        if registro.grupo_id not in grupos_ids:
            if registro.pk in en_uso:
                raise TipoInventarioRetencionCuentaContableEnUsoError()
            registro.delete()

    for item in grupos_validados:
        defaults = {
            "concepto_retencion": item["concepto_retencion"],
            **item["cuentas"],
        }
        TipoInventarioRetencionCuentaContable.objects.update_or_create(
            clase_documento=clase_documento,
            grupo=item["grupo"],
            defaults=defaults,
        )

    registros = _cargar_grupo(clase_documento)
    return _serializar_grupo(clase_documento, registros)


class TipoInventarioRetencionCuentaContableService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def listar_clases_documento() -> list[dict[str, Any]]:
        return sorted(
            [
                {
                    "value": clase,
                    "text": TipoDocumentoConstants.get_clase_documento_display(clase),
                }
                for clase in CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO
            ],
            key=lambda item: str(item["text"]).lower(),
        )

    @staticmethod
    def regla_notas_retencion() -> dict[str, Any]:
        """Texto fijo informativo NC/ND (sin campo editable para el usuario)."""
        return {
            "texto": TEXTO_REGLA_NOTAS_RETENCION,
            "nc_invierte_naturaleza": True,
            "nd_repite_naturaleza": True,
            "hereda_cuenta_de": ["Factura Venta", "Factura Compra"],
        }

    @staticmethod
    def regla_documento_soporte() -> dict[str, Any]:
        return payload_regla_documento_soporte()

    @staticmethod
    def listar_grupos(
        user: AbstractUser,
        *,
        clase_documento: int | None = None,
    ) -> list[dict]:
        _validar_permiso_ver(user)
        qs = _queryset_con_relaciones().filter(
            clase_documento__in=CLASES_DOCUMENTO_RETENCION_TIPO_INVENTARIO
        )
        if clase_documento is not None:
            _validar_clase_documento(clase_documento)
            qs = qs.filter(clase_documento=clase_documento)

        registros = list(qs.order_by("clase_documento", "grupo__descripcion"))
        agrupados: dict[int, list[TipoInventarioRetencionCuentaContable]] = {}
        for registro in registros:
            agrupados.setdefault(registro.clase_documento, []).append(registro)

        return [
            TipoInventarioRetencionCuentaContable.serializar_grupo(clase, items)
            for clase, items in sorted(agrupados.items())
        ]

    @staticmethod
    def obtener(user: AbstractUser, registro_id: int) -> dict:
        _validar_permiso_ver(user)
        clase_documento = _resolver_clase_documento(registro_id)
        registros = _cargar_grupo(clase_documento)
        return _serializar_grupo(clase_documento, registros)

    @staticmethod
    @transaction.atomic
    def guardar_configuracion(
        user: AbstractUser | None,
        payload: dict,
    ) -> dict:
        if user is None or not user.has_perm(
            "contabilidad.add_tipoinventarioretencioncuentacontable"
        ):
            raise TipoInventarioRetencionCuentaContablePermissionError()

        clase_documento = _validar_clase_documento(payload.get("clase_documento"))
        grupos_validados = _validar_grupos_producto(payload.get("grupos_producto"))
        return _persistir_configuracion(clase_documento, grupos_validados)

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser | None,
        registro_id: int,
        payload: dict,
    ) -> dict:
        if user is None or not user.has_perm(
            "contabilidad.change_tipoinventarioretencioncuentacontable"
        ):
            raise TipoInventarioRetencionCuentaContablePermissionError(
                action="modificar"
            )

        clase_documento = _resolver_clase_documento(registro_id)
        if "clase_documento" in payload:
            nueva = _validar_clase_documento(payload["clase_documento"])
            if nueva != clase_documento:
                raise TipoInventarioRetencionCuentaContableDatosInvalidosError(
                    message="No se puede cambiar la clase de documento al modificar.",
                    field="clase_documento",
                )

        grupos_validados = _validar_grupos_producto(payload.get("grupos_producto"))
        return _persistir_configuracion(clase_documento, grupos_validados)

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser | None,
        registro_id: int,
    ) -> dict:
        if user is None or not user.has_perm(
            "contabilidad.delete_tipoinventarioretencioncuentacontable"
        ):
            raise TipoInventarioRetencionCuentaContablePermissionError(
                action="eliminar"
            )

        clase_documento = _resolver_clase_documento(registro_id)
        registros = _cargar_grupo(clase_documento)
        datos = _serializar_grupo(clase_documento, registros)

        en_uso = DeleteAllService.get_records_in_use(
            TipoInventarioRetencionCuentaContable
        )
        for registro in registros:
            if registro.pk in en_uso:
                raise TipoInventarioRetencionCuentaContableEnUsoError()
            registro.delete()

        return datos

    @staticmethod
    def eliminar_todos(user: AbstractUser | None, request=None) -> dict[str, int]:
        if user is None or not user.has_perm(
            "contabilidad.delete_tipoinventarioretencioncuentacontable"
        ):
            raise TipoInventarioRetencionCuentaContablePermissionError(
                action="eliminar"
            )

        resultado = DeleteAllService.delete_all_safe(
            TipoInventarioRetencionCuentaContable,
            user=user,
            permission_name="contabilidad.delete_tipoinventarioretencioncuentacontable",
            model_name_plural="grupos producto retenciones cuentas contables",
            request=request,
        )
        return resultado["data"]

    @staticmethod
    def delete_all(request) -> dict:
        resultado = TipoInventarioRetencionCuentaContableService.eliminar_todos(
            user=request.user,
            request=request,
        )
        return {
            "message": (
                "Grupos de producto - Retenciones - Cuentas Contables "
                "eliminadas exitosamente"
            ),
            "data": resultado,
        }
