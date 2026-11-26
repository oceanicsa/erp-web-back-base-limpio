"""Servicios — catálogo de gastos (HU-01)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from dateutil.relativedelta import relativedelta
from django.db import IntegrityError
from django.db.models import Count, QuerySet
from django.utils import timezone

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_all_service import DeleteAllService
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.errors.errores_gasto import (
    GastoAlreadyExistsError,
    GastoCategoriaInvalidaError,
    GastoDatosInvalidosError,
    GastoInUseError,
    GastoNotFoundError,
    GastoPermissionError,
    GastoRequiredFieldError,
)
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.models.gasto import CategoriaGasto, Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento
from ewoa.inventory.serializers.gasto import GastoSerializer
from ewoa.inventory.utils.s3_gastos import (
    delete_gasto_foto_from_s3,
    is_base64_image,
    is_s3_key,
    is_s3_key_gasto_del_tenant,
    upload_gasto_foto_base64_to_s3,
)

_TOP_USADOS_LIMITE_DEFAULT = 10
_TOP_USADOS_LIMITE_MAX = 50
_TOP_USADOS_MESES = 2
_CLASES_COMPRA_TOP = frozenset(
    {
        TipoDocumentoConstants.CLASE_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_ND_FACTURA_COMPRA,
        TipoDocumentoConstants.CLASE_DOC_SOPORTE,
        TipoDocumentoConstants.CLASE_NOTA_AJUSTE_DOC_SOPORTE,
    }
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

_PERM = {
    "create": "inventory.add_gasto",
    "read": "inventory.view_gasto",
    "update": "inventory.change_gasto",
    "delete": "inventory.delete_gasto",
}


def _siguiente_codigo_gasto() -> str:
    """Genera G000001, G000002… a partir del máximo numérico G\\d+ (con bloqueo)."""
    max_n = 0
    qs = Gasto.objects.select_for_update().filter(codigo__regex=r"^G\d+$")
    for codigo in qs.values_list("codigo", flat=True).iterator():
        m = re.match(r"^G(\d+)$", codigo or "")
        if m:
            max_n = max(max_n, int(m.group(1)))
    return f"G{max_n + 1:06d}"


def _query_valor(params: dict, key: str, default: Any = None) -> Any:
    """Normaliza QueryDict/listas de DRF a un valor escalar."""
    if key not in params:
        return default
    valor = params.get(key, default)
    if isinstance(valor, (list, tuple)):
        return valor[0] if valor else default
    return valor


def _parse_bool(valor: Any, default: bool = True) -> bool:
    if isinstance(valor, (list, tuple)):
        valor = valor[0] if valor else None
    if valor is None:
        return default
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, str):
        return valor.lower() in ("1", "true", "si", "sí", "yes")
    return bool(valor)


class GastoService:
    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        if not user.is_authenticated:
            raise GastoPermissionError()
        perm = _PERM.get(action)
        if not perm:
            raise AccionInvalidaError(action)
        if not user.has_perm(perm):
            raise GastoPermissionError(action)

    @classmethod
    def queryset_listado(
        cls,
        params: dict | None = None,
        *,
        base_queryset: QuerySet[Gasto] | None = None,
    ) -> QuerySet[Gasto]:
        qs = base_queryset or Gasto.objects.select_related("categoria").all()
        return cls.aplicar_filtros_listado(qs, params)

    @classmethod
    def aplicar_filtros_listado(
        cls,
        qs: QuerySet[Gasto],
        params: dict | None = None,
    ) -> QuerySet[Gasto]:
        params = params or {}

        solo = str(_query_valor(params, "solo_seleccionables", "") or "").lower()
        if solo in ("1", "true", "si", "sí"):
            qs = qs.filter(activo=True)
        elif "activo" in params and _query_valor(params, "activo") not in (None, ""):
            qs = qs.filter(activo=_parse_bool(_query_valor(params, "activo")))

        cat = _query_valor(params, "categoria_id") or _query_valor(params, "categoria")
        if cat not in (None, ""):
            qs = qs.filter(categoria_id=int(cat))

        codigo = str(_query_valor(params, "codigo") or "").strip()
        if codigo:
            qs = qs.filter(codigo__icontains=codigo)

        nombre = str(_query_valor(params, "nombre") or "").strip()
        if nombre:
            qs = qs.filter(nombre__icontains=nombre)

        return qs.order_by("nombre", "id")

    @classmethod
    def _resolver_categoria(cls, raw: Any) -> CategoriaGasto | None:
        if raw in (None, ""):
            return None
        try:
            cat = CategoriaGasto.objects.get(pk=int(raw))
        except (CategoriaGasto.DoesNotExist, TypeError, ValueError) as exc:
            raise GastoCategoriaInvalidaError() from exc
        if not cat.activo:
            raise GastoCategoriaInvalidaError()
        return cat

    @classmethod
    def _parse(cls, data: dict[str, Any], *, exclude_id: int | None = None) -> dict:
        nombre = (data.get("nombre") or "").strip()
        if not nombre:
            raise GastoRequiredFieldError("nombre")

        codigo_raw = data.get("codigo")
        codigo = str(codigo_raw).strip().upper() if codigo_raw not in (None, "") else ""
        if not codigo:
            codigo = _siguiente_codigo_gasto()

        qs_cod = Gasto.objects.filter(codigo__iexact=codigo)
        qs_nom = Gasto.objects.filter(nombre__iexact=nombre)
        if exclude_id:
            qs_cod = qs_cod.exclude(id=exclude_id)
            qs_nom = qs_nom.exclude(id=exclude_id)
        if qs_cod.exists():
            raise GastoAlreadyExistsError("codigo")
        if qs_nom.exists():
            raise GastoAlreadyExistsError("nombre")

        categoria = cls._resolver_categoria(
            data.get("categoria_id", data.get("categoria"))
        )
        activo = _parse_bool(data.get("activo"), default=True)
        return {
            "codigo": codigo,
            "nombre": nombre,
            "categoria": categoria,
            "activo": activo,
        }

    @classmethod
    def _validar_foto_raw(cls, foto_raw: Any) -> None:
        if foto_raw in (None, ""):
            return
        if is_base64_image(foto_raw) or is_s3_key(foto_raw):
            return
        raise GastoDatosInvalidosError(
            "Formato de imagen inválido.",
            field="foto",
        )

    @classmethod
    def _aplicar_foto_en_create(
        cls, user: "AbstractUser", registro: Gasto, data: dict[str, Any]
    ) -> None:
        if "foto" not in data:
            return
        foto_raw = data.get("foto")
        cls._validar_foto_raw(foto_raw)
        if foto_raw in (None, ""):
            return
        # Igual que productos: en create solo se acepta base64 (subida controlada).
        if is_s3_key(foto_raw):
            raise GastoDatosInvalidosError(
                "Envíe la imagen en base64; no se aceptan keys S3 en la creación.",
                field="foto",
            )
        if is_base64_image(foto_raw):
            s3_key = upload_gasto_foto_base64_to_s3(
                foto_base64=foto_raw,
                user=user,
                gasto_id=registro.id,
            )
            if not s3_key:
                raise GastoDatosInvalidosError(
                    "No fue posible guardar la imagen del gasto.",
                    field="foto",
                )
            registro.foto = s3_key
            registro.save(update_fields=["foto"])

    @classmethod
    def _aplicar_foto_en_update(
        cls, user: "AbstractUser", registro: Gasto, data: dict[str, Any]
    ) -> None:
        if "foto" not in data:
            return
        foto_raw = data.get("foto")
        foto_anterior = getattr(registro, "foto", None)
        cls._validar_foto_raw(foto_raw)

        if foto_raw in (None, ""):
            if is_s3_key(foto_anterior):
                delete_gasto_foto_from_s3(foto_anterior)
            registro.foto = None
            registro.save(update_fields=["foto"])
            return

        if is_base64_image(foto_raw):
            s3_key = upload_gasto_foto_base64_to_s3(
                foto_base64=foto_raw,
                user=user,
                gasto_id=registro.id,
            )
            if not s3_key:
                raise GastoDatosInvalidosError(
                    "No fue posible guardar la imagen del gasto.",
                    field="foto",
                )
            if is_s3_key(foto_anterior):
                delete_gasto_foto_from_s3(foto_anterior)
            registro.foto = s3_key
            registro.save(update_fields=["foto"])
            return

        if is_s3_key(foto_raw):
            key = str(foto_raw).strip()
            if key == (str(foto_anterior).strip() if foto_anterior else ""):
                return
            if not is_s3_key_gasto_del_tenant(key, user, registro.id):
                raise GastoDatosInvalidosError(
                    "La key S3 no pertenece a este gasto/tenant.",
                    field="foto",
                )
            registro.foto = key
            registro.save(update_fields=["foto"])

    @classmethod
    @atomic_tenant
    def create(cls, user: "AbstractUser", data: dict) -> dict:
        cls.validate_permissions(user, "create")
        campos = cls._parse(data)
        try:
            registro = Gasto.objects.create(**campos)
        except IntegrityError:
            # Carrera en código autogenerado: recalcular y reintentar una vez.
            if not data.get("codigo"):
                campos["codigo"] = _siguiente_codigo_gasto()
                registro = Gasto.objects.create(**campos)
            else:
                raise GastoAlreadyExistsError("codigo") from None
        cls._aplicar_foto_en_create(user, registro, data)
        registro.refresh_from_db()
        return {
            "message": "Gasto creado exitosamente",
            "data": GastoSerializer(registro).data,
        }

    @classmethod
    @atomic_tenant
    def update(cls, user: "AbstractUser", pk: int, data: dict) -> dict:
        cls.validate_permissions(user, "update")
        try:
            registro = Gasto.objects.select_related("categoria").get(pk=pk)
        except Gasto.DoesNotExist as exc:
            raise GastoNotFoundError() from exc
        campos = cls._parse(data, exclude_id=pk)
        for k, v in campos.items():
            setattr(registro, k, v)
        registro.save()
        cls._aplicar_foto_en_update(user, registro, data)
        registro.refresh_from_db()
        return {
            "message": "Gasto modificado exitosamente",
            "data": GastoSerializer(registro).data,
        }

    @classmethod
    @atomic_tenant
    def delete(cls, user: "AbstractUser", pk: int) -> dict:
        cls.validate_permissions(user, "delete")
        try:
            registro = Gasto.objects.get(pk=pk)
        except Gasto.DoesNotExist as exc:
            raise GastoNotFoundError() from exc
        if registro.tiene_movimientos():
            raise GastoInUseError()
        if is_s3_key(registro.foto):
            delete_gasto_foto_from_s3(registro.foto)
        registro.delete()
        return {"message": "Gasto eliminado exitosamente"}

    @classmethod
    def get_by_id(cls, user: "AbstractUser", pk: int) -> dict:
        cls.validate_permissions(user, "read")
        try:
            registro = Gasto.objects.select_related("categoria").get(pk=pk)
        except Gasto.DoesNotExist as exc:
            raise GastoNotFoundError() from exc
        return {"data": GastoSerializer(registro).data}

    @classmethod
    def obtener_top_usados(
        cls,
        user: "AbstractUser",
        *,
        limite: int | None = None,
    ) -> dict[str, Any]:
        """
        Top N gastos más usados en FC/soporte (análogo a top_ventas de productos).

        Ranking: cantidad de líneas ``GastoDocumento`` en documentos no anulados,
        edición cerrada, últimos 2 meses; solo gastos activos.
        """
        cls.validate_permissions(user, "read")
        try:
            n = int(limite) if limite not in (None, "") else _TOP_USADOS_LIMITE_DEFAULT
        except (TypeError, ValueError):
            n = _TOP_USADOS_LIMITE_DEFAULT
        n = max(1, min(n, _TOP_USADOS_LIMITE_MAX))

        hoy = timezone.localdate()
        fecha_desde = hoy - relativedelta(months=_TOP_USADOS_MESES)
        ranking = list(
            GastoDocumento.objects.filter(
                documento__anulado=False,
                documento__estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
                documento__fecha__gte=fecha_desde,
                documento__fecha__lte=hoy,
                documento__tipo_de_documento__clase_documento__in=_CLASES_COMPRA_TOP,
                gasto__activo=True,
            )
            .values("gasto_id")
            .annotate(veces_usado=Count("id"))
            .order_by("-veces_usado", "gasto_id")[:n]
        )
        if not ranking:
            return {
                "message": "Top gastos más usados",
                "data": [],
            }

        veces_por_id = {r["gasto_id"]: int(r["veces_usado"]) for r in ranking}
        ordered_ids = [r["gasto_id"] for r in ranking]
        gastos_map = {
            g.id: g
            for g in Gasto.objects.filter(
                id__in=ordered_ids, activo=True
            ).select_related("categoria")
        }
        data: list[dict[str, Any]] = []
        orden = 0
        for gasto_id in ordered_ids:
            gasto = gastos_map.get(gasto_id)
            if gasto is None:
                continue
            orden += 1
            payload = GastoSerializer(gasto).data
            data.append(
                {
                    "orden": orden,
                    "veces_usado": veces_por_id[gasto_id],
                    **payload,
                }
            )
        return {
            "message": "Top gastos más usados",
            "data": data,
        }

    @staticmethod
    def delete_all(request):
        GastoService.validate_permissions(request.user, "delete")
        return DeleteAllService.delete_all_safe(
            model_class=Gasto,
            user=request.user,
            permission_name="inventory.delete_gasto",
            model_name_plural="gastos",
            request=request,
        )
