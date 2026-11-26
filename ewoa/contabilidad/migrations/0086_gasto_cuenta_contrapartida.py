# Cuenta de contrapartida (crédito) por gasto en parametrización contable.

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0085_gasto_icui_ibua_activo"),
    ]

    operations = [
        migrations.AddField(
            model_name="gastocuentacontable",
            name="cuenta_contable_contrapartida",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="gastos_cuenta_contrapartida",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable de contrapartida (crédito)",
            ),
        ),
    ]