"""
Servicios — líneas de gasto en Factura de Compra (HU-02).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db.models import Sum
from django.utils.translation import gettext as _

from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_gasto_documento import (
    GastoDocumentoDatosInvalidosError,
    GastoDocumentoGastoInactivoError,
    GastoDocumentoMezclaProductosError,
    GastoDocumentoModoInmutableError,
    GastoDocumentoNoEditableError,
    GastoDocumentoNotFoundError,
    GastoDocumentoPermissionError,
    GastoDocumentoRequiredFieldError,
)
from ewoa.inventory.models.documentos import (
    Documento,
    DocumentoItem,
    EstadoEdicionChoices,
    EstadoInterfazContabilidadChoices,
    ModoDetalleDocumentoChoices,
)
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva
from ewoa.inventory.serializers.gasto_documento import GastoDocumentoSerializer

_CERO = Decimal("0")
_CENTAVO = Decimal("0.01")
_SEIS = Decimal("0.000001")

_CLASES_COMPRA = {
    TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
    TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
    TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
    TipoDocumentoConstants.CLASE_DOC_SOPORTE,
    TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
}

_PERM = {
    "create": "inventory.add_gastodocumento",
    "read": "inventory.view_gastodocumento",
    "update": "inventory.change_gastodocumento",
    "delete": "inventory.delete_gastodocumento",
}


def _redondear(valor: Decimal) -> Decimal:
    return valor.quantize(_SEIS, rounding=ROUND_HALF_UP)


class GastoDocumentoService:
    @staticmethod
    def validate_permissions(user: AbstractUser, action: str) -> None:
        if not user.is_authenticated:
            raise GastoDocumentoPermissionError()
        perm = _PERM.get(action)
        if not perm or not user.has_perm(perm):
            # Superusuario / staff con permisos de documento también puede operar
            if user.is_superuser:
                return
            if user.has_perm("inventory.change_documento") and action in (
                "create",
                "update",
                "delete",
                "read",
            ):
                return
            if user.has_perm("inventory.view_documento") and action == "read":
                return
            raise GastoDocumentoPermissionError(action)

    @staticmethod
    def _parse_decimal(valor: Any, field: str, *, requerido: bool = True) -> Decimal:
        if valor in (None, ""):
            if requerido:
                raise GastoDocumentoRequiredFieldError(field)
            return _CERO
        try:
            return Decimal(str(valor))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise GastoDocumentoDatosInvalidosError(
                f"El campo {field} no es un número válido.",
                field=field,
            ) from exc

    @classmethod
    def calcular_totales(  # pylint: disable=too-many-arguments
        cls,
        *,
        valor_base: Decimal,
        porcentaje_iva: Decimal = _CERO,
        porcentaje_consumo: Decimal = _CERO,
        porcentaje_icui: Decimal = _CERO,
        valor_ibua: Decimal = _CERO,
    ) -> dict[str, Decimal]:
        if valor_base < 0:
            raise GastoDocumentoDatosInvalidosError(
                "El valor base no puede ser negativo.",
                field="valor_base",
            )
        if porcentaje_iva < 0:
            raise GastoDocumentoDatosInvalidosError(
                "El porcentaje IVA no puede ser negativo.",
                field="porcentaje_iva",
            )
        if porcentaje_consumo < 0:
            raise GastoDocumentoDatosInvalidosError(
                "El porcentaje de impuesto al consumo no puede ser negativo.",
                field="porcentaje_consumo",
            )
        if porcentaje_icui < 0:
            raise GastoDocumentoDatosInvalidosError(
                _("El porcentaje ICUI no puede ser negativo."),
                field="porcentaje_icui",
            )
        if valor_ibua < 0:
            raise GastoDocumentoDatosInvalidosError(
                _("El valor IBUA no puede ser negativo."),
                field="valor_ibua",
            )
        valor_iva = _redondear(valor_base * porcentaje_iva / Decimal("100"))
        valor_consumo = _redondear(valor_base * porcentaje_consumo / Decimal("100"))
        valor_icui = _redondear(valor_base * porcentaje_icui / Decimal("100"))
        valor_ibua = _redondear(valor_ibua)
        valor_total = _redondear(
            valor_base + valor_iva + valor_consumo + valor_icui + valor_ibua
        )
        return {
            "valor_iva": valor_iva,
            "valor_consumo": valor_consumo,
            "valor_icui": valor_icui,
            "valor_ibua": valor_ibua,
            "valor_total": valor_total,
        }

    @classmethod
    def sumar_totales_gasto_documento(cls, documento_id: int) -> dict[str, Decimal]:
        totales = GastoDocumento.objects.filter(documento_id=documento_id).aggregate(
            tot_valor_iva=Sum("valor_iva"),
            tot_valor_consumo=Sum("valor_consumo"),
            tot_valor_icui=Sum("valor_icui"),
            tot_valor_ibua=Sum("valor_ibua"),
            tot_gran_total=Sum("valor_total"),
        )
        return {
            "tot_valor_iva": Decimal(str(totales["tot_valor_iva"] or 0)),
            "tot_valor_consumo": Decimal(str(totales["tot_valor_consumo"] or 0)),
            "tot_valor_icui": Decimal(str(totales["tot_valor_icui"] or 0)),
            "tot_valor_ibua": Decimal(str(totales["tot_valor_ibua"] or 0)),
            "tot_gran_total": Decimal(str(totales["tot_gran_total"] or 0)),
        }

    @classmethod
    def _actualizar_totales_cabecera(cls, documento_id: int) -> None:
        # pylint: disable=protected-access
        from ewoa.inventory.services.documento_item_services import DocumentoItemService

        DocumentoItemService._actualizar_totales_documento(documento_id)

    @classmethod
    def _validar_documento_editable(cls, documento: Documento) -> None:
        if documento.estado_edicion != EstadoEdicionChoices.EN_EDICION:
            raise GastoDocumentoNoEditableError()
        if documento.anulado:
            raise GastoDocumentoNoEditableError(_("El documento está anulado."))
        if not documento.tipo_de_documento.activo:
            raise GastoDocumentoNoEditableError(
                _("El tipo de documento no está activo.")
            )
        clase = documento.tipo_de_documento.clase_documento
        if clase not in _CLASES_COMPRA:
            raise GastoDocumentoNoEditableError(
                "Solo se permiten líneas de gasto en documentos de compra / soporte."
            )
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise GastoDocumentoNoEditableError(
                "El período está cerrado o no existe para la fecha del documento."
            )

    @classmethod
    def _assert_modo_gasto_permitido(cls, documento: Documento) -> None:
        """
        RN-05 / RN-06: no mezclar con productos; modo inmutable si contabilizado.
        """
        if (
            documento.estado_interfaz_contabilidad
            == EstadoInterfazContabilidadChoices.INTERFAZADO
            and documento.modo_detalle != ModoDetalleDocumentoChoices.GASTO
        ):
            raise GastoDocumentoModoInmutableError()

        if DocumentoItem.objects.filter(documento_id=documento.id).exists():
            raise GastoDocumentoMezclaProductosError()

        if documento.modo_detalle == ModoDetalleDocumentoChoices.PRODUCTO:
            # Pasar a GASTO: sin ítems producto (validado arriba) y no contabilizado
            if (
                documento.estado_interfaz_contabilidad
                == EstadoInterfazContabilidadChoices.INTERFAZADO
            ):
                raise GastoDocumentoModoInmutableError()

    @classmethod
    def _asegurar_modo_gasto(cls, documento: Documento) -> None:
        if documento.modo_detalle != ModoDetalleDocumentoChoices.GASTO:
            documento.modo_detalle = ModoDetalleDocumentoChoices.GASTO
            documento.save(update_fields=["modo_detalle"])

    @classmethod
    def _cargar_documento(cls, documento_id: int) -> Documento:
        try:
            return Documento.objects.select_related("tipo_de_documento").get(
                pk=documento_id
            )
        except Documento.DoesNotExist as exc:
            raise GastoDocumentoDatosInvalidosError(
                "El documento no existe.",
                field="documento_id",
            ) from exc

    @classmethod
    def _cargar_gasto(cls, gasto_id: int) -> Gasto:
        try:
            gasto = Gasto.objects.get(pk=gasto_id)
        except Gasto.DoesNotExist as exc:
            raise GastoDocumentoGastoInactivoError() from exc
        if not gasto.activo:
            raise GastoDocumentoGastoInactivoError()
        return gasto

    @classmethod
    def _resolver_impuesto_iva(
        cls, payload: dict[str, Any], porcentaje_iva: Decimal
    ) -> tuple[DianTarifaIva | None, Decimal]:
        raw_id = payload.get("impuesto_iva_id")
        if raw_id in (None, ""):
            raw_id = payload.get("impuesto_iva")
        if raw_id in (None, ""):
            return None, porcentaje_iva
        try:
            tarifa = DianTarifaIva.objects.get(pk=int(raw_id))
        except (DianTarifaIva.DoesNotExist, TypeError, ValueError) as exc:
            raise GastoDocumentoDatosInvalidosError(
                _("La tarifa de IVA no existe."),
                field="impuesto_iva_id",
            ) from exc
        pct = tarifa.porcentaje if tarifa.porcentaje is not None else _CERO
        return tarifa, Decimal(str(pct))

    @classmethod
    def _parse_payload(cls, payload: dict[str, Any]) -> dict[str, Any]:
        for field in ("documento_id", "gasto_id", "valor_base"):
            if field not in payload or payload[field] in (None, ""):
                # permitir documento / gasto aliases
                alt = {
                    "documento_id": "documento",
                    "gasto_id": "gasto",
                }.get(field)
                if alt and payload.get(alt) not in (None, ""):
                    payload[field] = payload[alt]
                else:
                    raise GastoDocumentoRequiredFieldError(field)

        documento_id = int(payload["documento_id"])
        gasto_id = int(payload["gasto_id"])
        valor_base = cls._parse_decimal(payload["valor_base"], "valor_base")
        porcentaje_iva = cls._parse_decimal(
            payload.get("porcentaje_iva"), "porcentaje_iva", requerido=False
        )
        porcentaje_consumo = cls._parse_decimal(
            payload.get("porcentaje_consumo"),
            "porcentaje_consumo",
            requerido=False,
        )
        porcentaje_icui = cls._parse_decimal(
            payload.get("porcentaje_icui"),
            "porcentaje_icui",
            requerido=False,
        )
        valor_ibua = cls._parse_decimal(
            payload.get("valor_ibua"),
            "valor_ibua",
            requerido=False,
        )
        impuesto_iva, porcentaje_iva = cls._resolver_impuesto_iva(
            payload, porcentaje_iva
        )
        observacion = payload.get("observacion")
        if observacion is not None:
            observacion = str(observacion).strip() or None

        calculados = cls.calcular_totales(
            valor_base=valor_base,
            porcentaje_iva=porcentaje_iva,
            porcentaje_consumo=porcentaje_consumo,
            porcentaje_icui=porcentaje_icui,
            valor_ibua=valor_ibua,
        )
        return {
            "documento_id": documento_id,
            "gasto_id": gasto_id,
            "valor_base": valor_base,
            "impuesto_iva": impuesto_iva,
            "porcentaje_iva": porcentaje_iva,
            "porcentaje_consumo": porcentaje_consumo,
            "porcentaje_icui": porcentaje_icui,
            "valor_ibua": valor_ibua,
            "observacion": observacion,
            **calculados,
        }

    @classmethod
    def listar(cls, user: AbstractUser, documento_id: int | None) -> dict:
        cls.validate_permissions(user, "read")
        qs = GastoDocumento.objects.select_related("gasto", "documento").order_by("id")
        if documento_id:
            qs = qs.filter(documento_id=documento_id)
        return {
            "message": "OK",
            "data": GastoDocumentoSerializer(qs, many=True).data,
        }

    @classmethod
    def obtener(cls, user: AbstractUser, pk: int) -> dict:
        cls.validate_permissions(user, "read")
        try:
            reg = GastoDocumento.objects.select_related("gasto").get(pk=pk)
        except GastoDocumento.DoesNotExist as exc:
            raise GastoDocumentoNotFoundError() from exc
        return {"data": GastoDocumentoSerializer(reg).data}

    @classmethod
    @atomic_tenant
    def adicionar(cls, user: AbstractUser, payload: dict) -> dict:
        cls.validate_permissions(user, "create")
        datos = cls._parse_payload(payload)
        documento = cls._cargar_documento(datos["documento_id"])
        cls._validar_documento_editable(documento)
        cls._assert_modo_gasto_permitido(documento)
        gasto = cls._cargar_gasto(datos["gasto_id"])

        registro = GastoDocumento.objects.create(
            documento=documento,
            gasto=gasto,
            valor_base=datos["valor_base"],
            impuesto_iva=datos["impuesto_iva"],
            porcentaje_iva=datos["porcentaje_iva"],
            valor_iva=datos["valor_iva"],
            porcentaje_consumo=datos["porcentaje_consumo"],
            valor_consumo=datos["valor_consumo"],
            porcentaje_icui=datos["porcentaje_icui"],
            valor_icui=datos["valor_icui"],
            valor_ibua=datos["valor_ibua"],
            valor_total=datos["valor_total"],
            observacion=datos["observacion"],
        )
        cls._asegurar_modo_gasto(documento)
        cls._actualizar_totales_cabecera(documento.id)
        return {
            "message": "Línea de gasto creada exitosamente",
            "data": GastoDocumentoSerializer(registro).data,
        }

    @classmethod
    @atomic_tenant
    def modificar(cls, user: AbstractUser, pk: int, payload: dict) -> dict:
        cls.validate_permissions(user, "update")
        try:
            registro = GastoDocumento.objects.select_related(
                "documento__tipo_de_documento", "gasto"
            ).get(pk=pk)
        except GastoDocumento.DoesNotExist as exc:
            raise GastoDocumentoNotFoundError() from exc

        documento = registro.documento
        cls._validar_documento_editable(documento)

        merged = {
            "documento_id": documento.id,
            "gasto_id": payload.get("gasto_id", registro.gasto_id),
            "valor_base": payload.get("valor_base", registro.valor_base),
            "impuesto_iva_id": payload.get(
                "impuesto_iva_id",
                registro.impuesto_iva_id,
            ),
            "porcentaje_iva": payload.get("porcentaje_iva", registro.porcentaje_iva),
            "porcentaje_consumo": payload.get(
                "porcentaje_consumo", registro.porcentaje_consumo
            ),
            "porcentaje_icui": payload.get("porcentaje_icui", registro.porcentaje_icui),
            "valor_ibua": payload.get("valor_ibua", registro.valor_ibua),
            "observacion": payload.get("observacion", registro.observacion),
        }
        datos = cls._parse_payload(merged)
        gasto = cls._cargar_gasto(datos["gasto_id"])

        registro.gasto = gasto
        registro.valor_base = datos["valor_base"]
        registro.impuesto_iva = datos["impuesto_iva"]
        registro.porcentaje_iva = datos["porcentaje_iva"]
        registro.valor_iva = datos["valor_iva"]
        registro.porcentaje_consumo = datos["porcentaje_consumo"]
        registro.valor_consumo = datos["valor_consumo"]
        registro.porcentaje_icui = datos["porcentaje_icui"]
        registro.valor_icui = datos["valor_icui"]
        registro.valor_ibua = datos["valor_ibua"]
        registro.valor_total = datos["valor_total"]
        registro.observacion = datos["observacion"]
        registro.save()
        cls._actualizar_totales_cabecera(documento.id)
        return {
            "message": "Línea de gasto modificada exitosamente",
            "data": GastoDocumentoSerializer(registro).data,
        }

    @classmethod
    @atomic_tenant
    def eliminar(cls, user: AbstractUser, pk: int) -> dict:
        cls.validate_permissions(user, "delete")
        try:
            registro = GastoDocumento.objects.select_related(
                "documento__tipo_de_documento"
            ).get(pk=pk)
        except GastoDocumento.DoesNotExist as exc:
            raise GastoDocumentoNotFoundError() from exc
        documento = registro.documento
        cls._validar_documento_editable(documento)
        documento_id = documento.id
        registro.delete()
        # Si ya no quedan gastos, volver a PRODUCTO (permite cambiar tab en front)
        if not GastoDocumento.objects.filter(documento_id=documento_id).exists():
            if (
                documento.estado_interfaz_contabilidad
                != EstadoInterfazContabilidadChoices.INTERFAZADO
            ):
                Documento.objects.filter(pk=documento_id).update(
                    modo_detalle=ModoDetalleDocumentoChoices.PRODUCTO
                )
        cls._actualizar_totales_cabecera(documento_id)
        return {"message": "Línea de gasto eliminada exitosamente"}
