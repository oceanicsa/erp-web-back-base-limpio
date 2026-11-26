from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0105_fcp_ndp_no_electronico"),
    ]

    operations = [
        migrations.CreateModel(
            name="AlertaInventarioEstado",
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
                    "contador_avisos",
                    models.PositiveIntegerField(
                        default=0, verbose_name="contador de avisos"
                    ),
                ),
                (
                    "estaba_bajo_umbral",
                    models.BooleanField(
                        default=False, verbose_name="estaba bajo umbral"
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "producto",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="alerta_inventario_estado",
                        to="inventory.producto",
                        verbose_name="producto",
                    ),
                ),
            ],
            options={
                "verbose_name": "estado alerta inventario",
                "verbose_name_plural": "estados alerta inventario",
                "db_table": "ine_alerta_inventario_estado",
            },
        ),
    ]
