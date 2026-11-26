from django.db import migrations, models

import ewoa.core.utils.validators


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0069_domicilio_pos"),
    ]

    operations = [
        migrations.AlterField(
            model_name="diantarifaiva",
            name="descripcion",
            field=models.CharField(
                max_length=250,
                validators=[ewoa.core.utils.validators.validar_descripcion],
                verbose_name="descripción",
            ),
        ),
    ]
