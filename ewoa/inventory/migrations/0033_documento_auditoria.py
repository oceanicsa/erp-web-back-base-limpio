from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0032_documento_mesa_fk"),
    ]

    operations = [
        migrations.CreateModel(
            name="DocumentoAuditoria",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("accion", models.CharField(choices=[("crear_item", "Crear ítem"), ("modificar_item", "Modificar ítem"), ("eliminar_item", "Eliminar ítem")], max_length=20)),
                ("motivo", models.TextField(blank=True, null=True)),
                ("datos_anteriores", models.JSONField(blank=True, default=dict, null=True)),
                ("datos_nuevos", models.JSONField(blank=True, default=dict, null=True)),
                ("documento", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="documentos_auditorias", to="inventory.documento")),
                ("documento_item", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="documentos_auditorias", to="inventory.documentoitem")),
                ("usuario", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="documentos_auditorias", to="users.user")),
            ],
            options={
                "verbose_name": "documento auditoría",
                "verbose_name_plural": "documentos auditorías",
                "db_table": "inm_documento_auditoria",
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddIndex(
            model_name="documentoauditoria",
            index=models.Index(fields=["documento"], name="inm_documen_documen_35794e_idx"),
        ),
        migrations.AddIndex(
            model_name="documentoauditoria",
            index=models.Index(fields=["documento_item"], name="inm_documen_documen_9fdb13_idx"),
        ),
        migrations.AddIndex(
            model_name="documentoauditoria",
            index=models.Index(fields=["accion"], name="inm_documen_accion_4ead40_idx"),
        ),
    ]
