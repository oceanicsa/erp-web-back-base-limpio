"""Servicios — definición de cierres contables."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.errors.errores_cierre_contable import (
    CierreContableCuentaCierreConflictoError,
    CierreContableDatoRequeridoError,
    CierreContableDatosInvalidosError,
    CierreContableEnUsoError,
    CierreContableExistenteError,
    CierreContableNoEncontradoError,
    CierreContablePermissionError,
    CierreContableTipoComprobanteNoDefinidoError,
    CierreContableTipoComprobanteNoPermitidoError,
)
from ewoa.contabilidad.errors.errores_contabilidad import (
    ContabilidadError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.models.cierre_contable import (
    CierreContable,
    CierreContableCuentaCerrar,
)
from ewoa.contabilidad.models.cierre_contable_generacion import (
    CierreContableGeneracion,
    CierreContableGeneracionEstado,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.serializers.cierre_contable import CierreContableSerializer
from ewoa.core.utils.validators import normalizar_descripcion

_MAX_DESCRIPCION = 250


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload:
        raise CierreContableDatoRequeridoError(field=campo)
    valor = payload[campo]
    if valor is None:
        raise CierreContableDatoRequeridoError(field=campo)
    if campo != "cuentas_contables_cerrar" and valor == "":
        raise CierreContableDatoRequeridoError(field=campo)


def _validar_permiso_adicionar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.add_cierrecontable"):
        raise CierreContablePermissionError()


def _validar_permiso_modificar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.change_cierrecontable"):
        raise CierreContablePermissionError(action="modificar")


def _validar_permiso_eliminar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.delete_cierrecontable"):
        raise CierreContablePermissionError(action="eliminar")


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_cierrecontable"):
        raise CierreContablePermissionError(action="consultar")


def _validar_descripcion(payload: dict, *, exclude_id: int | None = None) -> str:
    _campo_requerido(payload, "descripcion")
    raw = str(payload["descripcion"]).strip()
    if not raw:
        raise CierreContableDatoRequeridoError(field="descripcion")
    if len(raw) > _MAX_DESCRIPCION:
        raise CierreContableDatosInvalidosError(
            "Ancho de la descripción mayor al permitido.",
            field="descripcion",
        )
    descripcion = normalizar_descripcion(raw) or raw
    if len(descripcion) > _MAX_DESCRIPCION:
        raise CierreContableDatosInvalidosError(
            "Ancho de la descripción mayor al permitido.",
            field="descripcion",
        )
    qs = CierreContable.objects.filter(descripcion=descripcion)
    if exclude_id is not None:
        qs = qs.exclude(pk=exclude_id)
    if qs.exists():
        raise CierreContableExistenteError()
    return descripcion


def _obtener_cuenta_activa(
    cuenta_id: Any,
    *,
    campo_requerido: str | None = None,
) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        if campo_requerido:
            raise CierreContableDatoRequeridoError(field=campo_requerido)
        raise PlanDeCuentasNoEncontradaError()
    if isinstance(cuenta_id, bool):
        raise PlanDeCuentasNoEncontradaError()
    try:
        pk = int(cuenta_id)
    except (TypeError, ValueError) as exc:
        raise PlanDeCuentasNoEncontradaError() from exc

    cuenta = PlanDeCuentas.objects.filter(pk=pk).first()
    if cuenta is None:
        raise PlanDeCuentasNoEncontradaError()
    if not cuenta.activo:
        raise PlanDeCuentasInactivaError()
    return cuenta


def _validar_tercero_opcional(tercero_id: Any) -> Tercero | None:
    if tercero_id in (None, ""):
        return None
    try:
        pk = int(tercero_id)
    except (TypeError, ValueError) as exc:
        raise ContabilidadError(
            code="TER_003",
            message="Tercero no existe.",
            solution="Seleccione un tercero válido.",
            field="tercero_cierre",
            status_code=404,
        ) from exc

    tercero = Tercero.objects.filter(pk=pk).only("id", "descripcion", "activo").first()
    if tercero is None:
        raise ContabilidadError(
            code="TER_003",
            message="Tercero no existe.",
            solution="Seleccione un tercero válido.",
            field="tercero_cierre",
            status_code=404,
        )
    if not tercero.activo:
        raise ContabilidadError(
            code="TER_007",
            message="Tercero inactivo.",
            solution="Seleccione un tercero activo.",
            field="tercero_cierre",
            status_code=400,
        )
    return tercero


def _validar_centro_costo_opcional(centro_id: Any) -> CentroDeCosto | None:
    if centro_id in (None, ""):
        return None
    try:
        pk = int(centro_id)
    except (TypeError, ValueError) as exc:
        raise CentroCostoNotFoundError() from exc

    centro = CentroDeCosto.objects.filter(pk=pk).first()
    if centro is None:
        raise CentroCostoNotFoundError()
    if not centro.activo:
        raise ContabilidadError(
            code="CENCOS_007",
            message="Centro de costo inactivo.",
            solution="Seleccione un centro de costo activo.",
            field="centro_costo_cierre",
            status_code=400,
        )
    return centro


def _validar_tipo_comprobante_opcional(tipo_id: Any) -> TipoComprobante | None:
    if tipo_id in (None, ""):
        return None
    try:
        pk = int(tipo_id)
    except (TypeError, ValueError) as exc:
        raise TipoComprobanteNoEncontradoError() from exc

    tipo = TipoComprobante.objects.filter(pk=pk).first()
    if tipo is None:
        raise TipoComprobanteNoEncontradoError()
    if not tipo.activo:
        raise TipoComprobanteInactivoError()
    return tipo


def _asegurar_tipo_comprobante_definido(
    tipo: TipoComprobante | None,
    *,
    activo: bool,
) -> None:
    if not activo:
        return
    if tipo is not None:
        if tipo.clase_documento != ClaseDocumentoComprobanteChoices.CIERRE_ANIO:
            raise CierreContableTipoComprobanteNoPermitidoError()
        return

    tipos = list(
        TipoComprobante.objects.filter(
            clase_documento=ClaseDocumentoComprobanteChoices.CIERRE_ANIO,
            activo=True,
        ).order_by("codigo")
    )
    if len(tipos) != 1:
        raise CierreContableTipoComprobanteNoDefinidoError()


def _cuentas_en_conflicto_jerarquia(
    cuenta_a: PlanDeCuentas,
    cuenta_b: PlanDeCuentas,
) -> bool:
    if cuenta_a.pk == cuenta_b.pk:
        return True
    return _es_descendiente_de(cuenta_a, cuenta_b) or _es_descendiente_de(
        cuenta_b, cuenta_a
    )


def _validar_cuenta_cierre_vs_cuentas_cerrar(
    cuenta_cierre: PlanDeCuentas,
    cuentas_cerrar: list[PlanDeCuentas],
) -> None:
    for cuenta in cuentas_cerrar:
        if _cuentas_en_conflicto_jerarquia(cuenta_cierre, cuenta):
            raise CierreContableCuentaCierreConflictoError()


def _es_descendiente_de(
    cuenta: PlanDeCuentas,
    posible_ancestro: PlanDeCuentas,
) -> bool:
    if cuenta.pk == posible_ancestro.pk:
        return False
    actual = cuenta.cuenta_padre
    while actual is not None:
        if actual.pk == posible_ancestro.pk:
            return True
        actual = actual.cuenta_padre
    return False


def _filtrar_cuentas_sin_redundancia(
    cuentas: list[PlanDeCuentas],
) -> list[PlanDeCuentas]:
    resultado: list[PlanDeCuentas] = []
    for cuenta in cuentas:
        if any(
            _es_descendiente_de(cuenta, otra)
            for otra in cuentas
            if cuenta.pk != otra.pk
        ):
            continue
        resultado.append(cuenta)
    return resultado


def _resolver_cuentas_a_cerrar(raw_cuentas: Any) -> list[PlanDeCuentas]:
    if raw_cuentas is None:
        raise CierreContableDatoRequeridoError(field="cuentas_contables_cerrar")
    if not isinstance(raw_cuentas, list) or len(raw_cuentas) == 0:
        raise CierreContableDatoRequeridoError(field="cuentas_contables_cerrar")

    cuentas: list[PlanDeCuentas] = []
    vistos: set[int] = set()
    for cuenta_id in raw_cuentas:
        cuenta = _obtener_cuenta_activa(cuenta_id)
        if cuenta.pk in vistos:
            continue
        vistos.add(cuenta.pk)
        cuentas.append(cuenta)
    return _filtrar_cuentas_sin_redundancia(cuentas)


def _obtener_registro(registro_id: Any) -> CierreContable:
    try:
        pk = int(registro_id)
    except (TypeError, ValueError) as exc:
        raise CierreContableNoEncontradoError() from exc

    cierre = CierreContable.objects.filter(pk=pk).first()
    if cierre is None:
        raise CierreContableNoEncontradoError()
    return cierre


def _resolver_activo(payload: dict, cierre: CierreContable) -> bool:
    if "activo" not in payload:
        return cierre.activo
    return bool(payload["activo"])


def _sincronizar_cuentas_cerrar(
    cierre: CierreContable,
    cuentas: list[PlanDeCuentas],
) -> None:
    cierre.cuentas_cerrar.all().delete()
    CierreContableCuentaCerrar.objects.bulk_create(
        [
            CierreContableCuentaCerrar(
                cierre_contable=cierre,
                cuenta_contable_cerrar=cuenta,
            )
            for cuenta in cuentas
        ]
    )


def _queryset_con_relaciones():
    """
    Carga relaciones limitando columnas de Tercero (evita JOIN a columnas
    aún no migradas en BD tenant, p. ej. regimen_id).
    """
    return (
        CierreContable.objects.select_related(
            "cuenta_de_cierre",
            "tercero_de_cierre",
            "centro_costo_de_cierre",
            "tipo_comprobante",
        )
        .prefetch_related(
            "cuentas_cerrar__cuenta_contable_cerrar",
        )
        .only(
            "id",
            "descripcion",
            "activo",
            "created_at",
            "updated_at",
            "cuenta_de_cierre_id",
            "tercero_de_cierre_id",
            "centro_costo_de_cierre_id",
            "tipo_comprobante_id",
            "cuenta_de_cierre__id",
            "cuenta_de_cierre__cuenta_contable",
            "cuenta_de_cierre__descripcion",
            "tercero_de_cierre__id",
            "tercero_de_cierre__descripcion",
            "centro_costo_de_cierre__id",
            "centro_costo_de_cierre__descripcion",
            "tipo_comprobante__id",
            "tipo_comprobante__codigo",
            "tipo_comprobante__descripcion",
        )
    )


def _cargar_con_relaciones(registro_id: int) -> CierreContable:
    return _queryset_con_relaciones().get(pk=registro_id)


class CierreContableService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def listar(user: AbstractUser | None) -> list[dict]:
        _validar_permiso_ver(user)
        queryset = _queryset_con_relaciones().order_by("descripcion")
        return CierreContableSerializer(queryset, many=True).data

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> CierreContable:
        if validar_permiso:
            _validar_permiso_adicionar(user)

        _campo_requerido(payload, "cuenta_contable_cierre")
        descripcion = _validar_descripcion(payload)
        cuenta_cierre = _obtener_cuenta_activa(
            payload["cuenta_contable_cierre"],
            campo_requerido="cuenta_contable_cierre",
        )
        tercero = _validar_tercero_opcional(payload.get("tercero_cierre"))
        centro_costo = _validar_centro_costo_opcional(
            payload.get("centro_costo_cierre")
        )
        tipo_comprobante = _validar_tipo_comprobante_opcional(
            payload.get("tipo_comprobante_cierre")
        )
        cuentas_cerrar = _resolver_cuentas_a_cerrar(
            payload.get("cuentas_contables_cerrar")
        )
        _validar_cuenta_cierre_vs_cuentas_cerrar(cuenta_cierre, cuentas_cerrar)
        _asegurar_tipo_comprobante_definido(tipo_comprobante, activo=True)

        try:
            cierre = CierreContable.objects.create(
                descripcion=descripcion,
                cuenta_de_cierre=cuenta_cierre,
                tercero_de_cierre=tercero,
                centro_costo_de_cierre=centro_costo,
                tipo_comprobante=tipo_comprobante,
                activo=True,
            )
            CierreContableCuentaCerrar.objects.bulk_create(
                [
                    CierreContableCuentaCerrar(
                        cierre_contable=cierre,
                        cuenta_contable_cerrar=cuenta,
                    )
                    for cuenta in cuentas_cerrar
                ]
            )
        except IntegrityError as exc:
            if "descripcion" in str(exc).lower() or "uq" in str(exc).lower():
                raise CierreContableExistenteError() from exc
            raise

        return _cargar_con_relaciones(cierre.pk)

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser | None,
        registro_id: int,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> CierreContable:
        if validar_permiso:
            _validar_permiso_modificar(user)

        cierre = _obtener_registro(registro_id)

        _campo_requerido(payload, "cuenta_contable_cierre")
        descripcion = _validar_descripcion(payload, exclude_id=cierre.pk)
        cuenta_cierre = _obtener_cuenta_activa(
            payload["cuenta_contable_cierre"],
            campo_requerido="cuenta_contable_cierre",
        )
        tercero = (
            _validar_tercero_opcional(payload["tercero_cierre"])
            if "tercero_cierre" in payload
            else cierre.tercero_de_cierre
        )
        centro_costo = (
            _validar_centro_costo_opcional(payload["centro_costo_cierre"])
            if "centro_costo_cierre" in payload
            else cierre.centro_costo_de_cierre
        )
        tipo_comprobante = (
            _validar_tipo_comprobante_opcional(payload["tipo_comprobante_cierre"])
            if "tipo_comprobante_cierre" in payload
            else cierre.tipo_comprobante
        )
        cuentas_cerrar = _resolver_cuentas_a_cerrar(
            payload.get("cuentas_contables_cerrar")
        )
        activo = _resolver_activo(payload, cierre)
        _validar_cuenta_cierre_vs_cuentas_cerrar(cuenta_cierre, cuentas_cerrar)
        _asegurar_tipo_comprobante_definido(tipo_comprobante, activo=activo)

        try:
            cierre.descripcion = descripcion
            cierre.cuenta_de_cierre = cuenta_cierre
            cierre.tercero_de_cierre = tercero
            cierre.centro_costo_de_cierre = centro_costo
            cierre.tipo_comprobante = tipo_comprobante
            cierre.activo = activo
            cierre.save(
                update_fields=[
                    "descripcion",
                    "cuenta_de_cierre",
                    "tercero_de_cierre",
                    "centro_costo_de_cierre",
                    "tipo_comprobante",
                    "activo",
                    "updated_at",
                ]
            )
            _sincronizar_cuentas_cerrar(cierre, cuentas_cerrar)
        except IntegrityError as exc:
            if "descripcion" in str(exc).lower() or "uq" in str(exc).lower():
                raise CierreContableExistenteError() from exc
            raise

        return _cargar_con_relaciones(cierre.pk)

    @staticmethod
    def obtener(user: AbstractUser | None, registro_id: int) -> dict:
        _validar_permiso_ver(user)
        cierre = _cargar_con_relaciones(_obtener_registro(registro_id).pk)
        return CierreContableSerializer(cierre).data

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser | None,
        registro_id: int,
        *,
        validar_permiso: bool = True,
    ) -> dict:
        if validar_permiso:
            _validar_permiso_eliminar(user)

        cierre = _cargar_con_relaciones(_obtener_registro(registro_id).pk)
        if CierreContableGeneracion.objects.filter(
            cierre_contable=cierre,
            estado=CierreContableGeneracionEstado.COMPLETADO,
        ).exists():
            raise CierreContableEnUsoError()
        datos = CierreContableSerializer(cierre).data
        cierre.delete()
        return datos

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser | None) -> dict[str, int]:
        _validar_permiso_eliminar(user)

        if CierreContableGeneracion.objects.filter(
            estado=CierreContableGeneracionEstado.COMPLETADO,
        ).exists():
            raise CierreContableEnUsoError()

        total = CierreContable.objects.count()
        if total == 0:
            return {"eliminados": 0, "no_eliminados": 0}

        CierreContable.objects.all().delete()
        return {
            "eliminados": total,
            "no_eliminados": CierreContable.objects.count(),
        }

    @staticmethod
    def delete_all(request) -> dict:
        resultado = CierreContableService.eliminar_todos(user=request.user)
        return {
            "message": "Cierres contables eliminados exitosamente",
            "data": resultado,
        }
