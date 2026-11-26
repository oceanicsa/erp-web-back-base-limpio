# Generated manually for cab_req_operador_crediticio (0 u 2)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0048_tipodocumento_inc_bolsa_cantidad_sugerir"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipodocumento",
            name="cab_req_operador_crediticio",
            field=models.SmallIntegerField(
                choices=[(0, "No"), (2, "Si opcional")],
                default=0,
                verbose_name="Cabecera requiere operador crediticio",
            ),
        ),
    ]
