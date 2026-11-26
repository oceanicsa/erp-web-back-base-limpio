from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0020_remove_terceroemail_acepta_marketing"),
    ]

    operations = [
        migrations.CreateModel(
            name="Domiciliario",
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
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado"),
                ),
                (
                    "activo",
                    models.BooleanField(default=True, verbose_name="activo"),
                ),
                (
                    "nombre",
                    models.CharField(max_length=250, unique=True, verbose_name="nombre"),
                ),
                (
                    "telefono",
                    models.CharField(
                        blank=True, max_length=100, null=True, verbose_name="telefono"
                    ),
                ),
                (
                    "identificacion",
                    models.CharField(
                        blank=True,
                        max_length=100,
                        null=True,
                        verbose_name="identificacion",
                    ),
                ),
            ],
            options={
                "verbose_name": "domiciliario",
                "verbose_name_plural": "domiciliarios",
                "db_table": "ttp_domiciliario",
                "ordering": ["nombre"],
            },
        ),
    ]
