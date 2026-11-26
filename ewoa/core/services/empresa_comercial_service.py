"""
Datos comerciales de SuscriptorEmpresa para parametrización y config.

Prioridad: BD default del ERP (misma BD admin cuando ADMIN_DATABASE_URL está activo).
Fallback: admin-back vía HTTP si la lectura local no encuentra la empresa.
"""

from __future__ import annotations

import logging
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, connection, transaction

from ewoa.core.errors.errores_empresa_comercial import (
    EmpresaComercialValidationError,
    field_errors_desde_admin_api,
    field_errors_desde_validation_error,
)
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.admin_api_client import (
    get_empresa_comercial as get_empresa_comercial_admin_api,
)
from ewoa.core.services.admin_api_client import (
    patch_empresa_comercial as patch_empresa_comercial_admin_api,
)
from ewoa.core.utils.suscriptor_utils import (
    CAMPOS_CATALOGO_OTRA_BD,
    sincronizar_suscriptor_desde_empresa,
)

logger = logging.getLogger(__name__)


def _listar_regimenes_admin() -> list[dict[str, Any]]:
    """Catálogo de régimen en admin (tabla core_regimen)."""
    try:
        # Savepoint: si la tabla no existe, no abortar la transacción externa.
        with transaction.atomic(using="default"):
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, codigo, descripcion
                    FROM core_regimen
                    ORDER BY descripcion
                    """
                )
                return [
                    {"id": row[0], "codigo": row[1] or "", "descripcion": row[2] or ""}
                    for row in cursor.fetchall()
                ]
    except (
        Exception
    ) as exc:  # noqa: BLE001 — tabla puede no existir en algunos entornos
        logger.debug("No se pudo listar core_regimen: %s", exc)
        return []


def _get_empresa(empresa_id: int) -> SuscriptorEmpresa:
    empresa = (
        SuscriptorEmpresa.objects.using("default")
        .select_related("suscriptor")
        .filter(pk=empresa_id)
        .first()
    )
    if not empresa:
        raise ValueError(f"Empresa {empresa_id} no encontrada en BD default.")
    return empresa


def get_empresa_comercial_local(empresa_id: int) -> dict[str, Any]:
    empresa = _get_empresa(empresa_id)
    return {
        "empresa": {
            "id": empresa.id,
            "nit": empresa.nit,
            "razon_social": empresa.razon_social,
            "email": empresa.email,
            "regimen": empresa.regimen_id,
        },
        "regimenes": _listar_regimenes_admin(),
    }


def patch_empresa_comercial_local(
    empresa_id: int, payload: dict[str, Any]
) -> dict[str, Any]:
    if not payload:
        raise ValueError("payload vacío")

    empresa = _get_empresa(empresa_id)
    nit_anterior = empresa.nit

    if "razon_social" in payload and payload["razon_social"] is not None:
        empresa.razon_social = str(payload["razon_social"]).strip()
    if "nit" in payload and payload["nit"] is not None:
        empresa.nit = str(payload["nit"]).strip()
    if "email" in payload and payload["email"] is not None:
        empresa.email = str(payload["email"]).strip()
    if "regimen" in payload:
        empresa.regimen_id = payload["regimen"] or None

    regimen_cambio = "regimen" in payload
    try:
        empresa.full_clean(exclude=CAMPOS_CATALOGO_OTRA_BD)
        with transaction.atomic(using="default"):
            empresa.save(using="default")
            sincronizar_suscriptor_desde_empresa(empresa, nit_anterior=nit_anterior)
            if regimen_cambio:
                from ewoa.inventory.services.tarifa_iva_regimen import (
                    sincronizar_producto_default_tarifa_segun_regimen_empresa,
                )

                sincronizar_producto_default_tarifa_segun_regimen_empresa(
                    using="default",
                    empresa_id=empresa.id,
                )
    except DjangoValidationError as exc:
        raise EmpresaComercialValidationError(
            field_errors_desde_validation_error(exc)
        ) from exc
    except IntegrityError as exc:
        raise EmpresaComercialValidationError(
            {"__all__": ["Ya existe un registro con los mismos datos."]}
        ) from exc

    return get_empresa_comercial_local(empresa_id)


def get_empresa_comercial(empresa_id: int) -> dict[str, Any]:
    try:
        return get_empresa_comercial_local(empresa_id)
    except ValueError as local_exc:
        logger.info(
            "Lectura local empresa %s falló (%s); intentando admin API",
            empresa_id,
            local_exc,
        )
        return get_empresa_comercial_admin_api(empresa_id)


def patch_empresa_comercial(empresa_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return patch_empresa_comercial_local(empresa_id, payload)
    except EmpresaComercialValidationError:
        raise
    except ValueError as local_exc:
        msg = str(local_exc).lower()
        if "no encontrada" not in msg:
            raise
        logger.info(
            "Patch local empresa %s falló (%s); intentando admin API",
            empresa_id,
            local_exc,
        )
        try:
            return patch_empresa_comercial_admin_api(empresa_id, payload)
        except EmpresaComercialValidationError:
            raise
