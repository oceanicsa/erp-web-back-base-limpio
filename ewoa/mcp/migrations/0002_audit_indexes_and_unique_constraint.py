# Generated manually for MCP audit fixes

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mcp", "0001_initial"),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name="mcpconexion",
            unique_together=set(),
        ),
        migrations.AddConstraint(
            model_name="mcpconexion",
            constraint=models.UniqueConstraint(
                fields=("usuario", "cliente", "empresa_id"),
                name="mcp_conexion_usuario_cliente_empresa_unique",
            ),
        ),
        migrations.AddIndex(
            model_name="mcpauditentry",
            index=models.Index(
                fields=["empresa_id", "creado_en"],
                name="mcp_auditoria_empresa_creado_idx",
            ),
        ),
    ]
