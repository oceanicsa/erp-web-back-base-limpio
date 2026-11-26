from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0076_contabilidad_metodo_ia"),
    ]

    operations = [
        migrations.CreateModel(
            name="ContabilidadIaAuditoria",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("documento_inv_id", models.PositiveBigIntegerField(db_index=True)),
                (
                    "documento_ct_id",
                    models.PositiveBigIntegerField(
                        blank=True, db_index=True, null=True
                    ),
                ),
                ("operacion", models.CharField(blank=True, default="", max_length=64)),
                (
                    "prompt_version",
                    models.CharField(blank=True, default="", max_length=32),
                ),
                ("modelo", models.CharField(blank=True, default="", max_length=128)),
                ("tokens_entrada", models.PositiveIntegerField(default=0)),
                ("tokens_salida", models.PositiveIntegerField(default=0)),
                ("iteraciones", models.PositiveSmallIntegerField(default=1)),
                ("exito", models.BooleanField(default=False)),
                ("respuesta_json", models.JSONField(blank=True, default=dict)),
            ],
            options={
                "verbose_name": "auditoría contabilidad IA",
                "verbose_name_plural": "auditorías contabilidad IA",
                "db_table": "ctp_contabilidad_ia_auditoria",
                "indexes": [
                    models.Index(
                        fields=["-created_at"],
                        name="idx_ctb_ia_aud_fecha",
                    ),
                ],
            },
        ),
    ]
