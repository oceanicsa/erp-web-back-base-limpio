# Generated manually — edición manual de asientos con origen automático

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("contabilidad", "0086_gasto_cuenta_contrapartida"),
    ]

    operations = [
        migrations.AddField(
            model_name="documentoct",
            name="asiento_ajustado_manual",
            field=models.BooleanField(
                db_index=True,
                default=False,
                verbose_name="asiento ajustado manualmente",
            ),
        ),
        migrations.AddField(
            model_name="documentoct",
            name="asiento_ajustado_en",
            field=models.DateTimeField(
                blank=True,
                null=True,
                verbose_name="asiento ajustado en",
            ),
        ),
        migrations.AddField(
            model_name="documentoct",
            name="asiento_ajustado_por",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="documentos_ct_ajuste_asiento",
                to=settings.AUTH_USER_MODEL,
                verbose_name="asiento ajustado por",
            ),
        ),
    ]