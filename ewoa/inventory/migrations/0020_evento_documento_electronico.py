# Generated manually for evento documento electrónico

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0019_rename_inventory_f_sqs_msg_idx_inventory_f_sqs_mes_3c3aba_idx_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="DianTipoRechazoEvento",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("descripcion", models.CharField(max_length=250, unique=True, verbose_name="descripción")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("codigo", models.CharField(blank=True, db_index=True, max_length=10, null=True, verbose_name="código")),
            ],
            options={
                "verbose_name": "Tipo rechazo evento DIAN",
                "verbose_name_plural": "Tipos rechazo evento DIAN",
                "db_table": "ttp_dian_tipo_rechazo_evento",
                "ordering": ["descripcion"],
            },
        ),
        migrations.CreateModel(
            name="DocumentoElectronicoEvento",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("tipo_evento", models.SmallIntegerField(choices=[(1, "Acuse Recibido"), (2, "Reclamo"), (3, "Recibo Bien"), (4, "Aceptación Expresa"), (5, "Aceptación Tácita")], db_index=True)),
                ("fecha_envio", models.DateTimeField()),
                ("respuesta", models.JSONField(blank=True, default=dict, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("documento_electronico", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="eventos", to="inventory.documentoelectronico")),
                ("tipo_rechazo", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="eventos_documento", to="inventory.diantiporechazoevento")),
            ],
            options={
                "verbose_name": "Evento documento electrónico",
                "verbose_name_plural": "Eventos documento electrónico",
                "db_table": "inm_documento_electr_evento",
                "ordering": ["-fecha_envio"],
                "unique_together": {("documento_electronico", "tipo_evento")},
            },
        ),
        migrations.CreateModel(
            name="DocumentoElectronicoLogEvento",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                ("tipo_evento", models.SmallIntegerField(choices=[(1, "Acuse Recibido"), (2, "Reclamo"), (3, "Recibo Bien"), (4, "Aceptación Expresa"), (5, "Aceptación Tácita")])),
                ("fecha_hora", models.DateTimeField()),
                ("exito", models.BooleanField(default=False)),
                ("mensaje_respuesta", models.TextField(blank=True, null=True)),
                ("payload_enviado", models.JSONField(blank=True, default=dict, null=True)),
                ("response_recibido", models.JSONField(blank=True, default=dict, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("documento", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="eventos_logs", to="inventory.documento")),
                ("documento_electronico", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="eventos_logs", to="inventory.documentoelectronico")),
                ("tipo_rechazo", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="eventos_logs", to="inventory.diantiporechazoevento")),
            ],
            options={
                "verbose_name": "Log evento documento electrónico",
                "verbose_name_plural": "Logs eventos documento electrónico",
                "db_table": "inm_documento_electr_log_evento",
                "ordering": ["-fecha_hora"],
            },
        ),
        migrations.AddIndex(
            model_name="documentoelectronicoevento",
            index=models.Index(fields=["documento_electronico", "tipo_evento"], name="inm_doc_ele_documen_idx"),
        ),
        migrations.AddIndex(
            model_name="documentoelectronicologevento",
            index=models.Index(fields=["documento_electronico"], name="inm_doc_ele_log_doc_idx"),
        ),
        migrations.AddIndex(
            model_name="documentoelectronicologevento",
            index=models.Index(fields=["documento"], name="inm_doc_ele_log_doc2_idx"),
        ),
    ]
