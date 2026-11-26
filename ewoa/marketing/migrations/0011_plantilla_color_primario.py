from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("marketing", "0010_plantilla_sin_descuento"),
    ]

    operations = [
        migrations.AddField(
            model_name="plantillamensajemarketing",
            name="color_primario",
            field=models.CharField(
                default="#FF6F28",
                help_text="Color hexadecimal de la plantilla (ej: #FF6F28).",
                max_length=7,
                verbose_name="color primario",
            ),
        ),
    ]
