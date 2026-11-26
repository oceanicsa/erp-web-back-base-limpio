# Generated manually — permiso certificado ReteICA

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0022_documentoct_certificado_retefuente_permission"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="documentoct",
            options={
                "ordering": ["prefijo", "numero_documento"],
                "permissions": [
                    (
                        "certificado_retefuente_generate",
                        "Generar certificado de retención en la fuente",
                    ),
                    (
                        "certificado_reteica_generate",
                        "Generar certificado de ReteICA",
                    ),
                ],
                "verbose_name": "documento contable",
                "verbose_name_plural": "documentos contables",
            },
        ),
    ]
