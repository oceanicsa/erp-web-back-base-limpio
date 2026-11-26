# Generated manually — base mínima ICA + valor por mil.

from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import migrations, models


def poblar_valor_por_1000(apps, schema_editor):
    """Rellena valor_por_1000 desde pct_ica en el alias de BD de la migración."""
    connection = schema_editor.connection
    table = "ttp_config_rete_ica_empresa"
    if table not in connection.introspection.table_names():
        # 0050 faked o aún no materializada en este tenant.
        return

    Config = apps.get_model("contabilidad", "ConfigReteIcaEmpresa")
    db_alias = connection.alias
    for row in Config.objects.using(db_alias).all():
        pct = row.pct_ica or Decimal("1")
        row.valor_por_1000 = (pct * Decimal("10")).quantize(Decimal("0.000001"))
        row.save(using=db_alias, update_fields=["valor_por_1000"])


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0050_config_rete_ica"),
    ]

    operations = [
        migrations.AddField(
            model_name="configreteicaempresa",
            name="valor_por_1000",
            field=models.DecimalField(
                decimal_places=6,
                default=Decimal("10.000000"),
                help_text=(
                    "Tarifa municipal: retención = base × valor_por_1000 / 1000. "
                    "Default 10 (= 1%). Se mantiene alineado con pct_ica."
                ),
                max_digits=12,
                validators=[MinValueValidator(0)],
                verbose_name="valor por cada 1.000",
            ),
        ),
        migrations.AddField(
            model_name="configreteicaempresa",
            name="monto_minimo",
            field=models.DecimalField(
                decimal_places=6,
                default=Decimal("0"),
                help_text="Base sin IVA mínima para aplicar ReteICA. 0 = sin mínimo.",
                max_digits=21,
                validators=[MinValueValidator(0)],
                verbose_name="monto mínimo base ICA",
            ),
        ),
        migrations.RunPython(poblar_valor_por_1000, migrations.RunPython.noop),
    ]
