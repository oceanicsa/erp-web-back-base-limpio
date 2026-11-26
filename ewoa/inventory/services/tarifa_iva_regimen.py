"""
Visibilidad y validación de tarifas IVA según régimen de la empresa.
"""

from decimal import Decimal
from typing import Optional

from django.db.models import QuerySet
from django.utils.translation import gettext as _

from ewoa.inventory.models.tasa_impuestos import DianTarifaIva

_REGIMEN_NO_RESPONSABLE_IVA = "no responsable de iva"


def _normalizar_descripcion_regimen(valor: str) -> str:
    return (valor or "").strip().casefold()


def es_regimen_no_responsable_iva(descripcion: str) -> bool:
    """Solo este régimen puede usar IVA 0 % plano."""
    norm = _normalizar_descripcion_regimen(descripcion)
    if norm == _REGIMEN_NO_RESPONSABLE_IVA:
        return True
    return "no responsable" in norm and "iva" in norm


def responsable_iva_desde_descripcion_regimen(descripcion: str) -> bool:
    """Responsable/RST → True; solo «no responsable de IVA» → False."""
    return not es_regimen_no_responsable_iva(descripcion)


def _resolver_empresa_para_regimen(
    *,
    empresa_id: Optional[int] = None,
):
    from ewoa.core.middleware import get_current_empresa, get_current_user
    from ewoa.core.models.suscriptor import SuscriptorEmpresa

    if empresa_id is not None:
        return SuscriptorEmpresa.objects.using("default").filter(pk=empresa_id).first()
    empresa = get_current_empresa()
    if empresa:
        return empresa
    user = get_current_user()
    eid = getattr(user, "empresa_id", None) if user else None
    if eid:
        return SuscriptorEmpresa.objects.using("default").filter(pk=eid).first()
    return SuscriptorEmpresa.objects.using("default").order_by("pk").first()


def empresa_es_responsable_de_iva(
    *,
    using: Optional[str] = None,
    empresa_id: Optional[int] = None,
) -> bool:
    """
    Misma fuente que configuración empresa (catálogo admin / core_regimen).

    No usa FK regimen del tenant: el id en default no coincide con ttp_regimen_fiscal
    y select_related devolvía NULL, marcando siempre responsable.
    """
    del using  # régimen comercial vive en default/admin, no en BD tenant
    from ewoa.core.services.empresa_comercial_service import get_empresa_comercial
    from ewoa.core.services.parametrizacion_inicial_service import (
        inferir_responsable_iva_desde_regimen,
    )

    empresa = _resolver_empresa_para_regimen(empresa_id=empresa_id)
    if not empresa:
        return True
    eid = empresa_id if empresa_id is not None else empresa.pk
    try:
        admin_data = get_empresa_comercial(eid)
    except Exception:  # noqa: BLE001
        return True
    datos = admin_data.get("empresa") or {}
    regimen_id = datos.get("regimen")
    regimenes = admin_data.get("regimenes") or []
    inferido = inferir_responsable_iva_desde_regimen(regimen_id, regimenes)
    if inferido is None:
        return True
    return bool(inferido)


def resolver_tarifa_iva_default_id_para_productos(
    *, using: Optional[str] = None
) -> Optional[int]:
    """
    Default en formulario producto: config si es válida para el régimen;
    si no, 19 % (responsable) o IVA 0 % plano (no responsable).
    """
    from ewoa.core.models.configuracion_general import ConfiguracionGeneral
    from ewoa.core.services.parametrizacion_inicial_service import (
        resolver_tarifa_iva_por_defecto,
    )

    responsable = empresa_es_responsable_de_iva(using=using)
    config_id = ConfiguracionGeneral.producto_default_tarifa_iva_id(using_db=using)
    if config_id:
        tarifa = DianTarifaIva.objects.filter(pk=config_id, activo=True)
        if using:
            tarifa = tarifa.using(using)
        tarifa_obj = tarifa.first()
        if tarifa_obj and tarifa_iva_permitida_para_responsable(
            tarifa_obj, responsable_iva=responsable
        ):
            return int(config_id)
    try:
        return int(resolver_tarifa_iva_por_defecto(responsable).id)
    except Exception:  # noqa: BLE001
        return config_id


def sincronizar_producto_default_tarifa_segun_regimen_empresa(
    *, using: str = "default", empresa_id: Optional[int] = None
) -> Optional[int]:
    """Actualiza solo producto_default_tarifa_iva según régimen (no toca productos)."""
    from ewoa.core.services.parametrizacion_inicial_service import (
        sincronizar_producto_default_tarifa_iva_por_regimen,
    )

    responsable = empresa_es_responsable_de_iva(using=using, empresa_id=empresa_id)
    return sincronizar_producto_default_tarifa_iva_por_regimen(
        using, responsable_iva=responsable
    )


def es_tarifa_iva_cero_sin_clasificacion(tarifa: DianTarifaIva) -> bool:
    """
    IVA 0 % sin flags exento ni excluido (tarifa creada manual en admin).
    """
    pct = tarifa.porcentaje if tarifa.porcentaje is not None else Decimal("0")
    return pct == Decimal("0") and not bool(tarifa.exento) and not bool(tarifa.excluido)


def filtrar_tarifas_iva_queryset_por_regimen(
    queryset: QuerySet[DianTarifaIva],
    *,
    responsable_iva: bool,
) -> QuerySet[DianTarifaIva]:
    """
    Oculta IVA 0 % sin exento/excluido si la empresa es responsable de IVA.
    """
    if not responsable_iva:
        return queryset
    return queryset.exclude(
        porcentaje=Decimal("0"),
        exento=False,
        excluido=False,
    )


def filtrar_filas_impuestos_tabla_por_regimen(
    filas: list[dict],
) -> list[dict]:
    """Filas visibles en «Impuestos: total por tarifa».

    Mantiene exento/excluido; omite IVA 0 % sin clasificación (total y % en 0).
    """
    visibles: list[dict] = []
    for fila in filas:
        nombre = str(fila.get("nombre") or "").strip().lower()
        if "exento" in nombre or "excluido" in nombre:
            if float(fila.get("base") or 0) > 0:
                visibles.append(fila)
            continue
        if float(fila.get("total") or 0) > 0:
            visibles.append(fila)
            continue
        if float(fila.get("porcentaje") or 0) > 0:
            visibles.append(fila)
    return visibles


def tarifa_iva_permitida_para_responsable(
    tarifa: DianTarifaIva,
    *,
    responsable_iva: bool,
) -> bool:
    if es_tarifa_iva_cero_sin_clasificacion(tarifa):
        return not responsable_iva
    return True


def validar_tarifa_iva_para_regimen(
    tarifa: DianTarifaIva,
    *,
    responsable_iva: bool,
) -> None:
    from ewoa.core.errors.errores_parametrizacion_inicial import (
        ParametrizacionTarifaIvaRegimenError,
    )

    if tarifa_iva_permitida_para_responsable(tarifa, responsable_iva=responsable_iva):
        return
    if responsable_iva:
        raise ParametrizacionTarifaIvaRegimenError(
            code="PARAM_TARIFA_IVA_001",
            message=_(
                "La tarifa IVA 0 % solo aplica cuando la empresa "
                "no es responsable de IVA."
            ),
            solution=_(
                "Seleccione otra tarifa o indique que no es responsable de IVA."
            ),
        )
    raise ParametrizacionTarifaIvaRegimenError(
        code="PARAM_TARIFA_IVA_002",
        message=_("Tarifa no permitida para el régimen actual."),
        solution=_("Revise la tarifa de IVA seleccionada."),
    )
