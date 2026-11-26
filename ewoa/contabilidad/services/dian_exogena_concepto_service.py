"""Servicios — conceptos información exógena DIAN (tenant ERP)."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.errors.errores_contabilidad import (
    ContabilidadError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
)
from ewoa.contabilidad.errors.errores_exogena_concepto import (
    ExogenaConceptoNoEncontradoError,
    ExogenaConceptoPermissionError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.models.dian_exogena import (
    DianExogenaConcepto,
    DianExogenaConceptoComprobanteExcluir,
    DianExogenaConceptoCuentaDevolucion,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.serializers.dian_exogena_concepto import (
    DianExogenaConceptoSerializer,
)


def _validar_permiso_modificar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.change_dianexogenaconcepto"):
        raise ExogenaConceptoPermissionError(action="modificar")


def _validar_permiso_consultar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_dianexogenaconcepto"):
        raise ExogenaConceptoPermissionError(action="consultar")


def _queryset_optimizado():
    return (
        DianExogenaConcepto.objects.select_related(
            "formato",
            "tercero_presentacion",
        )
        .prefetch_related(
            "comprobantes_excluir__tipo_comprobante",
            "cuentas_devolucion__cuenta_contable",
        )
        .order_by("formato_id", "concepto")
    )


def _validar_tercero(tercero_id: int | None) -> Tercero | None:
    if tercero_id in (None, ""):
        return None
    try:
        tercero = Tercero.objects.get(pk=tercero_id)
    except Tercero.DoesNotExist as exc:
        raise ContabilidadError(
            code="TER_003",
            message="Tercero no existe.",
            solution="Verifique el identificador del tercero e intente nuevamente.",
            field="tercero_presentacion",
            status_code=404,
        ) from exc
    if not tercero.activo:
        raise ContabilidadError(
            code="TER_007",
            message="Tercero inactivo.",
            solution="Active el tercero e intente nuevamente.",
            field="tercero_presentacion",
        )
    return tercero


def _resolver_aplica_cuantia_minima(
    raw_payload: dict, registro: DianExogenaConcepto
) -> bool:
    if "aplica_cuantia_minima" not in raw_payload:
        return registro.aplica_cuantia_minima
    valor = raw_payload.get("aplica_cuantia_minima")
    if isinstance(valor, str):
        return valor.strip().lower() in ("true", "1", "yes", "si", "sí")
    return bool(valor)


def _resolver_tercero_presentacion(
    raw_payload: dict,
    registro: DianExogenaConcepto,
) -> Tercero | None:
    if "tercero_presentacion" not in raw_payload:
        return registro.tercero_presentacion
    raw = raw_payload.get("tercero_presentacion")
    if raw in (None, ""):
        return None
    try:
        tercero_id = int(raw)
    except (TypeError, ValueError) as exc:
        raise ContabilidadError(
            code="TER_003",
            message="Tercero no existe.",
            solution="Verifique el identificador del tercero e intente nuevamente.",
            field="tercero_presentacion",
            status_code=404,
        ) from exc
    return _validar_tercero(tercero_id)


def _parse_lista_ids_opcional(raw_payload: dict, campo: str) -> list[int] | None:
    if campo not in raw_payload:
        return None
    raw_list = raw_payload.get(campo)
    if raw_list is None:
        return None
    if not isinstance(raw_list, list):
        raise ContabilidadError(
            code="EXOCON_004",
            message="Dato requerido inválido.",
            solution="Envíe una lista de identificadores numéricos.",
            field=campo,
            status_code=400,
        )
    ids: list[int] = []
    vistos: set[int] = set()
    for item in raw_list:
        try:
            id_val = int(item)
        except (TypeError, ValueError) as exc:
            raise ContabilidadError(
                code="EXOCON_004",
                message="Dato requerido inválido.",
                solution="Envíe una lista de identificadores numéricos.",
                field=campo,
                status_code=400,
            ) from exc
        if id_val in vistos:
            continue
        vistos.add(id_val)
        ids.append(id_val)
    return ids


def _validar_tipo_comprobante(tipo_id: int) -> TipoComprobante:
    try:
        tipo = TipoComprobante.objects.get(pk=tipo_id)
    except TipoComprobante.DoesNotExist as exc:
        raise TipoComprobanteNoEncontradoError() from exc
    if not tipo.activo:
        raise TipoComprobanteInactivoError()
    return tipo


def _validar_cuenta_devolucion(cuenta_id: int) -> PlanDeCuentas:
    try:
        cuenta = PlanDeCuentas.objects.get(pk=cuenta_id)
    except PlanDeCuentas.DoesNotExist as exc:
        raise PlanDeCuentasNoEncontradaError() from exc
    if not cuenta.activo:
        raise PlanDeCuentasInactivaError()
    return cuenta


def _sincronizar_tipos_comprobantes_excluir(
    registro: DianExogenaConcepto,
    tipo_ids: list[int],
) -> None:
    for tipo_id in tipo_ids:
        _validar_tipo_comprobante(tipo_id)

    DianExogenaConceptoComprobanteExcluir.objects.filter(concepto=registro).exclude(
        tipo_comprobante_id__in=tipo_ids
    ).delete()

    existentes = set(
        DianExogenaConceptoComprobanteExcluir.objects.filter(
            concepto=registro
        ).values_list("tipo_comprobante_id", flat=True)
    )
    nuevos = [
        DianExogenaConceptoComprobanteExcluir(
            concepto=registro,
            tipo_comprobante_id=tipo_id,
        )
        for tipo_id in tipo_ids
        if tipo_id not in existentes
    ]
    if nuevos:
        DianExogenaConceptoComprobanteExcluir.objects.bulk_create(nuevos)


def _sincronizar_cuentas_devolucion(
    registro: DianExogenaConcepto,
    cuenta_ids: list[int],
) -> None:
    for cuenta_id in cuenta_ids:
        _validar_cuenta_devolucion(cuenta_id)

    DianExogenaConceptoCuentaDevolucion.objects.filter(concepto=registro).exclude(
        cuenta_contable_id__in=cuenta_ids
    ).delete()

    existentes = set(
        DianExogenaConceptoCuentaDevolucion.objects.filter(
            concepto=registro
        ).values_list("cuenta_contable_id", flat=True)
    )
    nuevos = [
        DianExogenaConceptoCuentaDevolucion(
            concepto=registro,
            cuenta_contable_id=cuenta_id,
        )
        for cuenta_id in cuenta_ids
        if cuenta_id not in existentes
    ]
    if nuevos:
        DianExogenaConceptoCuentaDevolucion.objects.bulk_create(nuevos)


class DianExogenaConceptoService:
    @staticmethod
    def listar(user: AbstractUser) -> dict[str, Any]:
        _validar_permiso_consultar(user)
        registros = _queryset_optimizado()
        return {
            "message": "Conceptos Formato Exógena",
            "data": DianExogenaConceptoSerializer(registros, many=True).data,
        }

    @staticmethod
    def obtener_por_id(user: AbstractUser, registro_id: int) -> dict[str, Any]:
        _validar_permiso_consultar(user)
        try:
            registro = _queryset_optimizado().get(pk=registro_id)
        except DianExogenaConcepto.DoesNotExist as exc:
            raise ExogenaConceptoNoEncontradoError() from exc
        return {
            "message": "Concepto Exógena",
            "data": DianExogenaConceptoSerializer(registro).data,
        }

    @staticmethod
    @transaction.atomic
    def modificar_configuracion_tenant(
        user: AbstractUser,
        registro: DianExogenaConcepto,
        *,
        raw_payload: dict,
    ) -> DianExogenaConcepto:
        _validar_permiso_modificar(user)
        tercero = _resolver_tercero_presentacion(raw_payload, registro)
        aplica_cuantia_minima = _resolver_aplica_cuantia_minima(raw_payload, registro)

        tipos_excluir = _parse_lista_ids_opcional(
            raw_payload,
            "tipos_comprobantes_excluir",
        )
        cuentas_devolucion = _parse_lista_ids_opcional(
            raw_payload,
            "cuentas_devolucion",
        )

        registro.tercero_presentacion = tercero
        registro.aplica_cuantia_minima = aplica_cuantia_minima
        registro.save(
            update_fields=[
                "tercero_presentacion",
                "aplica_cuantia_minima",
                "updated_at",
            ]
        )

        if tipos_excluir is not None:
            _sincronizar_tipos_comprobantes_excluir(registro, tipos_excluir)
        if cuentas_devolucion is not None:
            _sincronizar_cuentas_devolucion(registro, cuentas_devolucion)

        return registro

    @staticmethod
    def obtener_o_error(registro_id: int) -> DianExogenaConcepto:
        try:
            return _queryset_optimizado().get(pk=registro_id)
        except DianExogenaConcepto.DoesNotExist as exc:
            raise ExogenaConceptoNoEncontradoError() from exc
