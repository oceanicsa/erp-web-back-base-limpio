from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0057_alter_documento_origen_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="grupo",
            name="ecommerce_id",
            field=models.PositiveIntegerField(
                blank=True,
                help_text="Identificador de la categoría en WooCommerce tras la sincronización.",
                null=True,
                verbose_name="ID categoría WooCommerce",
            ),
        ),
        migrations.AddField(
            model_name="producto",
            name="ecommerce_mostrar",
            field=models.PositiveSmallIntegerField(
                blank=True,
                choices=[(0, "No sincronizar"), (1, "Publicar en tienda"), (2, "Sincronizar como borrador")],
                default=None,
                help_text="1=publicar en WooCommerce, 2=sincronizar como borrador, vacío/null=no aplica.",
                null=True,
                verbose_name="visibilidad e-commerce",
            ),
        ),
        migrations.AddField(
            model_name="producto",
            name="peso_kg",
            field=models.DecimalField(
                blank=True,
                decimal_places=4,
                default=None,
                help_text="Peso para envío a WooCommerce (campo weight).",
                max_digits=12,
                null=True,
                verbose_name="peso (kg)",
            ),
        ),
    ]
