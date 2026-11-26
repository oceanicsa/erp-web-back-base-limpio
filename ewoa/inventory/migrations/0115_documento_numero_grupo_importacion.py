from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0114_grupo_usar_en_facturacion"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="numero_grupo_importacion",
            field=models.PositiveIntegerField(
                blank=True,
                help_text=(
                    "Valor de la columna NUMERO del Excel al importar movimientos; "
                    "no es el consecutivo del documento."
                ),
                null=True,
                verbose_name="número de grupo (importación Excel)",
            ),
        ),
        migrations.AddConstraint(
            model_name="documento",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    ("anulado", False),
                    ("numero_grupo_importacion__isnull", False),
                    ("origen", 3),
                ),
                fields=("tipo_de_documento", "prefijo", "numero_grupo_importacion"),
                name="uniq_inm_doc_import_grupo_prefijo_tipo",
            ),
        ),
    ]
