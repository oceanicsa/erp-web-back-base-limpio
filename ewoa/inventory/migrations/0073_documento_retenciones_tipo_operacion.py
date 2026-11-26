# Generated manually for HU terceros / retenciones contabilidad

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0072_modo_interfaz_contabilidad_dos_valores"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="tot_valor_retefuente",
            field=models.DecimalField(
                decimal_places=6,
                default=0,
                max_digits=20,
                verbose_name="total valor retefuente",
            ),
        ),
        migrations.AddField(
            model_name="documento",
            name="tot_valor_reteica",
            field=models.DecimalField(
                decimal_places=6,
                default=0,
                max_digits=20,
                verbose_name="total valor reteICA",
            ),
        ),
        migrations.AddField(
            model_name="documento",
            name="tipo_operacion",
            field=models.SmallIntegerField(
                blank=True,
                choices=[
                    (1, "Compras"),
                    (2, "Servicios"),
                    (3, "Honorarios"),
                    (4, "Arrendamientos"),
                ],
                help_text="Tipo de operación para retenciones (compras, servicios, honorarios, arrendamiento).",
                null=True,
                verbose_name="tipo de operación",
            ),
        ),
    ]
