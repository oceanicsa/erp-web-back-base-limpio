# Generated manually — conceptos venta cartera (ajuste al peso, anticipo).

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0077_contabilidad_ia_auditoria"),
    ]

    operations = [
        migrations.AddField(
            model_name="configconceptosventaempresa",
            name="cuenta_ajuste_al_peso",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="config_conceptos_venta_ajuste_peso",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta ajuste al peso (cartera)",
            ),
        ),
        migrations.AddField(
            model_name="configconceptosventaempresa",
            name="cuenta_anticipo_cliente",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="config_conceptos_venta_anticipo_cliente",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta anticipo cliente (cartera)",
            ),
        ),
    ]
