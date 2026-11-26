"""Agrega nit_tercero a ConsultasDianConfig."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0018_consultas_dian_config"),
    ]

    operations = [
        migrations.AddField(
            model_name="consultasdianconfig",
            name="nit_tercero",
            field=models.CharField(
                blank=True,
                default="",
                help_text="NIT para consultas a nombre de tercero. Vacío = NIT de la empresa.",
                max_length=20,
                verbose_name="NIT del tercero",
            ),
        ),
    ]
