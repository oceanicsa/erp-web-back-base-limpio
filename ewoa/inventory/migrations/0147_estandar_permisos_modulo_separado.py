# Rol Estándar: permisos del módulo Separados (modelos nuevos + pagos).

from django.db import migrations


def sincronizar_grupo_estandar_separados(apps, schema_editor):
    from ewoa.users.services.user_role_service import sync_role_groups

    sync_role_groups(schema_editor.connection.alias)


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0146_tipo_documento_column_defaults_menu"),
    ]

    operations = [
        migrations.RunPython(
            sincronizar_grupo_estandar_separados,
            migrations.RunPython.noop,
        ),
    ]
