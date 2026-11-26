"""
Servicios — maestro de activos fijos (HU-AF-02).

CRUD en tenant ERP. El «tipo de activo» es ``ctm_tipo_activo_fijo``
(catálogo admin sincronizado).
"""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db.models import IntegerField, Max
from django.db.models.functions import Cast, Substr

from ewoa.contabilidad.errors.errores_activo_fijo import (
    ActivoFijoDatoRequeridoError,
    ActivoFijoDatosInvalidosError,
    ActivoFijoEnUsoError,
    ActivoFijoNoEncontradoError,
    ActivoFijoPermissionError,
    ActivoFijoTipoInactivoError,
)
from ewoa.contabilidad.models.activo_fijo import ActivoFijo
from ewoa.contabilidad.models.regla_depreciacion_activo_fijo import (
    ReglaDepreciacionActivoFijo,
)
from ewoa.contabilidad.serializers.activo_fijo import ActivoFijoSerializer
from ewoa.contabilidad.utils.s3_activos_fijos import (
    delete_activo_fijo_foto_from_s3,
    is_base64_image,
    is_s3_key,
    upload_activo_fijo_foto_base64_to_s3,
)
from ewoa.core.tenant_transaction import atomic_tenant

_CODIGO_PREFIJO = "AF"
_CODIGO_PADDING = 6
_CAMPO_TIPO = "regla_depreciacion_id"


