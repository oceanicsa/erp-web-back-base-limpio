from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0019_tercero_fechas_especiales_marketing"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="terceroemail",
            name="acepta_marketing",
        ),
    ]
