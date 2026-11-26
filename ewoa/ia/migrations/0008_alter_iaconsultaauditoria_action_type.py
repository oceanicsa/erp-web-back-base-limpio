# Estado final unificado tras merge 0006 (choices + max_length=32).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ia", "0007_merge_20260909_ia_0006"),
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
                max_length=32,
                verbose_name="tipo de acción",
            ),
        ),
    ]
