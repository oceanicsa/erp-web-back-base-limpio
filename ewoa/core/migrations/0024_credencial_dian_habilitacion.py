from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0023_parametrizacion_agente_sesion_unica_en_curso"),
    ]

    operations = [
        migrations.CreateModel(
            name="CredencialDianHabilitacion",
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
                    "modo_login",
                    models.CharField(
                        choices=[
                            ("tercero", "A nombre de un tercero"),
                            ("propio", "A nombre propio"),
                        ],
                        default="tercero",
                        max_length=20,
                        verbose_name="modo de login",
                    ),
                ),
                (
                    "tipo_identificacion",
                    models.CharField(
                        default="13",
                        max_length=20,
                        verbose_name="tipo de identificación",
                    ),
                ),
                (
                    "nit_representante",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=30,
                        verbose_name="documento del representante",
                    ),
                ),
                (
                    "nit_empresa",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=20,
                        verbose_name="NIT de la empresa",
                    ),
                ),
                (
                    "contrasena_cifrada",
                    models.TextField(
                        blank=True,
                        default="",
                        help_text=(
                            "Contraseña MUISCA cifrada con Fernet. "
                            "No exponer en logs."
                        ),
                        verbose_name="contraseña cifrada",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True),
                ),
            ],
            options={
                "verbose_name": "credencial DIAN de habilitación",
                "verbose_name_plural": "credenciales DIAN de habilitación",
                "db_table": "core_credencial_dian_habilitacion",
            },
        ),
    ]
