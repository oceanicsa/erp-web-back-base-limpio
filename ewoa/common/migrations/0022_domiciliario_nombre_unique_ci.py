from django.db import migrations, models
from django.db.models.functions import Lower


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0021_domiciliario"),
    ]

    operations = [
        migrations.AlterField(
            model_name="domiciliario",
            name="nombre",
            field=models.CharField(max_length=250, verbose_name="nombre"),
        ),
        migrations.AddConstraint(
            model_name="domiciliario",
            constraint=models.UniqueConstraint(
                Lower("nombre"),
                name="uq_ttp_domiciliario_nombre_lower",
            ),
        ),
    ]
