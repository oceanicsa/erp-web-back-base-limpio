# Generated manually for core.ServerErrorLog

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0007_transaccionpago"),
    ]

    operations = [
        migrations.CreateModel(
            name="ServerErrorLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="creado en")),
                ("path", models.CharField(blank=True, default="", max_length=2048, verbose_name="ruta")),
                ("method", models.CharField(blank=True, default="", max_length=16, verbose_name="método")),
                ("query_string", models.CharField(blank=True, default="", max_length=2048, verbose_name="query")),
                ("remote_addr", models.CharField(blank=True, default="", max_length=45, verbose_name="IP")),
                ("user_id", models.IntegerField(blank=True, null=True, verbose_name="usuario (id)")),
                ("empresa_id", models.IntegerField(blank=True, null=True, verbose_name="empresa (id)")),
                ("exception_type", models.CharField(blank=True, default="", max_length=255, verbose_name="tipo de excepción")),
                ("exception_message", models.TextField(blank=True, default="", verbose_name="mensaje")),
                ("traceback_text", models.TextField(blank=True, default="", verbose_name="traceback")),
            ],
            options={
                "verbose_name": "registro de error de servidor",
                "verbose_name_plural": "registros de error de servidor",
                "ordering": ("-created_at",),
            },
        ),
    ]
