# Generated manually — cuentas contables globales ReteICA (FC/FV).

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0051_config_rete_ica_por_mil_minimo"),
    ]

    operations = [
        migrations.AddField(
            model_name="configreteicaempresa",
            name="cuenta_reteica_fc",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="config_rete_ica_fc",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta reteICA compra (FC/DS)",
            ),
        ),
        migrations.AddField(
            model_name="configreteicaempresa",
            name="cuenta_reteica_fv",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="config_rete_ica_fv",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta reteICA venta (FV)",
            ),
        ),
    ]
