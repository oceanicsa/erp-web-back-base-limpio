import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0070_alter_diantarifaiva_descripcion"),
        ("users", "0008_user_acceso_todas_empresas"),
    ]

    operations = [
        migrations.CreateModel(
            name="UsuarioTipoDocumentoPermitido",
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
                    "tipo_documento",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="usuarios_con_permiso",
                        to="inventory.tipodocumento",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tipos_documento_permitidos",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "tipo de documento permitido para usuario",
                "verbose_name_plural": "tipos de documento permitidos para usuario",
                "db_table": "ttp_usuario_tipo_documento_permitido",
                "indexes": [
                    models.Index(
                        fields=["usuario"], name="ttp_usu_td_perm_usuario_idx"
                    ),
                    models.Index(
                        fields=["tipo_documento"],
                        name="ttp_usu_td_perm_tipo_doc_idx",
                    ),
                ],
                "unique_together": {("usuario", "tipo_documento")},
            },
        ),
    ]
