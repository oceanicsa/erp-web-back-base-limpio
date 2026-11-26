"""
Servicios — líneas de activo fijo en Factura de Compra (HU-AF-03).

RN-07: no afecta inventario/kardex.
RN-08: % IVA y valor unitario editables por línea.
RN-09: bodega de cabecera se asocia a la línea para filtros (HU-AF-04).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db.models import Sum

from ewoa.common.utils.periodo_utils import periodo_esta_abierto
from ewoa.contabilidad.errors.errores_activo_fijo_documento import (
    ActivoFijoDocumentoDatoRequeridoError,
    ActivoFijoDocumentoDatosInvalidosError,
    ActivoFijoDocumentoDescuentosExcluyentesError,
    ActivoFijoDocumentoDocumentoNoEditableError,
    ActivoFijoDocumentoNoEncontradoError,
    ActivoFijoDocumentoPermissionError,
    ActivoFijoDocumentoYaCompradoError,
    ActivoFijoInactivoOEliminadoError,
)
from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.models.activo_fijo_documento import ActivoFijoDocumento
from ewoa.contabilidad.serializers.activo_fijo_documento import (
    ActivoFijoDocumentoSerializer,
)
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.bodega import Bodega
from ewoa.inventory.models.documentos import Documento, EstadoEdicionChoices
from ewoa.inventory.models.tasa_impuestos import DianTarifaIva

_CERO = Decimal("0")
_CENTAVO = Decimal("0.01")


class ActivoFijoDocumentoService:
    """CRUD de detalle AF en Factura de Compra."""

    @staticmethod
    def _validar_permiso(user: AbstractUser | None, perm: str, action: str) -> None:
        if user is None or not getattr(user, "is_authenticated", False):
            raise ActivoFijoDocumentoPermissionError(action=action)
        if getattr(user, "is_superuser", False):
            return
        if not user.has_perm(perm):
            raise ActivoFijoDocumentoPermissionError(action=action)

    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        ActivoFijoDocumentoService._validar_permiso(
            user, "contabilidad.view_activofijodocumento", "consultar"
        )

    @staticmethod
    def validar_permiso_crear(user: AbstractUser | None) -> None:
        ActivoFijoDocumentoService._validar_permiso(
            user, "contabilidad.add_activofijodocumento", "crear"
        )

    @staticmethod
    def validar_permiso_modificar(user: AbstractUser | None) -> None:
        ActivoFijoDocumentoService._validar_permiso(
            user, "contabilidad.change_activofijodocumento", "modificar"
        )

    @staticmethod
    def validar_permiso_eliminar(user: AbstractUser | None) -> None:
        ActivoFijoDocumentoService._validar_permiso(
            user, "contabilidad.delete_activofijodocumento", "eliminar"
        )

    @staticmethod
    def _redondear(value: Decimal) -> Decimal:
        return value.quantize(_CENTAVO, rounding=ROUND_HALF_UP)

    @staticmethod
    def _parse_decimal(valor: Any, field: str, *, requerido: bool = True) -> Decimal:
        if valor is None or valor == "":
            if requerido:
                raise ActivoFijoDocumentoDatoRequeridoError(field)
            return _CERO
        try:
            resultado = Decimal(str(valor))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ActivoFijoDocumentoDatosInvalidosError(
                f"El campo {field} no es un número válido.",
                field=field,
            ) from exc
        return resultado

    @classmethod
    def calcular_totales(
        cls,
        *,
        cantidad: Decimal,
        valor_unitario: Decimal,
        porcentaje_iva: Decimal,
        descuento_porcentaje: Decimal = _CERO,
        descuento_valor: Decimal = _CERO,
    ) -> dict[str, Decimal]:
        """
        Fórmulas HU-AF-03:

        - descuento_total = (subtotal × %dto / 100) + descuento_valor
        - valor_iva = subtotal × %IVA / 100
        - valor_total = subtotal + valor_iva − descuento_total
        """
        if cantidad <= 0:
            raise ActivoFijoDocumentoDatosInvalidosError(
                "La cantidad debe ser mayor que cero.",
                field="cantidad",
            )
        if valor_unitario < 0:
            raise ActivoFijoDocumentoDatosInvalidosError(
                "El valor unitario no puede ser negativo.",
                field="valor_unitario",
            )
        if porcentaje_iva < 0:
            raise ActivoFijoDocumentoDatosInvalidosError(
                "El porcentaje IVA no puede ser negativo.",
                field="porcentaje_iva",
            )
        if descuento_porcentaje < 0:
            raise ActivoFijoDocumentoDatosInvalidosError(
                "El descuento porcentaje no puede ser negativo.",
                field="descuento_porcentaje",
            )
        if descuento_valor < 0:
            raise ActivoFijoDocumentoDatosInvalidosError(
                "El descuento valor no puede ser negativo.",
                field="descuento_valor",
            )
        if descuento_porcentaje > 0 and descuento_valor > 0:
            raise ActivoFijoDocumentoDescuentosExcluyentesError()

        subtotal = cantidad * valor_unitario
        descuento_total = cls._redondear(
            (subtotal * descuento_porcentaje / Decimal("100")) + descuento_valor
        )
        valor_iva = cls._redondear(subtotal * porcentaje_iva / Decimal("100"))
        valor_total = cls._redondear(subtotal + valor_iva - descuento_total)
        if valor_total < 0:
            raise ActivoFijoDocumentoDatosInvalidosError(
                "El valor total de la línea no puede ser negativo.",
                field="descuento_total",
            )
        return {
            "descuento_total": descuento_total,
            "valor_iva": valor_iva,
            "valor_total": valor_total,
        }

    @staticmethod
    def _cargar_documento(documento_id: int) -> Documento:
        try:
            return Documento.objects.select_related("tipo_de_documento").get(
                id=documento_id
            )
        except Documento.DoesNotExist as exc:
            raise ActivoFijoDocumentoDatosInvalidosError(
                "El documento no existe.",
                field="documento_id",
            ) from exc

    @staticmethod
    def _validar_documento_editable(documento: Documento) -> None:
        if documento.estado_edicion != EstadoEdicionChoices.EN_EDICION:
            raise ActivoFijoDocumentoDocumentoNoEditableError()
        if documento.anulado:
            raise ActivoFijoDocumentoDocumentoNoEditableError(
                "El documento está anulado."
            )
        if not documento.tipo_de_documento.activo:
            raise ActivoFijoDocumentoDocumentoNoEditableError(
                "El tipo de documento no está activo."
            )
        if not periodo_esta_abierto(documento.fecha.year, documento.fecha.month):
            raise ActivoFijoDocumentoDocumentoNoEditableError(
                "El período está cerrado o no existe para la fecha del documento."
            )
        clase = documento.tipo_de_documento.clase_documento
        if clase != TipoDocumentoConstants.CLASE_FACTURA_COMPRA:
            # También permitir NC/ND compra / doc soporte si en el futuro se reutiliza.
            allowed = {
                TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
                TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
                TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
                TipoDocumentoConstants.CLASE_DOC_SOPORTE,
            }
            if clase not in allowed:
                raise ActivoFijoDocumentoDatosInvalidosError(
                    "Solo se pueden registrar activos fijos en documentos de compra.",
                    field="documento_id",
                )

    @staticmethod
    def _cargar_activo_fijo_activo(activo_fijo_id: int) -> ActivoFijo:
        try:
            activo = ActivoFijo.objects.get(id=activo_fijo_id)
        except ActivoFijo.DoesNotExist as exc:
            raise ActivoFijoInactivoOEliminadoError() from exc
        if not activo.activo:
            raise ActivoFijoInactivoOEliminadoError()
        return activo

    @staticmethod
    def queryset_compras_vigentes():
        """Líneas de compra activas en documentos no anulados."""
        return ActivoFijoDocumento.objects.filter(
            activo=True,
            documento__anulado=False,
        )

    @classmethod
    def _validar_compra_unica(
        cls, activo_fijo_id: int, *, excluir_linea_id: int | None = None
    ) -> None:
        """Un activo fijo solo puede tener una línea de compra vigente."""
        qs = cls.queryset_compras_vigentes().filter(activo_fijo_id=activo_fijo_id)
        if excluir_linea_id is not None:
            qs = qs.exclude(pk=excluir_linea_id)
        if qs.exists():
            raise ActivoFijoDocumentoYaCompradoError()

    @staticmethod
    def _resolver_porcentaje_iva(payload: dict[str, Any]) -> Decimal:
        """
        IVA desde ``ttp_dian_tarifa_iva`` (igual que productos).

        Acepta ``impuesto_iva`` / ``impuesto_iva_id``. Si no viene, permite
        ``porcentaje_iva`` explícito (sin default).
        """
        raw_imp = payload.get("impuesto_iva_id", payload.get("impuesto_iva"))
        if raw_imp not in (None, ""):
            try:
                tarifa_id = int(raw_imp)
            except (TypeError, ValueError) as exc:
                raise ActivoFijoDocumentoDatosInvalidosError(
                    "El impuesto IVA no es válido.",
                    field="impuesto_iva",
                ) from exc
            tarifa = DianTarifaIva.objects.filter(pk=tarifa_id).first()
            if tarifa is None:
                raise ActivoFijoDocumentoDatosInvalidosError(
                    "La tarifa de IVA no existe.",
                    field="impuesto_iva",
                )
            if hasattr(tarifa, "activo") and tarifa.activo is False:
                raise ActivoFijoDocumentoDatosInvalidosError(
                    "La tarifa de IVA no está activa.",
                    field="impuesto_iva",
                )
            return Decimal(str(tarifa.porcentaje))

        if "porcentaje_iva" in payload and payload["porcentaje_iva"] not in (None, ""):
            return ActivoFijoDocumentoService._parse_decimal(
                payload["porcentaje_iva"], "porcentaje_iva"
            )

        return Decimal("0")

    @staticmethod
    def _cargar_bodega(bodega_id: int) -> Bodega:
        try:
            return Bodega.objects.get(id=bodega_id)
        except Bodega.DoesNotExist as exc:
            raise ActivoFijoDocumentoDatosInvalidosError(
                "La bodega no existe.",
                field="bodega_id",
            ) from exc

    @classmethod
    def _parse_payload(cls, payload: dict[str, Any]) -> dict[str, Any]:
        for field in (
            "documento_id",
            "activo_fijo_id",
            "bodega_id",
            "cantidad",
            "valor_unitario",
        ):
            if field not in payload or payload[field] in (None, ""):
                raise ActivoFijoDocumentoDatoRequeridoError(field)

        documento_id = int(payload["documento_id"])
        activo_fijo_id = int(payload["activo_fijo_id"])
        bodega_id = int(payload["bodega_id"])
        cantidad = cls._parse_decimal(payload["cantidad"], "cantidad")
        valor_unitario = cls._parse_decimal(payload["valor_unitario"], "valor_unitario")
        porcentaje_iva = cls._resolver_porcentaje_iva(payload)
        descuento_porcentaje = cls._parse_decimal(
            payload.get("descuento_porcentaje"),
            "descuento_porcentaje",
            requerido=False,
        )
        descuento_valor = cls._parse_decimal(
            payload.get("descuento_valor"),
            "descuento_valor",
            requerido=False,
        )
        calculados = cls.calcular_totales(
            cantidad=cantidad,
            valor_unitario=valor_unitario,
            porcentaje_iva=porcentaje_iva,
            descuento_porcentaje=descuento_porcentaje,
            descuento_valor=descuento_valor,
        )
        impuesto_iva_id = None
        raw_imp = payload.get("impuesto_iva_id", payload.get("impuesto_iva"))
        if raw_imp not in (None, ""):
            impuesto_iva_id = int(raw_imp)
        return {
            "documento_id": documento_id,
            "activo_fijo_id": activo_fijo_id,
            "bodega_id": bodega_id,
            "cantidad": cantidad,
            "valor_unitario": valor_unitario,
            "porcentaje_iva": porcentaje_iva,
            "impuesto_iva_id": impuesto_iva_id,
            "descuento_porcentaje": descuento_porcentaje,
            "descuento_valor": descuento_valor,
            **calculados,
        }

    @staticmethod
    def _actualizar_totales_cabecera(documento_id: int) -> None:
        """Recalcula totales de cabecera incluyendo ítems de inventario + AF."""
        from ewoa.inventory.services.documento_item_services import DocumentoItemService

        DocumentoItemService._actualizar_totales_documento(documento_id)

    @classmethod
    def sumar_totales_af_documento(cls, documento_id: int) -> dict[str, Decimal]:
        """Suma de líneas AF para complementar totales de cabecera."""
        totales = ActivoFijoDocumento.objects.filter(
            documento_id=documento_id
        ).aggregate(
            tot_valor_iva=Sum("valor_iva"),
            tot_descuento=Sum("descuento_total"),
            tot_gran_total=Sum("valor_total"),
        )
        return {
            "tot_valor_iva": Decimal(str(totales["tot_valor_iva"] or 0)),
            "tot_descuento": Decimal(str(totales["tot_descuento"] or 0)),
            "tot_gran_total": Decimal(str(totales["tot_gran_total"] or 0)),
        }

    @classmethod
    def listar(
        cls, user: AbstractUser, *, documento_id: int | None = None
    ) -> dict[str, Any]:
        cls.validar_permiso_ver(user)
        qs = ActivoFijoDocumento.objects.select_related(
            "activo_fijo", "bodega", "documento"
        )
        if documento_id is not None:
            qs = qs.filter(documento_id=documento_id)
        return {
            "message": "Líneas de activo fijo del documento",
            "data": ActivoFijoDocumentoSerializer(qs.order_by("id"), many=True).data,
        }

    @classmethod
    def obtener(cls, user: AbstractUser, pk: int) -> dict[str, Any]:
        cls.validar_permiso_ver(user)
        try:
            registro = ActivoFijoDocumento.objects.select_related(
                "activo_fijo", "bodega"
            ).get(pk=pk)
        except ActivoFijoDocumento.DoesNotExist as exc:
            raise ActivoFijoDocumentoNoEncontradoError() from exc
        return {
            "message": "Línea de activo fijo",
            "data": ActivoFijoDocumentoSerializer(registro).data,
        }

    @classmethod
    @atomic_tenant
    def adicionar(cls, user: AbstractUser, payload: dict[str, Any]) -> dict[str, Any]:
        cls.validar_permiso_crear(user)
        datos = cls._parse_payload(payload)
        documento = cls._cargar_documento(datos["documento_id"])
        cls._validar_documento_editable(documento)
        cls._cargar_activo_fijo_activo(datos["activo_fijo_id"])
        cls._validar_compra_unica(datos["activo_fijo_id"])
        cls._cargar_bodega(datos["bodega_id"])

        registro = ActivoFijoDocumento.objects.create(
            documento_id=datos["documento_id"],
            activo_fijo_id=datos["activo_fijo_id"],
            bodega_id=datos["bodega_id"],
            cantidad=datos["cantidad"],
            valor_unitario=datos["valor_unitario"],
            impuesto_iva_id=datos.get("impuesto_iva_id"),
            porcentaje_iva=datos["porcentaje_iva"],
            valor_iva=datos["valor_iva"],
            descuento_porcentaje=datos["descuento_porcentaje"],
            descuento_valor=datos["descuento_valor"],
            descuento_total=datos["descuento_total"],
            valor_total=datos["valor_total"],
            activo=True,
        )
        cls._actualizar_totales_cabecera(documento.id)
        registro.refresh_from_db()
        return {
            "message": "Línea de activo fijo registrada exitosamente",
            "data": ActivoFijoDocumentoSerializer(registro).data,
        }

    @classmethod
    @atomic_tenant
    def modificar(
        cls, user: AbstractUser, pk: int, payload: dict[str, Any]
    ) -> dict[str, Any]:
        cls.validar_permiso_modificar(user)
        try:
            registro = ActivoFijoDocumento.objects.select_related("documento").get(
                pk=pk
            )
        except ActivoFijoDocumento.DoesNotExist as exc:
            raise ActivoFijoDocumentoNoEncontradoError() from exc

        # Mantener documento_id de la línea si no viene.
        payload = {**payload}
        payload.setdefault("documento_id", registro.documento_id)
        datos = cls._parse_payload(payload)
        if datos["documento_id"] != registro.documento_id:
            raise ActivoFijoDocumentoDatosInvalidosError(
                "No se puede cambiar el documento de la línea.",
                field="documento_id",
            )
        documento = cls._cargar_documento(datos["documento_id"])
        cls._validar_documento_editable(documento)
        cls._cargar_activo_fijo_activo(datos["activo_fijo_id"])
        cls._validar_compra_unica(datos["activo_fijo_id"], excluir_linea_id=registro.pk)
        cls._cargar_bodega(datos["bodega_id"])

        registro.activo_fijo_id = datos["activo_fijo_id"]
        registro.bodega_id = datos["bodega_id"]
        registro.cantidad = datos["cantidad"]
        registro.valor_unitario = datos["valor_unitario"]
        registro.impuesto_iva_id = datos.get("impuesto_iva_id")
        registro.porcentaje_iva = datos["porcentaje_iva"]
        registro.valor_iva = datos["valor_iva"]
        registro.descuento_porcentaje = datos["descuento_porcentaje"]
        registro.descuento_valor = datos["descuento_valor"]
        registro.descuento_total = datos["descuento_total"]
        registro.valor_total = datos["valor_total"]
        registro.save()

        cls._actualizar_totales_cabecera(documento.id)
        registro.refresh_from_db()
        return {
            "message": "Línea de activo fijo modificada exitosamente",
            "data": ActivoFijoDocumentoSerializer(registro).data,
        }

    @classmethod
    @atomic_tenant
    def eliminar(cls, user: AbstractUser, pk: int) -> dict[str, Any]:
        cls.validar_permiso_eliminar(user)
        try:
            registro = ActivoFijoDocumento.objects.select_related("documento").get(
                pk=pk
            )
        except ActivoFijoDocumento.DoesNotExist as exc:
            raise ActivoFijoDocumentoNoEncontradoError() from exc
        documento = registro.documento
        cls._validar_documento_editable(documento)
        documento_id = documento.id
        data = ActivoFijoDocumentoSerializer(registro).data
        registro.delete()
        cls._actualizar_totales_cabecera(documento_id)
        return {
            "message": "Línea de activo fijo eliminada exitosamente",
            "data": data,
        }
