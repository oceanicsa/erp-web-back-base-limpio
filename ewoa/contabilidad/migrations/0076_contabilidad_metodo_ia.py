import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0075_erppymewebhookindex_create_table"),
    ]

    operations = [
        migrations.CreateModel(
            name="ContabilidadMetodoIa",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("registro_unico", models.BooleanField(default=True, editable=False)),
                ("metodo", models.CharField(choices=[("parametrizacion", "Parametrización"), ("ia", "Inteligencia artificial")], default="parametrizacion", max_length=32)),
                ("umbral", models.PositiveSmallIntegerField(default=90, validators=[django.core.validators.MinValueValidator(70), django.core.validators.MaxValueValidator(99)])),
                ("bajo_umbral", models.CharField(choices=[("por_revisar", "Por revisar"), ("cuenta_comodin", "Cuenta comodín")], default="por_revisar", max_length=32)),
                ("sin_cupo", models.CharField(choices=[("por_revisar", "Por revisar"), ("parametrizacion", "Parametrización")], default="por_revisar", max_length=32)),
                ("instrucciones", models.TextField(blank=True, default="", max_length=2000)),
            ],
            options={
                "verbose_name": "método contabilización IA",
                "verbose_name_plural": "método contabilización IA",
                "db_table": "ctp_contabilidad_metodo_ia",
            },
        ),
        migrations.AddConstraint(
            model_name="contabilidadmetodoia",
            constraint=models.UniqueConstraint(fields=("registro_unico",), name="uq_ctp_contabilidad_metodo_ia_singleton"),
        ),
        migrations.CreateModel(
            name="ContabilidadIaPorRevisar",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("origen", models.CharField(db_index=True, max_length=16)),
                ("documento_id", models.PositiveBigIntegerField(db_index=True)),
                ("tipo", models.CharField(blank=True, default="", max_length=64)),
                ("numero", models.CharField(blank=True, default="", max_length=64)),
                ("fecha", models.DateField(blank=True, null=True)),
                ("tercero", models.CharField(blank=True, default="", max_length=255)),
                ("total", models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ("pregunta_al_contador", models.TextField(blank=True, null=True)),
                ("estado", models.CharField(choices=[("por_revisar", "Por revisar"), ("descuadrado", "Descuadrado")], default="por_revisar", max_length=32)),
                ("resuelto", models.BooleanField(default=False)),
            ],
            options={
                "verbose_name": "contabilidad IA por revisar",
                "verbose_name_plural": "contabilidad IA por revisar",
                "db_table": "ctp_contabilidad_ia_por_revisar",
            },
        ),
        migrations.AddIndex(
            model_name="contabilidadiaporrevisar",
            index=models.Index(fields=["resuelto", "-created_at"], name="idx_ctb_ia_por_rev_abiertos"),
        ),
    ]
