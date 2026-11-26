"""
Servicios de negocio — ítems de documentos contables.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError
from django.db.models import Max, QuerySet

from ewoa.common.errors.errores_centro_costo import CentroCostoNotFoundError
from ewoa.common.models.centro_costo import CentroDeCosto
from ewoa.common.models.tercero import Tercero
from ewoa.common.utils.periodo_utils import periodo_existe_y_esta_abierto
from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_documento_ct import (
    DocumentoCtDatoRequeridoError,
    DocumentoCtDatosInvalidosError,
    DocumentoCtItemNoEncontradoError,
    DocumentoCtNoEncontradoError,
    DocumentoCtPermissionError,
)
from ewoa.contabilidad.models.documento_ct import DocumentoCt
from ewoa.contabilidad.models.documento_ct_anulado_item import DocumentoCtAnuladoItem
from ewoa.contabilidad.models.documento_ct_item import (
    DebitoCreditoChoices,
    DocumentoCtItem,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.documento_ct_asiento_ajuste_util import (
    documento_ct_tiene_origen_externo,
    marcar_asiento_ajustado_manual,
)
from ewoa.contabilidad.services.documento_ct_service import (
    DocumentoCtService,
    recalcular_totales_documento,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.utils.validadores_numericos import decimal_en_rango
from ewoa.core.tenant_transaction import atomic_tenant

_CAMPOS_REQUERIDOS_CREAR = (
    "documento",
    "cuenta_contable",
    "valor_movimiento",
    "debito_credito",
)
_CAMPOS_REQUERIDOS_MODIFICAR = (
    "cuenta_contable",
    "valor_movimiento",
    "debito_credito",
)
_LIMITES_DECIMAL_ITEM = {
    "valor_movimiento": (20, 6),
    "tarifa_origen": (20, 6),
    "valor_tarifa_origen": (18, 6),
    "base_tarifa_origen": (20, 6),
    "tarifa_iva_origen": (20, 6),
}


def _validar_limite_decimal(numero: Decimal, campo: str) -> None:
    max_digits, decimal_places = _LIMITES_DECIMAL_ITEM[campo]
    if not decimal_en_rango(
        numero, max_digits=max_digits, decimal_places=decimal_places
    ):
        raise DocumentoCtDatosInvalidosError.por_campo(
            campo, "excede el límite numérico permitido"
        )


def _validar_permiso_adicionar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.add_documentoct"):
        raise DocumentoCtPermissionError(action="adicionar")


def _validar_permiso_modificar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.change_documentoct"):
        raise DocumentoCtPermissionError(action="modificar")


def _validar_permiso_eliminar(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.delete_documentoct"):
        raise DocumentoCtPermissionError(action="eliminar")


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_documentoct"):
        raise DocumentoCtPermissionError(action="ver")


def _parse_documento_id(query_params: Any) -> int:
    if "documento" not in query_params:
        raise DocumentoCtDatoRequeridoError(field="documento")
    raw = query_params.get("documento")
    if raw in (None, ""):
        raise DocumentoCtDatoRequeridoError(field="documento")
    if isinstance(raw, bool):
        raise DocumentoCtDatosInvalidosError.por_campo("documento", "no es válido")
    try:
        return int(raw)
    except (TypeError, ValueError) as exc:
        raise DocumentoCtDatosInvalidosError.por_campo(
            "documento", "no es válido"
        ) from exc


def _campo_presente(payload: dict, campo: str) -> bool:
    return campo in payload and payload[campo] not in (None, "")


def _validar_periodo_documento(documento: DocumentoCt) -> None:
    periodo_existe_y_esta_abierto(documento.anio, documento.mes)


def _parse_decimal_positivo(valor: Any, campo: str) -> Decimal:
    if isinstance(valor, bool):
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "no es válido")
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "no es válido") from exc
    if numero <= 0:
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "debe ser mayor a cero")
    _validar_limite_decimal(numero, campo)
    return numero


def _parse_decimal_retencion(valor: Any, campo: str) -> Decimal:
    if valor in (None, ""):
        return Decimal("0")
    if isinstance(valor, bool):
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "no es válido")
    try:
        numero = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise DocumentoCtDatosInvalidosError.por_campo(campo, "no es válido") from exc
    _validar_limite_decimal(numero, campo)
    return numero


def _validar_debito_credito(valor: Any) -> str:
    dc = str(valor).strip().upper()
    if dc not in (DebitoCreditoChoices.DEBITO, DebitoCreditoChoices.CREDITO):
        raise DocumentoCtDatosInvalidosError(
            "El campo débito/crédito debe ser D o C.",
            field="debito_credito",
        )
    return dc


def _obtener_cuenta_contable(cuenta_id: Any) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        raise DocumentoCtDatoRequeridoError(field="cuenta_contable")
    return PlanDeCuentasService.resolver_cuenta_detalle_activa(cuenta_id)


def _validar_tercero_item(tercero_id: Any) -> Tercero | None:
    if tercero_id in (None, ""):
        return None
    try:
        pk = int(tercero_id)
    except (TypeError, ValueError) as exc:
        raise ContabilidadError(
            code="TER_003",
            message="Tercero no existe.",
            solution="Seleccione un tercero válido.",
            field="tercero",
            status_code=404,
        ) from exc

    tercero = Tercero.objects.filter(pk=pk).first()
    if tercero is None:
        raise ContabilidadError(
            code="TER_003",
            message="Tercero no existe.",
            solution="Seleccione un tercero válido.",
            field="tercero",
            status_code=404,
        )
    if not tercero.activo:
        raise ContabilidadError(
            code="TER_007",
            message="Tercero inactivo.",
            solution="Seleccione un tercero activo.",
            field="tercero",
            status_code=400,
        )
    return tercero


def _validar_centro_costo_item(centro_id: Any) -> CentroDeCosto | None:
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
            field="centro_costo",
            status_code=400,
        )
    return centro


def _cuenta_requiere_campos_base(_cuenta: PlanDeCuentas) -> bool:
    """
    Reservado: activar cuando el modelo PUC exponga cuenta con base.
    """
    return False


def _cuenta_es_reteiva(_cuenta: PlanDeCuentas) -> bool:
    return False


def _validar_campos_base_cuenta(cuenta: PlanDeCuentas, payload: dict) -> None:
    if not _cuenta_requiere_campos_base(cuenta):
        return
    for campo in (
        "tarifa_origen",
        "valor_tarifa_origen",
        "base_tarifa_origen",
    ):
        if not _campo_presente(payload, campo):
            raise DocumentoCtDatoRequeridoError(field=campo)
    if _cuenta_es_reteiva(cuenta) and not _campo_presente(payload, "tarifa_iva_origen"):
        raise DocumentoCtDatoRequeridoError(field="tarifa_iva_origen")


def _validar_campos_requeridos(payload: dict, campos: tuple[str, ...]) -> None:
    for campo in campos:
        if not _campo_presente(payload, campo):
            raise DocumentoCtDatoRequeridoError(field=campo)


def _parsear_datos_item(payload: dict) -> dict[str, Any]:
    cuenta = _obtener_cuenta_contable(payload.get("cuenta_contable"))
    valor_movimiento = _parse_decimal_positivo(
        payload.get("valor_movimiento"), "valor_movimiento"
    )
    debito_credito = _validar_debito_credito(payload.get("debito_credito"))

    tercero = _validar_tercero_item(payload.get("tercero"))
    if cuenta.requiere_nit and tercero is None:
        raise DocumentoCtDatoRequeridoError(field="tercero")

    centro_costo = _validar_centro_costo_item(payload.get("centro_costo"))
    if cuenta.requiere_centro_costo and centro_costo is None:
        raise DocumentoCtDatoRequeridoError(field="centro_costo")

    _validar_campos_base_cuenta(cuenta, payload)

    return {
        "cuenta_contable": cuenta,
        "tercero": tercero,
        "centro_costo": centro_costo,
        "valor_movimiento": valor_movimiento,
        "debito_credito": debito_credito,
        "tarifa_origen": _parse_decimal_retencion(
            payload.get("tarifa_origen"), "tarifa_origen"
        ),
        "valor_tarifa_origen": _parse_decimal_retencion(
            payload.get("valor_tarifa_origen"), "valor_tarifa_origen"
        ),
        "base_tarifa_origen": _parse_decimal_retencion(
            payload.get("base_tarifa_origen"), "base_tarifa_origen"
        ),
        "tarifa_iva_origen": _parse_decimal_retencion(
            payload.get("tarifa_iva_origen"), "tarifa_iva_origen"
        ),
        "observaciones": str(payload.get("observaciones") or "").strip(),
        "regla_motor": (
            payload.get("regla_motor")
            if isinstance(payload.get("regla_motor"), dict)
            else {}
        ),
    }


def _siguiente_numero_item(documento: DocumentoCt) -> int:
    ultimo = (
        DocumentoCtItem.objects.filter(documento=documento)
        .aggregate(maximo=Max("numero_item"))
        .get("maximo")
    )
    return (ultimo or 0) + 1


def _obtener_item(item_id: int) -> DocumentoCtItem:
    item = (
        DocumentoCtItem.objects.select_for_update()
        .select_related("documento")
        .filter(pk=item_id)
        .first()
    )
    if item is None:
        raise DocumentoCtItemNoEncontradoError()
    return item


def _obtener_item_lectura(item_id: int) -> DocumentoCtItem:
    item = (
        DocumentoCtItem.objects.select_related(
            "documento",
            "cuenta_contable",
            "tercero",
            "centro_costo",
        )
        .filter(pk=item_id)
        .first()
    )
    if item is None:
        raise DocumentoCtItemNoEncontradoError()
    return item


def _validar_documento_editable_item(item: DocumentoCtItem) -> DocumentoCt:
    documento = DocumentoCtService.obtener_editable(item.documento_id)
    _validar_periodo_documento(documento)
    return documento


def propagar_observaciones_cabecera_en_items_vacios(documento: DocumentoCt) -> None:
    """
    Asientos autogenerados: copia observaciones de cabecera a líneas en blanco.
    """
    if not documento_ct_tiene_origen_externo(documento):
        return
    obs = (documento.observaciones or "").strip()
    if not obs:
        return
    # shortcut: solo ítems vacíos; no pisa observaciones ya diligenciadas
    DocumentoCtItem.objects.filter(
        documento_id=documento.pk,
        observaciones="",
    ).update(observaciones=obs)


class DocumentoCtItemService:
    @staticmethod
    def obtener(user: AbstractUser, item_id: int) -> DocumentoCtItem:
        _validar_permiso_ver(user)
        return _obtener_item_lectura(item_id)

    @staticmethod
    def consultar(user: AbstractUser, query_params: Any) -> QuerySet:
        _validar_permiso_ver(user)
        documento_id = _parse_documento_id(query_params)
        documento = DocumentoCt.objects.filter(pk=documento_id).first()
        if documento is None:
            raise DocumentoCtNoEncontradoError()

        if not documento.anulado:
            propagar_observaciones_cabecera_en_items_vacios(documento)

        if documento.anulado:
            return (
                DocumentoCtAnuladoItem.objects.select_related(
                    "documento",
                    "cuenta_contable",
                    "tercero",
                    "centro_costo",
                )
                .filter(documento_id=documento_id)
                .order_by("numero_item")
            )

        return (
            DocumentoCtItem.objects.select_related(
                "documento",
                "cuenta_contable",
                "tercero",
                "centro_costo",
            )
            .filter(documento_id=documento_id)
            .order_by("numero_item")
        )

    @staticmethod
    def documento_consulta_anulado(query_params: Any) -> bool:
        documento_id = _parse_documento_id(query_params)
        return DocumentoCt.objects.filter(pk=documento_id, anulado=True).exists()

    @staticmethod
    @atomic_tenant
    def adicionar(
        user: AbstractUser,
        payload: dict,
        *,
        registrar_ajuste_manual: bool = True,
    ) -> DocumentoCtItem:
        _validar_permiso_adicionar(user)
        _validar_campos_requeridos(payload, _CAMPOS_REQUERIDOS_CREAR)

        try:
            documento_id = int(payload["documento"])
        except (TypeError, ValueError) as exc:
            raise DocumentoCtDatoRequeridoError(field="documento") from exc

        documento = DocumentoCtService.obtener_editable(documento_id)
        _validar_periodo_documento(documento)

        datos = _parsear_datos_item(payload)
        numero_item = _siguiente_numero_item(documento)

        try:
            item = DocumentoCtItem.objects.create(
                documento=documento,
                numero_item=numero_item,
                cuenta_contable=datos["cuenta_contable"],
                tercero=datos["tercero"],
                centro_costo=datos["centro_costo"],
                valor_movimiento=datos["valor_movimiento"],
                debito_credito=datos["debito_credito"],
                tarifa_origen=datos["tarifa_origen"],
                valor_tarifa_origen=datos["valor_tarifa_origen"],
                base_tarifa_origen=datos["base_tarifa_origen"],
                tarifa_iva_origen=datos["tarifa_iva_origen"],
                observaciones=datos["observaciones"],
                regla_motor=datos.get("regla_motor") or {},
            )
        except IntegrityError as exc:
            raise DocumentoCtDatosInvalidosError(
                "No fue posible crear el ítem del documento.",
                field="documento",
            ) from exc
        recalcular_totales_documento(documento.pk)
        if registrar_ajuste_manual:
            marcar_asiento_ajustado_manual(user, documento)
        return item

    @staticmethod
    @atomic_tenant
    def modificar(
        user: AbstractUser,
        item_id: int,
        payload: dict,
    ) -> DocumentoCtItem:
        _validar_permiso_modificar(user)
        _validar_campos_requeridos(payload, _CAMPOS_REQUERIDOS_MODIFICAR)

        item = _obtener_item(item_id)
        documento = _validar_documento_editable_item(item)

        datos = _parsear_datos_item(payload)

        item.cuenta_contable = datos["cuenta_contable"]
        item.tercero = datos["tercero"]
        item.centro_costo = datos["centro_costo"]
        item.valor_movimiento = datos["valor_movimiento"]
        item.debito_credito = datos["debito_credito"]
        item.tarifa_origen = datos["tarifa_origen"]
        item.valor_tarifa_origen = datos["valor_tarifa_origen"]
        item.base_tarifa_origen = datos["base_tarifa_origen"]
        item.tarifa_iva_origen = datos["tarifa_iva_origen"]
        item.observaciones = datos["observaciones"]
        item.regla_motor = datos.get("regla_motor") or {}

        item.save(
            update_fields=[
                "cuenta_contable",
                "tercero",
                "centro_costo",
                "valor_movimiento",
                "debito_credito",
                "tarifa_origen",
                "valor_tarifa_origen",
                "base_tarifa_origen",
                "tarifa_iva_origen",
                "observaciones",
                "regla_motor",
                "updated_at",
            ]
        )
        recalcular_totales_documento(item.documento_id)
        marcar_asiento_ajustado_manual(user, documento)
        return item

    @staticmethod
    @atomic_tenant
    def eliminar(user: AbstractUser, item_id: int) -> None:
        _validar_permiso_eliminar(user)
        item = _obtener_item(item_id)
        documento = _validar_documento_editable_item(item)
        documento_id = item.documento_id
        item.delete()
        recalcular_totales_documento(documento_id)
        marcar_asiento_ajustado_manual(user, documento)
