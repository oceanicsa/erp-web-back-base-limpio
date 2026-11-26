# Agrega LECTURA_EXTRACTO al IaActionType (solo metadata, sin cambio de esquema).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ia", "0005_iaactiontype_lectura_factura"),
    ]

    operations = [
        migrations.AlterField(
            model_name="iaconsultaauditoria",
            name="action_type",
            field=models.CharField(
                choices=[
                    ("sql", "Consulta SQL"),
                    ("dashboard", "Dashboard"),
                    ("report", "Informe"),
                    ("documento", "Documento"),
                    ("chat", "Chat sin ejecución"),
                    ("clarify", "Aclaración"),
                    ("lectura_factura", "Lectura factura OCR"),
                    ("lectura_extracto", "Lectura extracto bancario"),
                ],
                default="chat",
                max_length=16,
                verbose_name="tipo de acción",
            ),
        ),
    ]
