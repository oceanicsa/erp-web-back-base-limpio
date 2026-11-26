"""Una sola cuenta con base por cuenta contable."""

from django.db import migrations, models

TABLA = "ctp_cuenta_base_retencion"
CONSTRAINT_VIEJO = "uq_ctp_cuenta_base_retencion_cuenta_tipo_fecha"
CONSTRAINT_NUEVO = "uq_ctp_cuenta_base_retencion_cuenta_contable"


def _tabla_existe(schema_editor) -> bool:
    return TABLA in schema_editor.connection.introspection.table_names()


def _constraints(schema_editor) -> dict:
    with schema_editor.connection.cursor() as cursor:
        return schema_editor.connection.introspection.get_constraints(
            cursor,
            TABLA,
        )


def _ensure_cuenta_base_table(apps, schema_editor) -> None:
    """Crea la tabla si 0007 quedó registrada sin ejecutar el CreateModel."""
    if _tabla_existe(schema_editor):
        return
    modelo = apps.get_model("contabilidad", "CuentaBaseRetencion")
    schema_editor.create_model(modelo)


def _deduplicar_por_cuenta_contable(apps, schema_editor) -> None:
    if not _tabla_existe(schema_editor):
        return

    db_alias = schema_editor.connection.alias
    modelo = apps.get_model("contabilidad", "CuentaBaseRetencion")
    vistos: set[int] = set()
    for registro in modelo.objects.using(db_alias).order_by(
        "cuenta_contable_id",
        "-fecha",
        "-id",
    ):
        cuenta_id = registro.cuenta_contable_id
        if cuenta_id in vistos:
            registro.delete(using=db_alias)
        else:
            vistos.add(cuenta_id)


def _cambiar_constraint_unico_cuenta(schema_editor) -> None:
    if not _tabla_existe(schema_editor):
        return

    quote = schema_editor.quote_name
    if CONSTRAINT_VIEJO in _constraints(schema_editor):
        schema_editor.execute(
            f"ALTER TABLE {quote(TABLA)} DROP CONSTRAINT {quote(CONSTRAINT_VIEJO)}"
        )
    if CONSTRAINT_NUEVO not in _constraints(schema_editor):
        schema_editor.execute(
            f"ALTER TABLE {quote(TABLA)} "
            f"ADD CONSTRAINT {quote(CONSTRAINT_NUEVO)} "
            f"UNIQUE ({quote('cuenta_contable_id')})"
        )


def _forwards(apps, schema_editor) -> None:
    _ensure_cuenta_base_table(apps, schema_editor)
    _deduplicar_por_cuenta_contable(apps, schema_editor)
    _cambiar_constraint_unico_cuenta(schema_editor)


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0016_merge_20260622_0907"),
    ]

    operations = [
        migrations.RunPython(_forwards, migrations.RunPython.noop),
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.RemoveConstraint(
                    model_name="cuentabaseretencion",
                    name=CONSTRAINT_VIEJO,
                ),
                migrations.AddConstraint(
                    model_name="cuentabaseretencion",
                    constraint=models.UniqueConstraint(
                        fields=["cuenta_contable"],
                        name=CONSTRAINT_NUEVO,
                    ),
                ),
            ],
        ),
    ]
