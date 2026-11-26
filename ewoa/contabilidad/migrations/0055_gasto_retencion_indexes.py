# Índices explícitos en gasto retención cuenta contable.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0054_ti_retencion_cuentas_protect"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="gastoretencioncuentacontable",
            index=models.Index(fields=["activo"], name="idx_ttp_gasto_ret_activo"),
        ),
        migrations.AddIndex(
            model_name="gastoretencioncuentacontable",
            index=models.Index(fields=["created_at"], name="idx_ttp_gasto_ret_created"),
        ),
    ]
