import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0001_initial"),
        ("contabilidad", "0018_tmp_saldo_contabilidad_verificacion"),
    ]

    operations = [
        migrations.AddField(
            model_name="tmpsaldocontabilidadverificacion",
            name="centro_costo",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tmp_saldos_contabilidad_verificacion",
                to="common.centrodecosto",
                verbose_name="centro de costo",
            ),
        ),
        migrations.AddField(
            model_name="tmpsaldocontabilidadverificacion",
            name="tercero",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tmp_saldos_contabilidad_verificacion",
                to="common.tercero",
                verbose_name="tercero",
            ),
        ),
    ]
