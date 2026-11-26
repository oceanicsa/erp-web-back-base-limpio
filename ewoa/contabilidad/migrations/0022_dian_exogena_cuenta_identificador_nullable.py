import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0021_dian_exogena_concepto_export_print_permissions"),
    ]

    operations = [
        migrations.AlterField(
            model_name="dianexogenacuentacontable",
            name="identificador_columna_destino",
            field=models.PositiveSmallIntegerField(
                blank=True,
                null=True,
                validators=[django.core.validators.MinValueValidator(0)],
                verbose_name="identificador columna destino",
            ),
        ),
    ]
