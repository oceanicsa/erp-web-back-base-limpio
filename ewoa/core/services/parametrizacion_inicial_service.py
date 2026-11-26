"""Servicio del wizard de parametrización inicial (pasos 1–6).

Paso 1: datos comerciales de SuscriptorEmpresa (BD default / admin API fallback). Paso
2: régimen de la empresa + configuraciones del tenant (IVA incluido, defaults). Paso 3:
responsabilidad INC + tarifa INC por defecto en productos. Paso 4: facturación
electrónica (tipos de documento FV, FC, NC). Paso 5: manejo de inventario
(producto_default_maneja_existencias). Paso 6: propina, bolsa y domicilio en
Facturación/POS        (cab_req_propina, cab_req_inc_bolsa, cab_req_domicilio en tipos
Factura Venta).
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any, Optional

from django.db import transaction
from django.utils.translation import gettext as _

from ewoa.core.errors.errores_empresa_comercial import EmpresaComercialValidationError
from ewoa.core.errors.errores_parametrizacion_inicial import (
    ParametrizacionAdminNoDisponibleError,
    ParametrizacionDatosGeneralesInvalidosError,
    ParametrizacionRegimenNoEncontradoError,
    ParametrizacionSinEmpresaError,
    ParametrizacionTarifaIncNoEncontradaError,
    ParametrizacionTarifaIncRequeridaError,
    ParametrizacionTarifaIvaNoEncontradaError,
)
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.services.empresa_comercial_service import (
    get_empresa_comercial,
    patch_empresa_comercial,
)
from ewoa.core.services.parametrizacion_bolsa_helpers import (
    CONFIG_EMPRESA_MANEJA_BOLSA,
    aplicar_cab_req_bolsa_tipos,
    listar_tipos_documento_bolsa,
    obtener_estado_maneja_bolsa,
)
from ewoa.core.services.parametrizacion_domicilio_helpers import (
    CONFIG_EMPRESA_MANEJA_DOMICILIO,
    aplicar_cab_req_domicilio_tipos,
    listar_tipos_documento_domicilio,
    obtener_estado_maneja_domicilio,
)
from ewoa.core.services.parametrizacion_facturacion_electronica_helpers import (
    CONFIG_EMPRESA_MANEJA_FACTURACION_ELECTRONICA,
    deshabilitar_tipos_documento_electronico,
    listar_tipos_documento_facturacion_electronica,
    restaurar_tipos_documento_electronico,
)
from ewoa.core.services.parametrizacion_propina_helpers import (
    CONFIG_EMPRESA_MANEJA_PROPINA,
    aplicar_cab_req_propina_tipos,
    listar_tipos_documento_propina,
    obtener_estado_maneja_propina,
)
from ewoa.core.views.configuracion_general import _company_db_alias_for_request
from ewoa.inventory.models.tasa_impuestos import DianTarifaInc, DianTarifaIva
from ewoa.inventory.models.tipo_inventario import (
    TipoDeInventario,
    TipoInventarioClasificacionChoices,
)
from ewoa.inventory.services.tipo_inventario_default_resolver import (
    resolver_tipo_inventario_id_por_clasificacion,
)

logger = logging.getLogger(__name__)

REGIMEN_DESCRIPCION_RESPONSABLE = "Responsable de IVA"
REGIMEN_DESCRIPCION_NO_RESPONSABLE = "No responsable de IVA"

CONFIG_EMPRESA_IMPUESTO_INCLUIDO = "empresa_impuesto_incluido_en_precio"
CONFIG_TERCERO_DEFAULT_RESPONSABLE_IVA = "tercero_default_responsable_iva"
CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA = "producto_default_tarifa_iva"
CONFIG_EMPRESA_RESPONSABLE_INC = "empresa_responsable_inc"
CONFIG_PRODUCTO_DEFAULT_TARIFA_INC = "producto_default_tarifa_inc"
CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS = "producto_default_maneja_existencias"
CONFIG_PRODUCTO_DEFAULT_TIPO_INVENTARIO = "producto_default_tipo_inventario"

_CONFIG_UNSET = object()


def _empresa_id_usuario(user) -> int:
    empresa_id = getattr(user, "empresa_id", None)
    if not empresa_id:
        raise ParametrizacionSinEmpresaError()
    return int(empresa_id)


def _normalizar_descripcion(valor: str) -> str:
    return (valor or "").strip().casefold()


def resolver_regimen_id(regimenes: list[dict[str, Any]], responsable_iva: bool) -> int:
    objetivo = (
        REGIMEN_DESCRIPCION_RESPONSABLE
        if responsable_iva
        else REGIMEN_DESCRIPCION_NO_RESPONSABLE
    )
    objetivo_norm = _normalizar_descripcion(objetivo)
    for item in regimenes:
        if _normalizar_descripcion(item.get("descripcion", "")) == objetivo_norm:
            return int(item["id"])
    raise ParametrizacionRegimenNoEncontradoError()


def inferir_responsable_iva_desde_regimen(
    regimen_id: Optional[int], regimenes: list[dict[str, Any]]
) -> Optional[bool]:
    from ewoa.inventory.services.tarifa_iva_regimen import (
        es_regimen_no_responsable_iva,
        responsable_iva_desde_descripcion_regimen,
    )

    if regimen_id is None:
        return None
    desc_por_id = {
        int(r["id"]): str(r.get("descripcion", "") or "")
        for r in regimenes
        if r.get("id") is not None
    }
    descripcion = desc_por_id.get(int(regimen_id))
    if descripcion is None:
        return None
    if es_regimen_no_responsable_iva(descripcion):
        return False
    return responsable_iva_desde_descripcion_regimen(descripcion)


def resolver_tarifa_iva_por_defecto(responsable_iva: bool) -> DianTarifaIva:
    qs = DianTarifaIva.objects.filter(activo=True)
    if responsable_iva:
        tarifa = (
            qs.filter(
                porcentaje=Decimal("19"),
                exento=False,
                excluido=False,
            )
            .order_by("id")
            .first()
        )
        if tarifa:
            return tarifa
        tarifa = (
            qs.filter(exento=False, excluido=False)
            .exclude(porcentaje=Decimal("0"))
            .order_by("-porcentaje", "id")
            .first()
        )
    else:
        tarifa = (
            qs.filter(
                porcentaje=Decimal("0"),
                exento=False,
                excluido=False,
            )
            .order_by("id")
            .first()
        )
        if not tarifa:
            tarifa = (
                qs.filter(excluido=True, porcentaje=Decimal("0")).order_by("id").first()
            )
        if not tarifa:
            tarifa = (
                qs.filter(exento=True, porcentaje=Decimal("0")).order_by("id").first()
            )
        if not tarifa:
            tarifa = qs.filter(porcentaje=Decimal("0")).order_by("id").first()
    if not tarifa:
        raise ParametrizacionTarifaIvaNoEncontradaError()
    return tarifa


def _upsert_config_bool(db_alias: str, clave: str, valor: bool) -> None:
    ConfiguracionGeneral.objects.using(db_alias).update_or_create(
        configuracion=clave,
        defaults={
            "valor_booleano": valor,
            "valor_numero": None,
            "valor_texto": None,
        },
    )


def _upsert_config_text(db_alias: str, clave: str, valor: str) -> None:
    ConfiguracionGeneral.objects.using(db_alias).update_or_create(
        configuracion=clave,
        defaults={
            "valor_texto": (valor or "").strip() or None,
            "valor_numero": None,
            "valor_booleano": None,
        },
    )


def _upsert_config_int(db_alias: str, clave: str, valor: int) -> None:
    ConfiguracionGeneral.objects.using(db_alias).update_or_create(
        configuracion=clave,
        defaults={
            "valor_numero": int(valor),
            "valor_booleano": None,
            "valor_texto": None,
        },
    )


def sincronizar_producto_default_tarifa_iva_por_regimen(
    db_alias: str,
    *,
    responsable_iva: bool,
) -> int:
    """
    Default productos: IVA 19 % si responsable; IVA 0 % si no responsable.
    """
    tarifa = resolver_tarifa_iva_por_defecto(responsable_iva)
    _upsert_config_int(db_alias, CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA, tarifa.id)
    return tarifa.id


def _delete_config(db_alias: str, clave: str) -> None:
    ConfiguracionGeneral.objects.using(db_alias).filter(configuracion=clave).delete()


def _serializar_tipo_inventario_default(
    tipo_id: Optional[int],
    *,
    using_db: Optional[str] = None,
) -> dict[str, Any]:
    if not tipo_id:
        return {
            "tipo_inventario_default_id": None,
            "tipo_inventario_default_descripcion": None,
            "clasificacion_tipo_inventario_default": None,
        }
    qs = TipoDeInventario.objects
    if using_db:
        qs = qs.using(using_db)
    tipo = qs.filter(pk=tipo_id).first()
    if not tipo:
        return {
            "tipo_inventario_default_id": tipo_id,
            "tipo_inventario_default_descripcion": None,
            "clasificacion_tipo_inventario_default": None,
        }
    clasif = int(tipo.tipo_inventario)
    permitidas = (
        int(TipoInventarioClasificacionChoices.MERCANCIA),
        int(TipoInventarioClasificacionChoices.SERVICIO),
    )
    clasif_out = clasif if clasif in permitidas else None
    return {
        "tipo_inventario_default_id": tipo_id,
        "tipo_inventario_default_descripcion": tipo.descripcion,
        "clasificacion_tipo_inventario_default": clasif_out,
    }


def _serializar_tarifa_inc(tarifa_id: Optional[int]) -> dict[str, Any]:
    if not tarifa_id:
        return {
            "tarifa_inc_default_id": None,
            "tarifa_inc_default_descripcion": None,
            "tarifa_inc_default_porcentaje": None,
        }
    tarifa = DianTarifaInc.objects.filter(pk=tarifa_id).first()
    if not tarifa:
        return {
            "tarifa_inc_default_id": tarifa_id,
            "tarifa_inc_default_descripcion": None,
            "tarifa_inc_default_porcentaje": None,
        }
    return {
        "tarifa_inc_default_id": tarifa.id,
        "tarifa_inc_default_descripcion": tarifa.descripcion,
        "tarifa_inc_default_porcentaje": str(tarifa.porcentaje),
    }


class ParametrizacionInicialService:
    @staticmethod
    def obtener_datos_generales(user) -> dict[str, Any]:
        empresa_id = _empresa_id_usuario(user)
        try:
            data = get_empresa_comercial(empresa_id)
        except ValueError as exc:
            logger.warning("Admin API datos generales: %s", exc)
            raise ParametrizacionAdminNoDisponibleError() from exc

        empresa = data.get("empresa") or {}
        return {
            "razon_social": empresa.get("razon_social") or "",
            "nit": empresa.get("nit") or "",
            "email": empresa.get("email") or "",
        }

    @staticmethod
    def actualizar_datos_generales(user, data: dict[str, Any]) -> dict[str, Any]:
        empresa_id = _empresa_id_usuario(user)
        payload: dict[str, Any] = {}
        if "razon_social" in data and data["razon_social"] is not None:
            payload["razon_social"] = str(data["razon_social"]).strip()
        if "nit" in data and data["nit"] is not None:
            payload["nit"] = str(data["nit"]).strip()
        if "email" in data and data["email"] is not None:
            payload["email"] = str(data["email"]).strip()

        if not payload:
            return ParametrizacionInicialService.obtener_datos_generales(user)

        try:
            patch_empresa_comercial(empresa_id, payload)
        except EmpresaComercialValidationError as exc:
            raise ParametrizacionDatosGeneralesInvalidosError(
                exc.field_errors, exc.message
            ) from exc
        except ValueError as exc:
            logger.warning("Admin API patch datos generales: %s", exc)
            raise ParametrizacionAdminNoDisponibleError() from exc

        return ParametrizacionInicialService.obtener_datos_generales(user)

    @staticmethod
    def obtener_responsable_iva(  # pylint: disable=too-many-locals
        user, request
    ) -> dict[str, Any]:
        empresa_id = _empresa_id_usuario(user)
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        try:
            admin_data = get_empresa_comercial(empresa_id)
        except ValueError as exc:
            logger.warning("Admin API responsable IVA GET: %s", exc)
            raise ParametrizacionAdminNoDisponibleError() from exc

        empresa = admin_data.get("empresa") or {}
        regimenes = admin_data.get("regimenes") or []
        regimen_id = empresa.get("regimen")
        responsable_iva = inferir_responsable_iva_desde_regimen(regimen_id, regimenes)

        impuesto_incluido = ConfiguracionGeneral.get_bool(
            CONFIG_EMPRESA_IMPUESTO_INCLUIDO, default=True, using_db=db_alias
        )
        tercero_default = ConfiguracionGeneral.get_bool(
            CONFIG_TERCERO_DEFAULT_RESPONSABLE_IVA,
            default=False,
            using_db=db_alias,
        )
        tarifa_id = ConfiguracionGeneral.get_int(
            CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA,
            default=None,
            using_db=db_alias,
        )

        tarifa_descripcion = None
        tarifa_porcentaje = None
        if tarifa_id:
            tarifa = DianTarifaIva.objects.filter(pk=tarifa_id).first()
            if tarifa:
                tarifa_descripcion = tarifa.descripcion
                tarifa_porcentaje = str(tarifa.porcentaje)

        regimen_descripcion = None
        if regimen_id is not None:
            for r in regimenes:
                if int(r.get("id")) == int(regimen_id):
                    regimen_descripcion = r.get("descripcion")
                    break

        return {
            "responsable_iva": responsable_iva,
            "regimen_id": regimen_id,
            "regimen_descripcion": regimen_descripcion,
            "impuesto_incluido_en_precio": impuesto_incluido,
            "tercero_default_responsable_iva": tercero_default,
            "tarifa_iva_default_id": tarifa_id,
            "tarifa_iva_default_descripcion": tarifa_descripcion,
            "tarifa_iva_default_porcentaje": tarifa_porcentaje,
        }

    @staticmethod
    def actualizar_responsable_iva(
        user,
        request,
        *,
        responsable_iva: bool,
        tarifa_iva_id: Optional[int] = None,
    ) -> dict[str, Any]:
        empresa_id = _empresa_id_usuario(user)
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        try:
            admin_data = get_empresa_comercial(empresa_id)
        except ValueError as exc:
            logger.warning("Admin API responsable IVA pre-patch: %s", exc)
            raise ParametrizacionAdminNoDisponibleError() from exc

        regimenes = admin_data.get("regimenes") or []
        regimen_id = resolver_regimen_id(regimenes, responsable_iva)

        if tarifa_iva_id is not None:
            if not DianTarifaIva.objects.filter(pk=tarifa_iva_id, activo=True).exists():
                raise ParametrizacionTarifaIvaNoEncontradaError()
            tarifa = DianTarifaIva.objects.get(pk=tarifa_iva_id)
        else:
            tarifa = resolver_tarifa_iva_por_defecto(responsable_iva)

        from ewoa.inventory.services.tarifa_iva_regimen import (
            validar_tarifa_iva_para_regimen,
        )

        validar_tarifa_iva_para_regimen(tarifa, responsable_iva=responsable_iva)

        impuesto_incluido = bool(responsable_iva)

        with transaction.atomic(using=db_alias):
            _upsert_config_bool(
                db_alias, CONFIG_EMPRESA_IMPUESTO_INCLUIDO, impuesto_incluido
            )
            _upsert_config_bool(
                db_alias, CONFIG_TERCERO_DEFAULT_RESPONSABLE_IVA, bool(responsable_iva)
            )
            _upsert_config_int(db_alias, CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA, tarifa.id)

        try:
            patch_empresa_comercial(empresa_id, {"regimen": regimen_id})
        except ValueError as exc:
            logger.warning("Admin API patch régimen: %s", exc)
            raise ParametrizacionAdminNoDisponibleError() from exc

        return ParametrizacionInicialService.obtener_responsable_iva(user, request)

    @staticmethod
    def obtener_responsable_inc(user, request) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        responsable_inc = ConfiguracionGeneral.get_bool_or_none(
            CONFIG_EMPRESA_RESPONSABLE_INC,
            using_db=db_alias,
        )
        tarifa_id = ConfiguracionGeneral.get_int(
            CONFIG_PRODUCTO_DEFAULT_TARIFA_INC,
            default=None,
            using_db=db_alias,
        )

        return {
            "responsable_inc": responsable_inc,
            **_serializar_tarifa_inc(tarifa_id),
        }

    @staticmethod
    def actualizar_responsable_inc(
        user,
        request,
        *,
        responsable_inc: bool,
        tarifa_inc_id: Optional[int] = None,
    ) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        if responsable_inc:
            if tarifa_inc_id is None:
                raise ParametrizacionTarifaIncRequeridaError()
            if not DianTarifaInc.objects.filter(pk=tarifa_inc_id).exists():
                raise ParametrizacionTarifaIncNoEncontradaError()
        elif tarifa_inc_id is not None:
            if not DianTarifaInc.objects.filter(pk=tarifa_inc_id).exists():
                raise ParametrizacionTarifaIncNoEncontradaError()

        with transaction.atomic(using=db_alias):
            _upsert_config_bool(
                db_alias, CONFIG_EMPRESA_RESPONSABLE_INC, responsable_inc
            )
            if responsable_inc and tarifa_inc_id is not None:
                _upsert_config_int(
                    db_alias, CONFIG_PRODUCTO_DEFAULT_TARIFA_INC, tarifa_inc_id
                )
            else:
                _delete_config(db_alias, CONFIG_PRODUCTO_DEFAULT_TARIFA_INC)

        return ParametrizacionInicialService.obtener_responsable_inc(user, request)

    @staticmethod
    def obtener_tarifas_producto_por_defecto(user, request) -> dict[str, Any]:
        """
        Valores preseteados para formulario Adicionar Producto (impuestos + inventario).
        """
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        tarifa_iva_id = ConfiguracionGeneral.get_int(
            CONFIG_PRODUCTO_DEFAULT_TARIFA_IVA,
            default=None,
            using_db=db_alias,
        )
        if not tarifa_iva_id:
            responsable = ConfiguracionGeneral.get_bool(
                CONFIG_EMPRESA_IMPUESTO_INCLUIDO,
                default=True,
                using_db=db_alias,
            )
            try:
                tarifa_iva_id = resolver_tarifa_iva_por_defecto(responsable).id
            except ParametrizacionTarifaIvaNoEncontradaError:
                tarifa_iva_id = None
        tarifa_inc_id = ConfiguracionGeneral.get_int(
            CONFIG_PRODUCTO_DEFAULT_TARIFA_INC,
            default=None,
            using_db=db_alias,
        )
        maneja_existencias = ConfiguracionGeneral.producto_default_maneja_existencias(
            using_db=db_alias,
            default=False,
        )

        tarifa_iva_descripcion = None
        tarifa_iva_porcentaje = None
        if tarifa_iva_id:
            tarifa_iva = DianTarifaIva.objects.filter(pk=tarifa_iva_id).first()
            if tarifa_iva:
                tarifa_iva_descripcion = tarifa_iva.descripcion
                tarifa_iva_porcentaje = str(tarifa_iva.porcentaje)

        tipo_inv_id = ConfiguracionGeneral.producto_default_tipo_inventario_id(
            using_db=db_alias,
        )

        return {
            "maneja_existencias_default": maneja_existencias,
            "tarifa_iva_default_id": tarifa_iva_id,
            "tarifa_iva_default_descripcion": tarifa_iva_descripcion,
            "tarifa_iva_default_porcentaje": tarifa_iva_porcentaje,
            **_serializar_tarifa_inc(tarifa_inc_id),
            **_serializar_tipo_inventario_default(
                tipo_inv_id,
                using_db=db_alias,
            ),
        }

    @staticmethod
    def obtener_manejo_inventario(user, request) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        maneja_existencias = ConfiguracionGeneral.get_bool_or_none(
            CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS,
            using_db=db_alias,
        )
        tipo_inv_id = ConfiguracionGeneral.producto_default_tipo_inventario_id(
            using_db=db_alias,
        )
        return {
            "maneja_existencias": maneja_existencias,
            **_serializar_tipo_inventario_default(
                tipo_inv_id,
                using_db=db_alias,
            ),
        }

    @staticmethod
    def actualizar_manejo_inventario(
        user,
        request,
        *,
        maneja_existencias: bool | None = None,
        clasificacion_tipo_inventario: int | None = None,
        tipo_inventario_default_id: Any = _CONFIG_UNSET,
    ) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        with transaction.atomic(using=db_alias):
            if maneja_existencias is not None:
                _upsert_config_bool(
                    db_alias,
                    CONFIG_PRODUCTO_DEFAULT_MANEJA_EXISTENCIAS,
                    maneja_existencias,
                )

            if clasificacion_tipo_inventario is not None:
                try:
                    tipo_id = resolver_tipo_inventario_id_por_clasificacion(
                        int(clasificacion_tipo_inventario),
                        using_db=db_alias,
                    )
                except (ValueError, LookupError) as exc:
                    raise ParametrizacionDatosGeneralesInvalidosError(
                        message=str(exc)
                    ) from exc
                _upsert_config_int(
                    db_alias,
                    CONFIG_PRODUCTO_DEFAULT_TIPO_INVENTARIO,
                    tipo_id,
                )
            elif tipo_inventario_default_id is not _CONFIG_UNSET:
                if tipo_inventario_default_id in (None, ""):
                    _delete_config(db_alias, CONFIG_PRODUCTO_DEFAULT_TIPO_INVENTARIO)
                else:
                    tipo_id = int(tipo_inventario_default_id)
                    activo = (
                        TipoDeInventario.objects.using(db_alias)
                        .filter(pk=tipo_id, activo=True)
                        .exists()
                    )
                    if not activo:
                        raise ParametrizacionDatosGeneralesInvalidosError(
                            message=_(
                                "El tipo de contabilización no existe o está inactivo."
                            )
                        )
                    _upsert_config_int(
                        db_alias,
                        CONFIG_PRODUCTO_DEFAULT_TIPO_INVENTARIO,
                        tipo_id,
                    )

        return ParametrizacionInicialService.obtener_manejo_inventario(user, request)

    @staticmethod
    def obtener_manejo_propina(user, request) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        return {
            "maneja_propina": obtener_estado_maneja_propina(db_alias),
            "tipos_documento": listar_tipos_documento_propina(db_alias),
        }

    @staticmethod
    def actualizar_manejo_propina(
        user,
        request,
        *,
        maneja_propina: bool,
    ) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        with transaction.atomic(using=db_alias):
            _upsert_config_bool(
                db_alias,
                CONFIG_EMPRESA_MANEJA_PROPINA,
                maneja_propina,
            )
            tipos_actualizados = aplicar_cab_req_propina_tipos(
                db_alias, maneja_propina=maneja_propina
            )

        data = ParametrizacionInicialService.obtener_manejo_propina(user, request)
        data["tipos_documento_actualizados"] = tipos_actualizados
        return data

    @staticmethod
    def obtener_manejo_bolsa(user, request) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        return {
            "maneja_bolsa": obtener_estado_maneja_bolsa(db_alias),
            "tipos_documento": listar_tipos_documento_bolsa(db_alias),
        }

    @staticmethod
    def actualizar_manejo_bolsa(
        user,
        request,
        *,
        maneja_bolsa: bool,
    ) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        with transaction.atomic(using=db_alias):
            _upsert_config_bool(
                db_alias,
                CONFIG_EMPRESA_MANEJA_BOLSA,
                maneja_bolsa,
            )
            tipos_actualizados = aplicar_cab_req_bolsa_tipos(
                db_alias, maneja_bolsa=maneja_bolsa
            )

        data = ParametrizacionInicialService.obtener_manejo_bolsa(user, request)
        data["tipos_documento_actualizados"] = tipos_actualizados
        return data

    @staticmethod
    def obtener_manejo_domicilio(user, request) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        return {
            "maneja_domicilio": obtener_estado_maneja_domicilio(db_alias),
            "tipos_documento": listar_tipos_documento_domicilio(db_alias),
        }

    @staticmethod
    def actualizar_manejo_domicilio(
        user,
        request,
        *,
        maneja_domicilio: bool,
    ) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        with transaction.atomic(using=db_alias):
            _upsert_config_bool(
                db_alias,
                CONFIG_EMPRESA_MANEJA_DOMICILIO,
                maneja_domicilio,
            )
            tipos_actualizados = aplicar_cab_req_domicilio_tipos(
                db_alias, maneja_domicilio=maneja_domicilio
            )

        data = ParametrizacionInicialService.obtener_manejo_domicilio(user, request)
        data["tipos_documento_actualizados"] = tipos_actualizados
        return data

    @staticmethod
    def obtener_facturacion_electronica(user, request) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        maneja_fe = ConfiguracionGeneral.get_bool_or_none(
            CONFIG_EMPRESA_MANEJA_FACTURACION_ELECTRONICA,
            using_db=db_alias,
        )
        return {
            "maneja_facturacion_electronica": maneja_fe,
            "tipos_documento": listar_tipos_documento_facturacion_electronica(db_alias),
        }

    @staticmethod
    def actualizar_facturacion_electronica(
        user,
        request,
        *,
        maneja_facturacion_electronica: bool,
    ) -> dict[str, Any]:
        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        previo = ConfiguracionGeneral.get_bool_or_none(
            CONFIG_EMPRESA_MANEJA_FACTURACION_ELECTRONICA,
            using_db=db_alias,
        )
        tipos_actualizados: list[dict[str, Any]] = []

        with transaction.atomic(using=db_alias):
            _upsert_config_bool(
                db_alias,
                CONFIG_EMPRESA_MANEJA_FACTURACION_ELECTRONICA,
                maneja_facturacion_electronica,
            )
            if not maneja_facturacion_electronica:
                tipos_actualizados = deshabilitar_tipos_documento_electronico(db_alias)
            elif previo is False:
                tipos_actualizados = restaurar_tipos_documento_electronico(db_alias)

        data = ParametrizacionInicialService.obtener_facturacion_electronica(
            user, request
        )
        data["tipos_documento_actualizados"] = tipos_actualizados
        return data

    @staticmethod
    def obtener_proceso_diario(user, request) -> dict[str, Any]:
        from ewoa.pos.constants import (
            CONFIG_USA_PROCESO_DIARIO,
            TIPO_OPERACION_RESTAURANTE,
        )
        from ewoa.pos.services.proceso_diario_operacion_service import (
            ProcesoDiarioOperacionService,
        )

        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()
        payload = ProcesoDiarioOperacionService.payload_para_front(using_db=db_alias)
        configurado = ConfiguracionGeneral.get_bool_or_none(
            CONFIG_USA_PROCESO_DIARIO,
            using_db=db_alias,
        )
        negocio = None
        if configurado is True:
            negocio = payload.get("tipo_operacion") == TIPO_OPERACION_RESTAURANTE
        payload["maneja_caja_diaria"] = configurado
        payload["negocio_restaurante"] = negocio
        return payload

    @staticmethod
    def actualizar_proceso_diario(
        user,
        request,
        *,
        maneja_caja_diaria: bool,
        negocio_restaurante: bool | None = None,
    ) -> dict[str, Any]:
        from ewoa.pos.constants import (
            CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
            CONFIG_USA_PROCESO_DIARIO,
            TIPO_OPERACION_RESTAURANTE,
            TIPO_OPERACION_RETAIL,
        )
        from ewoa.pos.services.proceso_diario_config_service import (
            ProcesoDiarioConfigService,
            leer_tipo_operacion_config,
        )

        db_alias = _company_db_alias_for_request(request)
        if not db_alias:
            raise ParametrizacionSinEmpresaError()

        lote: list[dict[str, Any]] = [
            {
                "configuracion": CONFIG_USA_PROCESO_DIARIO,
                "tipo": 2,
                "valor_booleano": maneja_caja_diaria,
            },
        ]
        tipo_txt: str | None = None
        if maneja_caja_diaria:
            if negocio_restaurante is None:
                tipo_txt = leer_tipo_operacion_config(db_alias)
            elif negocio_restaurante:
                tipo_txt = TIPO_OPERACION_RESTAURANTE
            else:
                tipo_txt = TIPO_OPERACION_RETAIL
            if negocio_restaurante is not None:
                lote.append(
                    {
                        "configuracion": CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                        "tipo": 1,
                        "valor_texto": tipo_txt,
                    }
                )

        ProcesoDiarioConfigService.validar_actualizacion_lote(
            lote,
            db_alias=db_alias,
            user=user,
        )

        with transaction.atomic(using=db_alias):
            _upsert_config_bool(db_alias, CONFIG_USA_PROCESO_DIARIO, maneja_caja_diaria)
            if maneja_caja_diaria and tipo_txt is not None:
                _upsert_config_text(
                    db_alias,
                    CONFIG_PROCESO_DIARIO_TIPO_OPERACION,
                    tipo_txt,
                )

        from ewoa.inventory.services.tipo_documento_restaurante_flags_service import (
            aplicar_fep_accesos_rapidos_segun_modo_operacion,
        )
        from ewoa.pos.services.proceso_diario_operacion_service import (
            ProcesoDiarioOperacionService,
        )

        aplicar_fep_accesos_rapidos_segun_modo_operacion(
            db_alias,
            tipo_operacion=ProcesoDiarioOperacionService.tipo_operacion(
                using_db=db_alias,
            ),
        )

        return ParametrizacionInicialService.obtener_proceso_diario(user, request)
