# Añade columna activo (CreateUpdateMixin) si 0079 se aplicó sin ella.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0079_config_conceptos_cxp_cartera"),
    ]

    operations = [
        migrations.AddField(
            model_name="configconceptoscxpempresa",
            name="activo",
            field=models.BooleanField(default=True, verbose_name="activo"),
        ),
    ]
