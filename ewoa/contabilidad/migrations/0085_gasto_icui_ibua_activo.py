# Campo activo faltante en singletons ICUI/IBUA (CreateUpdateMixin).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0084_gasto_impuesto_icui_ibua_singleton"),
    ]

    operations = [
        migrations.AddField(
            model_name="gastoimpuestoicuicuentacontable",
            name="activo",
            field=models.BooleanField(default=True, verbose_name="activo"),
        ),
        migrations.AddField(
            model_name="gastoimpuestoibuacuentacontable",
            name="activo",
            field=models.BooleanField(default=True, verbose_name="activo"),
        ),
    ]
