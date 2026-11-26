# Generated manually for IaConsultaAuditoria.updated_at + índice de cupo

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ia", "0003_alter_iaconfiguracionempresa_habilitado_empresa"),
    ]

    operations = [
        migrations.AddField(
            model_name="iaconsultaauditoria",
            name="updated_at",
            field=models.DateTimeField(auto_now=True, verbose_name="actualizado"),
        ),
        migrations.AddIndex(
            model_name="iaconsultaauditoria",
            index=models.Index(
                fields=["created_at", "action_type"],
                name="cia_audit_created_action_idx",
            ),
        ),
    ]
