from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("calendario_tributario", "0001_initial"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="ctuvencimiento",
            name="ctu_vencimiento_grupo_idx",
        ),
    ]
