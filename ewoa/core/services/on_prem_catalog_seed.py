"""Catálogos maestros on-prem (misma lista que testing-ci-bootstrap / compose start)."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from django.core.management import call_command

# Orden importa cuando hay FK entre catálogos (medios de pago → formas, geo, etc.).
ON_PREM_TRIGGER_COMMANDS: tuple[str, ...] = (
    "instalar_trigger_saldos",
    "instalar_trigger_verificacion_saldos",
    "instalar_trigger_verificar_totales",
    "instalar_trigger_saldos_contables",
)

ON_PREM_CATALOG_COMMANDS: tuple[str, ...] = (
    "poblar_unidades_dian",
    "poblar_unidades_medida",
    "poblar_medios_pago_dian",
    "poblar_formas_pago",
    "poblar_tipos_identificacion",
    "poblar_tercero_consumidor_final",
    "poblar_paises",
    "poblar_regiones",
    "poblar_ciudades",
    "poblar_responsabilidades_dian",
    "poblar_tipos_impuesto_dian",
    "poblar_motivos_notas_dc",
    "poblar_tipos_operacion_dian",
    "poblar_motivos_ajuste_ds",
    "poblar_tipos_documento",
    "poblar_plan_de_cuentas",
    "poblar_tipos_comprobante_contabilidad",
    "poblar_tipos_comprobante_cxc_cxp",
    "poblar_nomenclatura_direcciones_dian",
    "poblar_icui_tarifa",
    "poblar_ibua_impuesto",
    "poblar_ibua_tarifa",
)

# Comandos que aceptan empresa_id opcional (SuscriptorEmpresa); en single-tenant es la misma BD.
CATALOG_COMMANDS_WITH_EMPRESA_ID: frozenset[str] = frozenset(
    {
        "poblar_formas_pago",
    }
)


def _run_steps(
    label: str,
    command_names: Sequence[str],
    *,
    empresa_id: int | None,
    continue_on_error: bool,
    writer: Callable[[str], None],
    warn_writer: Callable[[str], None],
) -> None:
    writer(f"==> {label}")
    for name in command_names:
        try:
            if empresa_id is not None and name in CATALOG_COMMANDS_WITH_EMPRESA_ID:
                call_command(name, empresa_id)
            else:
                call_command(name)
        except Exception as exc:  # noqa: BLE001 — management commands diversos
            msg = f"⚠️ {name}: {exc}"
            if continue_on_error:
                warn_writer(msg)
            else:
                raise


def run_on_prem_migrate_and_catalogs(
    *,
    run_migrate: bool = True,
    run_triggers: bool = True,
    run_catalogs: bool = True,
    empresa_id: int | None = None,
    continue_on_error: bool = True,
    writer: Callable[[str], None] | None = None,
    warn_writer: Callable[[str], None] | None = None,
) -> None:
    """Aplica migrate pendiente y llena catálogos en DATABASE default."""
    out = writer or (lambda text: None)
    warn = warn_writer or out

    if run_migrate:
        out("==> migrate (default)")
        call_command("migrate", noinput=True)

    if run_triggers:
        _run_steps(
            "triggers inventario/contabilidad",
            ON_PREM_TRIGGER_COMMANDS,
            empresa_id=empresa_id,
            continue_on_error=continue_on_error,
            writer=out,
            warn_writer=warn,
        )

    if run_catalogs:
        _run_steps(
            "catálogos maestros (poblar_*)",
            ON_PREM_CATALOG_COMMANDS,
            empresa_id=empresa_id,
            continue_on_error=continue_on_error,
            writer=out,
            warn_writer=warn,
        )