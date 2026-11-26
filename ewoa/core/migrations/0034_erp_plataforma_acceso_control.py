from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0033_alter_suscriptorempresa_integraciones_conexiones_programadas_activo"),
    ]

    operations = [
        migrations.CreateModel(
            name="ErpPlataformaAccesoControl",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("ingreso_bloqueado", models.BooleanField(default=False)),
                (
                    "mensaje_ingreso",
                    models.TextField(
                        default=(
                            "Estamos realizando una actualización del sistema. "
                            "Por favor, intenta ingresar más tarde."
                        ),
                    ),
                ),
                ("actualizado_en", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "Control de acceso plataforma ERP",
                "verbose_name_plural": "Control de acceso plataforma ERP",
            },
        ),
    ]
