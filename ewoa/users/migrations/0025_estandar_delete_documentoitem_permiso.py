# Rol Estándar: permitir eliminar ítems de documento (carrito POS / facturación).

from django.db import migrations


def sincronizar_grupos_estandar_tenant(apps, schema_editor):
    from ewoa.users.services.user_role_service import sync_role_groups

    sync_role_groups(schema_editor.connection.alias)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0024_alter_oceanicdiplomanotificacionvisto_id_and_more"),
    ]

    operations = [
        migrations.RunPython(
            sincronizar_grupos_estandar_tenant,
            noop_reverse,
        ),
    ]
