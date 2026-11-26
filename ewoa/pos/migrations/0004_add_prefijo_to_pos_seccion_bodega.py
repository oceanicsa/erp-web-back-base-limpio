# Generated manually
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("pos", "0003_rename_pos_kds_gru_seccion_9d4b2c_idx_pos_kds_gru_seccion_db9b3b_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="posseccionbodega",
            name="prefijo",
            field=models.CharField(
                blank=True,
                null=True,
                max_length=50,
                verbose_name="prefijo",
            ),
        ),
    ]

