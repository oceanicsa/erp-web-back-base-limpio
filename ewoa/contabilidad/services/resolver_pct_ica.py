"""
Resolución del % ICA / valor por mil para el motor de retenciones.

Tres helpers públicos (misma cascada override → empresa → default)::

    resolver_pct_ica              → fracción (0.01 = 1%)
    resolver_pct_ica_porcentaje   → porcentaje (1.000000)
    resolver_valor_por_1000_ica   → tarifa municipal (base × por_mil / 1000)

El cálculo de ReteICA (inventory) usa ``resolver_valor_por_1000_ica``.
El asiento (terceros) solo lee montos ya en cabecera.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from ewoa.contabilidad.models.config_rete_ica import (
    PCT_ICA_FRACCION_DEFAULT,
    PCT_ICA_PORCENTAJE_DEFAULT,
    ConfigReteIca,
    ConfigReteIcaEmpresa,
    TipoConfigReteIca,
)

# 1% → 10 por mil (fallback de sistema si no hay config empresa).
VALOR_POR_1000_DEFAULT = Decimal("10")


# Cuenta PUC por defecto para ReteICA global (compras FC/DS y ventas FV).
CUENTA_RETEICA_EMPRESA_DEFAULT = "236801"


def _cuenta_reteica_puc_default(*, using: str | None = None):
    from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
    from ewoa.core.middleware import get_current_db_name

    alias = using or get_current_db_name()
    qs = PlanDeCuentas.objects
    if alias:
        qs = qs.using(alias)
    return qs.filter(cuenta_contable=CUENTA_RETEICA_EMPRESA_DEFAULT).first()


def asegurar_cuentas_reteica_empresa_default(
    registro: ConfigReteIcaEmpresa,
    *,
    using: str | None = None,
) -> ConfigReteIcaEmpresa:
    """Asigna 236801 a FC/FV si aún no hay cuenta (seed / poblar)."""
    from ewoa.core.middleware import get_current_db_name

    alias = using or get_current_db_name()
    cuenta = _cuenta_reteica_puc_default(using=alias)
    if cuenta is None:
        return registro
    updates: list[str] = []
    if registro.cuenta_reteica_fc_id is None:
        registro.cuenta_reteica_fc = cuenta
        updates.append("cuenta_reteica_fc")
    if registro.cuenta_reteica_fv_id is None:
        registro.cuenta_reteica_fv = cuenta
        updates.append("cuenta_reteica_fv")
    if updates:
        updates.append("updated_at")
        if alias:
            registro.save(update_fields=updates, using=alias)
        else:
            registro.save(update_fields=updates)
    return registro


def obtener_o_crear_config_empresa(
    *,
    pct_ica: Decimal = PCT_ICA_PORCENTAJE_DEFAULT,
    modificado_por_usuario: bool = False,
    using: str | None = None,
) -> ConfigReteIcaEmpresa:
    """Garantiza el singleton de default empresa (seed / poblar)."""
    from django.db import IntegrityError

    from ewoa.core.middleware import get_current_db_name

    alias = using or get_current_db_name()
    cuenta_default = _cuenta_reteica_puc_default(using=alias)
    defaults = {
        "pct_ica": pct_ica,
        "modificado_por_usuario": modificado_por_usuario,
    }
    if cuenta_default is not None:
        defaults["cuenta_reteica_fc"] = cuenta_default
        defaults["cuenta_reteica_fv"] = cuenta_default

    mgr = ConfigReteIcaEmpresa.objects
    if alias:
        mgr = mgr.using(alias)

    try:
        registro, created = mgr.get_or_create(
            registro_unico=True,
            defaults=defaults,
        )
        if not created:
            asegurar_cuentas_reteica_empresa_default(registro, using=alias)
        return registro
    except IntegrityError:
        registro = mgr.get(registro_unico=True)
        return asegurar_cuentas_reteica_empresa_default(registro, using=alias)


def resolver_pct_ica(
    tipo: Optional[str] = None,
    referencia_id: Optional[int] = None,
) -> Decimal:
    """
    ResolverPctICA(referencia): override → default empresa → 0.01.

    Args:
        tipo: ``gasto`` | ``tipo_inventario``. Si falta, solo aplica default empresa.
        referencia_id: id del gasto o tipo de inventario.

    Returns:
        Fracción decimal (0.01 = 1%) para multiplicar por la base.
    """
    if tipo in TipoConfigReteIca.values and referencia_id not in (None, ""):
        try:
            ref = int(referencia_id)
        except (TypeError, ValueError):
            ref = None
        if ref is not None:
            override = ConfigReteIca.objects.filter(
                tipo=tipo, referencia_id=ref
            ).first()
            if override is not None:
                return override.pct_ica_fraccion

    empresa = ConfigReteIcaEmpresa.objects.first()
    if empresa is not None:
        return empresa.pct_ica_fraccion

    return PCT_ICA_FRACCION_DEFAULT


def resolver_pct_ica_porcentaje(
    tipo: Optional[str] = None,
    referencia_id: Optional[int] = None,
) -> Decimal:
    """Misma resolución pero en escala porcentaje (1.0 = 1%)."""
    return (resolver_pct_ica(tipo, referencia_id) * Decimal("100")).quantize(
        Decimal("0.000001")
    )


def resolver_valor_por_1000_ica(
    tipo: Optional[str] = None,
    referencia_id: Optional[int] = None,
) -> Decimal:
    """
    Tarifa municipal por mil (spec §4): ``base × valor_por_1000 / 1000``.

    - Override gasto/tipo_inventario: deriva de ``pct_ica_fraccion * 1000``.
    - Default empresa: campo ``valor_por_1000`` (o ``pct_ica * 10``).
    - Fallback: 10 (1%).
    """
    if tipo in TipoConfigReteIca.values and referencia_id not in (None, ""):
        try:
            ref = int(referencia_id)
        except (TypeError, ValueError):
            ref = None
        if ref is not None:
            override = ConfigReteIca.objects.filter(
                tipo=tipo, referencia_id=ref
            ).first()
            if override is not None:
                return (override.pct_ica_fraccion * Decimal("1000")).quantize(
                    Decimal("0.000001")
                )

    empresa = ConfigReteIcaEmpresa.objects.first()
    if empresa is not None:
        v = getattr(empresa, "valor_por_1000", None)
        if v is not None:
            return Decimal(str(v))
        return (empresa.pct_ica * Decimal("10")).quantize(Decimal("0.000001"))

    return VALOR_POR_1000_DEFAULT
