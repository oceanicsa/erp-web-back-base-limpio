from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0019_pos_puente_contabilidad"),
    ]

    operations = [
        migrations.AddField(
            model_name="posrecibocuentacontable",
            name="activo",
            field=models.BooleanField(default=True, verbose_name="activo"),
        ),
    ]
