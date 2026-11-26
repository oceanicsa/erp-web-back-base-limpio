# Generated manually — permiso certificado retefuente

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0021_consultas_dian_auditoria_detalle"),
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
                ],
                "verbose_name": "documento contable",
                "verbose_name_plural": "documentos contables",
            },
        ),
    ]
