# Generated manually — ICUI/IBUA e impuesto_iva en líneas de gasto.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0139_alter_facturacionmasivaejecucion_permitir_repetir_periodo"),
    ]

    operations = [
        migrations.AddField(
            model_name="gastodocumento",
            name="impuesto_iva",
            field=models.ForeignKey(
                blank=True,
                db_index=True,
                null=True,
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="gastos_documento",
                to="inventory.diantarifaiva",
                verbose_name="tarifa IVA",
            ),
        ),
        migrations.AddField(
            model_name="gastodocumento",
            name="porcentaje_icui",
            field=models.DecimalField(
                decimal_places=4,
                default=0,
                help_text="Opcional. Digitación manual.",
                max_digits=8,
                verbose_name="porcentaje ICUI",
            ),
        ),
        migrations.AddField(
            model_name="gastodocumento",
            name="valor_icui",
            field=models.DecimalField(
                decimal_places=6,
                default=0,
                help_text="Calculado: valor_base × % ICUI / 100",
                max_digits=20,
                verbose_name="valor ICUI",
            ),
        ),
        migrations.AddField(
            model_name="gastodocumento",
            name="valor_ibua",
            field=models.DecimalField(
                decimal_places=6,
                default=0,
                help_text="Digitación manual (no es porcentaje).",
                max_digits=20,
                verbose_name="valor IBUA",
            ),
        ),
        migrations.AlterField(
            model_name="gastodocumento",
            name="valor_total",
            field=models.DecimalField(
                decimal_places=6,
                default=0,
                help_text=(
                    "valor_base + valor_iva + valor_consumo + valor_icui + valor_ibua"
                ),
                max_digits=20,
                verbose_name="valor total",
            ),
        ),
    ]
