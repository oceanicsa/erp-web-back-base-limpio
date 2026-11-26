# Generated manually — eliminar fecha de aniversario en tercero

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0023_remove_parametrizaciondashboard_created_by_and_more"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="tercero",
            name="fecha_aniversario",
        ),
    ]