class ActivoFijoService:
    """Casos de uso del maestro de activos fijos."""

    @staticmethod
    def _validar_permiso(user: AbstractUser | None, perm: str, action: str) -> None:
        if user is None or not getattr(user, "is_authenticated", False):
            raise ActivoFijoPermissionError(action=action)
        if getattr(user, "is_superuser", False):
            return
        if not user.has_perm(perm):
            raise ActivoFijoPermissionError(action=action)

    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        ActivoFijoService._validar_permiso(
            user, "contabilidad.view_activofijo", "consultar"
        )

    @staticmethod
    def validar_permiso_crear(user: AbstractUser | None) -> None:
        ActivoFijoService._validar_permiso(user, "contabilidad.add_activofijo", "crear")

    @staticmethod
    def validar_permiso_modificar(user: AbstractUser | None) -> None:
        ActivoFijoService._validar_permiso(
            user, "contabilidad.change_activofijo", "modificar"
        )

    @staticmethod
    def validar_permiso_eliminar(user: AbstractUser | None) -> None:
        ActivoFijoService._validar_permiso(
            user, "contabilidad.delete_activofijo", "eliminar"
        )

    @staticmethod
    def _serializar(registro: ActivoFijo) -> dict[str, Any]:
        return ActivoFijoSerializer(registro).data

    @staticmethod
    def _campo_vacio(valor: Any) -> bool:
        return valor is None or (isinstance(valor, str) and not valor.strip())

    @staticmethod
    def _parse_descripcion(valor: Any) -> str:
        if ActivoFijoService._campo_vacio(valor):
            raise ActivoFijoDatoRequeridoError("descripcion")
        descripcion = str(valor).strip()
        if not descripcion:
            raise ActivoFijoDatoRequeridoError("descripcion")
        if len(descripcion) > 255:
            raise ActivoFijoDatosInvalidosError(
                "La descripción no puede superar 255 caracteres.",
                field="descripcion",
            )
        return descripcion

    @staticmethod
    def _parse_vida_util(valor: Any, *, requerido: bool = False) -> int | None:
        if valor is None or valor == "":
            if requerido:
                raise ActivoFijoDatoRequeridoError("vida_util")
            return None
        if isinstance(valor, bool):
            raise ActivoFijoDatosInvalidosError(
                "El campo vida útil no es válido.", field="vida_util"
            )
        try:
            vida = int(valor)
        except (TypeError, ValueError) as exc:
            raise ActivoFijoDatosInvalidosError(
                "El campo vida útil no es válido.", field="vida_util"
            ) from exc
        if vida <= 0:
            raise ActivoFijoDatosInvalidosError(
                "La vida útil debe ser mayor a cero.", field="vida_util"
            )
        return vida

    @staticmethod
    def _regla_id_desde_payload(payload: dict[str, Any]) -> Any:
        """Acepta ``regla_depreciacion_id`` o alias ``tipo_activo_fijo_id``."""
        if not ActivoFijoService._campo_vacio(payload.get("regla_depreciacion_id")):
            return payload.get("regla_depreciacion_id")
        return payload.get("tipo_activo_fijo_id")

    @staticmethod
    def _obtener_regla(
        regla_id: Any, *, exigir_activo: bool
    ) -> ReglaDepreciacionActivoFijo:
        if ActivoFijoService._campo_vacio(regla_id):
            raise ActivoFijoDatoRequeridoError("tipo_activo_fijo_id")
        try:
            regla_pk = int(regla_id)
        except (TypeError, ValueError) as exc:
            raise ActivoFijoDatosInvalidosError(
                "El tipo de activo no es válido.",
                field="tipo_activo_fijo_id",
            ) from exc
        try:
            regla = ReglaDepreciacionActivoFijo.objects.get(pk=regla_pk)
        except ReglaDepreciacionActivoFijo.DoesNotExist as exc:
            raise ActivoFijoDatosInvalidosError(
                "El tipo de activo no existe.",
                field="tipo_activo_fijo_id",
            ) from exc
        if exigir_activo and not regla.activo:
            raise ActivoFijoTipoInactivoError()
        return regla

    @staticmethod
    def _generar_codigo() -> str:
        qs = ActivoFijo.objects.select_for_update().filter(
            codigo__regex=rf"^{_CODIGO_PREFIJO}\d{{{_CODIGO_PADDING}}}$"
        )
        max_num = qs.aggregate(
            max_num=Max(
                Cast(Substr("codigo", len(_CODIGO_PREFIJO) + 1), IntegerField())
            )
        ).get("max_num")
        siguiente = 1 if max_num is None else int(max_num) + 1
        return f"{_CODIGO_PREFIJO}{siguiente:0{_CODIGO_PADDING}d}"

    @staticmethod
    def tiene_movimientos_compra(activo: ActivoFijo) -> bool:
        from ewoa.contabilidad.services.activo_fijo_documento_service import (
            ActivoFijoDocumentoService,
        )

        return (
            ActivoFijoDocumentoService.queryset_compras_vigentes()
            .filter(
                activo_fijo_id=activo.id,
            )
            .exists()
        )

    @staticmethod
    def valor_adquisicion_compra(activo: ActivoFijo):
        """
        Costo de adquisición sugerido para depreciación:

        ``(cantidad × valor_unitario) − descuento_total`` de la compra no anulada.
        """
        from decimal import Decimal

        from ewoa.contabilidad.services.activo_fijo_documento_service import (
            ActivoFijoDocumentoService,
        )

        linea = (
            ActivoFijoDocumentoService.queryset_compras_vigentes()
            .filter(activo_fijo_id=activo.id)
            .order_by("id")
            .first()
        )
        if linea is None:
            return None
        subtotal = Decimal(str(linea.cantidad)) * Decimal(str(linea.valor_unitario))
        return (subtotal - Decimal(str(linea.descuento_total or 0))).quantize(
            Decimal("0.01")
        )

    @staticmethod
    def listar(
        user: AbstractUser,
        *,
        regla_depreciacion_id: int | None = None,
        tipo_activo_fijo_id: int | None = None,
        activo: bool | None = None,
        solo_seleccionables: bool = False,
        solo_para_depreciar: bool = False,
    ) -> dict[str, Any]:
        ActivoFijoService.validar_permiso_ver(user)
        qs = ActivoFijo.objects.select_related("regla_depreciacion").all()
        if solo_seleccionables:
            qs = qs.filter(activo=True).exclude(
                documentos_compra__activo=True,
                documentos_compra__documento__anulado=False,
            )
        elif activo is not None:
            qs = qs.filter(activo=activo)
        if solo_para_depreciar:
            qs = qs.filter(
                activo=True,
                documentos_compra__documento__anulado=False,
                config_depreciacion__isnull=True,
            )
        filtro_regla = regla_depreciacion_id
        if filtro_regla is None:
            filtro_regla = tipo_activo_fijo_id
        if filtro_regla is not None:
            qs = qs.filter(regla_depreciacion_id=filtro_regla)
        registros = qs.order_by("descripcion", "id").distinct()
        return {
            "message": "Activos fijos",
            "data": ActivoFijoSerializer(registros, many=True).data,
        }

    @staticmethod
    def obtener_por_id(user: AbstractUser, registro_id: int) -> dict[str, Any]:
        ActivoFijoService.validar_permiso_ver(user)
        try:
            registro = ActivoFijo.objects.select_related("regla_depreciacion").get(
                pk=registro_id
            )
        except ActivoFijo.DoesNotExist as exc:
            raise ActivoFijoNoEncontradoError() from exc
        return {
            "message": "Activo fijo",
            "data": ActivoFijoService._serializar(registro),
        }

    @staticmethod
    def _aplicar_foto(
        user: AbstractUser,
        registro: ActivoFijo,
        foto_raw,
        *,
        foto_anterior: str | None = None,
    ) -> None:
        """
        Igual que productos: el front envía base64; en BD queda la key S3.
        ``foto`` vacío elimina la imagen.
        """
        if foto_raw in (None, ""):
            if is_s3_key(foto_anterior):
                delete_activo_fijo_foto_from_s3(foto_anterior)
            registro.foto = None
            registro.save(update_fields=["foto"])
            return

        if is_base64_image(foto_raw):
            nueva_key = upload_activo_fijo_foto_base64_to_s3(
                foto_base64=foto_raw,
                user=user,
                activo_fijo_id=registro.id,
            )
            if not nueva_key:
                raise ActivoFijoDatosInvalidosError(
                    "No fue posible subir la foto del activo fijo a S3.",
                    field="foto",
                )
            if is_s3_key(foto_anterior):
                delete_activo_fijo_foto_from_s3(foto_anterior)
            registro.foto = nueva_key
            registro.save(update_fields=["foto"])
            return

        if is_s3_key(foto_raw):
            # Reenvío de la misma key (p. ej. PUT sin cambiar imagen).
            registro.foto = foto_raw.strip()
            registro.save(update_fields=["foto"])
            return

        raise ActivoFijoDatosInvalidosError(
            "Formato de foto inválido. Envíe la imagen en base64 "
            "(data:image/...;base64,...) como en productos.",
            field="foto",
        )

    @staticmethod
    @atomic_tenant
    def adicionar(user: AbstractUser, payload: dict) -> ActivoFijo:
        ActivoFijoService.validar_permiso_crear(user)
        descripcion = ActivoFijoService._parse_descripcion(payload.get("descripcion"))
        regla = ActivoFijoService._obtener_regla(
            ActivoFijoService._regla_id_desde_payload(payload),
            exigir_activo=True,
        )
        vida_util = ActivoFijoService._parse_vida_util(payload.get("vida_util"))
        if vida_util is None:
            vida_util = int(regla.vida_util_meses)
        activo = bool(payload.get("activo", True))
        codigo = ActivoFijoService._generar_codigo()
        registro = ActivoFijo.objects.create(
            codigo=codigo,
            descripcion=descripcion,
            regla_depreciacion=regla,
            vida_util=vida_util,
            foto=None,
            activo=activo,
            created_by=user if getattr(user, "is_authenticated", False) else None,
            updated_by=user if getattr(user, "is_authenticated", False) else None,
        )
        foto_raw = payload.get("foto")
        if foto_raw not in (None, ""):
            ActivoFijoService._aplicar_foto(user, registro, foto_raw)
        return registro

    @staticmethod
    @atomic_tenant
    def modificar(
        user: AbstractUser, registro: ActivoFijo, payload: dict
    ) -> ActivoFijo:
        ActivoFijoService.validar_permiso_modificar(user)
        descripcion = ActivoFijoService._parse_descripcion(payload.get("descripcion"))

        if "regla_depreciacion_id" in payload or "tipo_activo_fijo_id" in payload:
            regla_id = ActivoFijoService._regla_id_desde_payload(payload)
        else:
            regla_id = registro.regla_depreciacion_id
        if ActivoFijoService._campo_vacio(regla_id):
            raise ActivoFijoDatoRequeridoError("tipo_activo_fijo_id")
        regla_cambia = int(regla_id) != registro.regla_depreciacion_id
        regla = ActivoFijoService._obtener_regla(regla_id, exigir_activo=regla_cambia)

        if "vida_util" in payload:
            vida_util = ActivoFijoService._parse_vida_util(payload.get("vida_util"))
        else:
            vida_util = registro.vida_util

        activo = bool(payload["activo"]) if "activo" in payload else registro.activo
        foto_anterior = registro.foto

        registro.descripcion = descripcion
        registro.regla_depreciacion = regla
        registro.vida_util = vida_util
        registro.activo = activo
        registro.updated_by = user if getattr(user, "is_authenticated", False) else None
        registro.save()

        if "foto" in payload:
            ActivoFijoService._aplicar_foto(
                user,
                registro,
                payload.get("foto"),
                foto_anterior=foto_anterior,
            )
        return registro

    @staticmethod
    @atomic_tenant
    def inactivar(user: AbstractUser, registro: ActivoFijo) -> ActivoFijo:
        ActivoFijoService.validar_permiso_modificar(user)
        registro.activo = False
        registro.updated_by = user if getattr(user, "is_authenticated", False) else None
        registro.save(update_fields=["activo", "updated_by", "updated_at"])
        return registro

    @staticmethod
    @atomic_tenant
    def eliminar(user: AbstractUser, registro: ActivoFijo) -> None:
        ActivoFijoService.validar_permiso_eliminar(user)
        if ActivoFijoService.tiene_movimientos_compra(registro):
            raise ActivoFijoEnUsoError()
        if is_s3_key(registro.foto):
            delete_activo_fijo_foto_from_s3(registro.foto)
        registro.delete()
