"""Servicios — parametrización contabilización automática."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError

from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.errors.errores_contabilizacion_automatica import (
    ContabilizacionAutomaticaDatoRequeridoError,
    ContabilizacionAutomaticaDatosInvalidosError,
    ContabilizacionAutomaticaExistenteError,
    ContabilizacionAutomaticaNoEncontradaError,
    ContabilizacionAutomaticaPermissionError,
)
from ewoa.contabilidad.models.contabilizacion_automatica import (
    ContabilizacionAutomatica,
)
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.serializers.contabilizacion_automatica import (
    ContabilizacionAutomaticaSerializer,
)
from ewoa.inventory.models.bodega import Bodega

_PERMISO = {
    "consultar": "contabilidad.view_contabilizacionautomatica",
    "adicionar": "contabilidad.add_contabilizacionautomatica",
    "modificar": "contabilidad.change_contabilizacionautomatica",
    "eliminar": "contabilidad.delete_contabilizacionautomatica",
}


def _validar_permiso(user: AbstractUser | None, action: str) -> None:
    if user is None or not user.has_perm(_PERMISO[action]):
        raise ContabilizacionAutomaticaPermissionError(action=action)


def _campo_requerido(payload: dict, campo: str) -> Any:
    if campo not in payload or payload[campo] in (None, ""):
        raise ContabilizacionAutomaticaDatoRequeridoError(field=campo)
    return payload[campo]


def _id_entero(valor: Any, campo: str) -> int:
    if isinstance(valor, dict) and valor.get("id") is not None:
        valor = valor["id"]
    try:
        return int(valor)
    except (TypeError, ValueError) as exc:
        raise ContabilizacionAutomaticaDatosInvalidosError(
            f"El campo {campo} no es válido.",
            field=campo,
        ) from exc


def _normalizar_concepto(valor: Any) -> str:
    concepto = str(valor or "").strip()
    if not concepto:
        raise ContabilizacionAutomaticaDatoRequeridoError(field="concepto")
    if len(concepto) > 250:
        raise ContabilizacionAutomaticaDatosInvalidosError(
            "El concepto no puede superar 250 caracteres.",
            field="concepto",
        )
    return concepto


def _obtener_tipo_comprobante(valor: Any) -> TipoComprobante:
    pk = _id_entero(valor, "tipo_comprobante")
    tipo = TipoComprobante.objects.filter(pk=pk, activo=True).first()
    if tipo is None:
        raise ContabilizacionAutomaticaDatosInvalidosError(
            "El documento (tipo de comprobante) no existe o está inactivo.",
            field="tipo_comprobante",
        )
    return tipo


def _obtener_bodega(valor: Any) -> Bodega:
    pk = _id_entero(valor, "bodega")
    bodega = Bodega.objects.filter(pk=pk, activo=True).first()
    if bodega is None:
        raise ContabilizacionAutomaticaDatosInvalidosError(
            "La bodega / centro de costo no existe o está inactiva.",
            field="bodega",
        )
    return bodega


def _obtener_tercero(valor: Any) -> Tercero:
    pk = _id_entero(valor, "tercero")
    tercero = Tercero.objects.filter(pk=pk, activo=True).first()
    if tercero is None:
        raise ContabilizacionAutomaticaDatosInvalidosError(
            "El tercero no existe o está inactivo.",
            field="tercero",
        )
    return tercero


def _queryset():
    return ContabilizacionAutomatica.objects.select_related(
        "tipo_comprobante",
        "bodega",
        "tercero",
    )


def buscar_por_concepto(concepto: str) -> ContabilizacionAutomatica | None:
    """Busca parametrización activa por concepto (sin distinguir mayúsculas)."""
    valor = str(concepto or "").strip()
    if not valor:
        return None
    return (
        _queryset().filter(activo=True, concepto__iexact=valor).order_by("id").first()
    )


class ContabilizacionAutomaticaService:
    @staticmethod
    def listar(user: AbstractUser) -> list[dict]:
        _validar_permiso(user, "consultar")
        qs = _queryset().order_by("concepto", "id")
        return ContabilizacionAutomaticaSerializer(qs, many=True).data

    @staticmethod
    def obtener(user: AbstractUser, registro_id: int) -> dict:
        _validar_permiso(user, "consultar")
        registro = _queryset().filter(pk=registro_id).first()
        if registro is None:
            raise ContabilizacionAutomaticaNoEncontradaError()
        return ContabilizacionAutomaticaSerializer(registro).data

    @staticmethod
    def adicionar(user: AbstractUser, payload: dict) -> ContabilizacionAutomatica:
        _validar_permiso(user, "adicionar")
        concepto = _normalizar_concepto(_campo_requerido(payload, "concepto"))
        if buscar_por_concepto(concepto) is not None:
            raise ContabilizacionAutomaticaExistenteError()
        try:
            return ContabilizacionAutomatica.objects.create(
                concepto=concepto,
                tipo_comprobante=_obtener_tipo_comprobante(
                    _campo_requerido(payload, "tipo_comprobante")
                ),
                bodega=_obtener_bodega(_campo_requerido(payload, "bodega")),
                tercero=_obtener_tercero(_campo_requerido(payload, "tercero")),
                observaciones=str(payload.get("observaciones") or "").strip(),
                activo=True,
            )
        except IntegrityError as exc:
            raise ContabilizacionAutomaticaExistenteError() from exc

    @staticmethod
    def modificar(
        user: AbstractUser,
        registro_id: int,
        payload: dict,
    ) -> ContabilizacionAutomatica:
        _validar_permiso(user, "modificar")
        registro = _queryset().filter(pk=registro_id).first()
        if registro is None:
            raise ContabilizacionAutomaticaNoEncontradaError()

        if "concepto" in payload:
            concepto = _normalizar_concepto(payload.get("concepto"))
            otro = buscar_por_concepto(concepto)
            if otro is not None and otro.pk != registro.pk:
                raise ContabilizacionAutomaticaExistenteError()
            registro.concepto = concepto
        if "tipo_comprobante" in payload:
            registro.tipo_comprobante = _obtener_tipo_comprobante(
                payload.get("tipo_comprobante")
            )
        if "bodega" in payload:
            registro.bodega = _obtener_bodega(payload.get("bodega"))
        if "tercero" in payload:
            registro.tercero = _obtener_tercero(payload.get("tercero"))
        if "observaciones" in payload:
            registro.observaciones = str(payload.get("observaciones") or "").strip()
        if "activo" in payload:
            registro.activo = bool(payload.get("activo"))

        try:
            registro.save()
        except IntegrityError as exc:
            raise ContabilizacionAutomaticaExistenteError() from exc
        return registro

    @staticmethod
    def eliminar(user: AbstractUser, registro_id: int) -> None:
        _validar_permiso(user, "eliminar")
        registro = ContabilizacionAutomatica.objects.filter(pk=registro_id).first()
        if registro is None:
            raise ContabilizacionAutomaticaNoEncontradaError()
        registro.delete()
