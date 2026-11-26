# Generated manually for bootstrap: users 0001 solo depende de auth; FKs a core/inventory aquí.

import django.db.models.deletion
from django.db import migrations, models


def _column_exists(schema_editor, table_name: str, column_name: str) -> bool:
    connection = schema_editor.connection
    if connection.vendor != "postgresql":
        raise NotImplementedError(
            "0006_user_empresa_bodega_fk solo contempla PostgreSQL (column check)."
        )
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT COUNT(*) FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = %s
              AND column_name = %s
            """,
            [table_name, column_name],
        )
        return cursor.fetchone()[0] > 0


def add_user_empresa_bodega_if_needed(apps, schema_editor):
    """
    Instalaciones nuevas: añade empresa_id y bodega_id vía schema editor.
    BD ya migradas con el 0001 antiguo: las columnas existen; no hace nada en BD.

    Los destinos de la FK deben ser modelos históricos de ``apps`` (no strings):
    dentro de ``SeparateDatabaseAndState`` el schema editor no resuelve
    ``'core.suscriptorempresa'`` y lanza ValueError.
    """
    User = apps.get_model("users", "User")
    Empresa = apps.get_model("core", "SuscriptorEmpresa")
    Bodega = apps.get_model("inventory", "Bodega")
    table = User._meta.db_table
    if _column_exists(schema_editor, table, "empresa_id"):
        return

    empresa_field = models.ForeignKey(
        Empresa,
        on_delete=django.db.models.deletion.SET_NULL,
        null=True,
        blank=True,
        related_name="usuarios",
        verbose_name="empresa",
    )
    empresa_field.set_attributes_from_name("empresa")
    schema_editor.add_field(User, empresa_field)

    bodega_field = models.ForeignKey(
        Bodega,
        on_delete=django.db.models.deletion.SET_NULL,
        null=True,
        blank=True,
        related_name="usuarios",
        verbose_name="bodega",
    )
    bodega_field.set_attributes_from_name("bodega")
    schema_editor.add_field(User, bodega_field)


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0005_alter_usuarioimprimirmarcado_configuracion"),
        ("core", "0001_initial"),
        ("inventory", "0001_initial"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(
                    add_user_empresa_bodega_if_needed,
                    migrations.RunPython.noop,
                ),
            ],
            state_operations=[
                migrations.AddField(
                    model_name="user",
                    name="empresa",
                    field=models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="usuarios",
                        to="core.suscriptorempresa",
                        verbose_name="empresa",
                    ),
                ),
                migrations.AddField(
                    model_name="user",
                    name="bodega",
                    field=models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="usuarios",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
            ],
        ),
    ]
