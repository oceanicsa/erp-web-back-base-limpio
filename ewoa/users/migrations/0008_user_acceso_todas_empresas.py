from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0007_restablecerpass_es_activacion_inicial"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="acceso_todas_empresas",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Si está activo, el usuario se provisiona en todas las empresas "
                    "existentes y en las que se creen en el futuro."
                ),
                verbose_name="acceso a todas las empresas",
            ),
        ),
    ]
