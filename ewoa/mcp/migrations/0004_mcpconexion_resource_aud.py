# Generated manually for MCP Oceanic IA (multi-resource OAuth)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("mcp", "0003_rename_mcp_auditoria_empresa_creado_idx_mcp_auditor_empresa_146e64_idx"),
    ]

    operations = [
        migrations.AddField(
            model_name="mcpconexion",
            name="resource_aud",
            field=models.CharField(
                blank=True,
                default="",
                help_text="Audiencia OAuth (URL del recurso MCP).",
                max_length=512,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="mcpconexion",
            name="mcp_conexion_usuario_cliente_empresa_unique",
        ),
        migrations.AddConstraint(
            model_name="mcpconexion",
            constraint=models.UniqueConstraint(
                fields=("usuario", "cliente", "empresa_id", "resource_aud"),
                name="mcp_conexion_usuario_cliente_empresa_aud_unique",
            ),
        ),
    ]
