# Agrega el choice LECTURA_FACTURA al IaActionType (solo metadata, sin cambio de esquema).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ia", "0004_iaconsultaauditoria_updated_at_index"),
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
                ],
                default="chat",
                max_length=16,
                verbose_name="tipo de acción",
            ),
        ),
    ]
