# tipo_persona en SuscriptorEmpresa (natural | juridica)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0016_alter_eventocola_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="suscriptorempresa",
            name="tipo_persona",
            field=models.CharField(
                choices=[
                    ("natural", "Persona natural"),
                    ("juridica", "Persona jurídica"),
                ],
                db_index=True,
                default="natural",
                help_text=(
                    "Natural o jurídica según el registro. Usado en retenciones y DIAN."
                ),
                max_length=16,
                verbose_name="tipo de persona",
            ),
        ),
    ]
