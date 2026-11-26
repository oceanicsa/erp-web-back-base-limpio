# Generated manually — singleton INC gastos (UniqueConstraint).

from django.db import migrations, models


def deduplicar_impuesto_consumo(apps, schema_editor):
    """Deduplica filas en el alias de BD de la migración (multi-tenant)."""
    connection = schema_editor.connection
    table = "ttp_gasto_impuesto_consumo_cuenta_contable"
    if table not in connection.introspection.table_names():
        # 0037 faked o aún no materializada en este tenant.
        return

    Model = apps.get_model("contabilidad", "GastoImpuestoConsumoCuentaContable")
    db_alias = connection.alias
    ids = list(
        Model.objects.using(db_alias).order_by("id").values_list("id", flat=True)
    )
    if len(ids) > 1:
        Model.objects.using(db_alias).exclude(id=ids[0]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0037_gasto_cuenta_contable"),
    ]

    operations = [
        migrations.RunPython(deduplicar_impuesto_consumo, migrations.RunPython.noop),
        migrations.AddField(
            model_name="gastoimpuestoconsumocuentacontable",
            name="registro_unico",
            field=models.BooleanField(
                default=True,
                editable=False,
                verbose_name="registro único",
            ),
        ),
        migrations.AddConstraint(
            model_name="gastoimpuestoconsumocuentacontable",
            constraint=models.UniqueConstraint(
                fields=("registro_unico",),
                name="uq_ttp_gasto_impuesto_consumo_singleton",
            ),
        ),
    ]
