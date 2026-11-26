from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0033_documento_auditoria"),
    ]

    operations = [
        migrations.AlterField(
            model_name="documentoauditoria",
            name="accion",
            field=models.CharField(
                max_length=20,
                choices=[
                    ("crear_item", "Crear ítem"),
                    ("modificar_item", "Modificar ítem"),
                    ("eliminar_item", "Eliminar ítem"),
                    ("modificar_documento", "Modificar documento"),
                ],
            ),
        ),
    ]

