# Rol Estándar: solo lectura de configuración general (p. ej. GET /api/pos/configuracion/).

from django.db import migrations


def agregar_view_configuraciongeneral_grupo_estandar(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    ContentType = apps.get_model("contenttypes", "ContentType")
    db_alias = schema_editor.connection.alias

    ct = (
        ContentType.objects.using(db_alias)
        .filter(app_label="core", model="configuraciongeneral")
        .first()
    )
    if not ct:
        return

    perm_view = (
        Permission.objects.using(db_alias)
        .filter(content_type=ct, codename="view_configuraciongeneral")
        .first()
    )
    if not perm_view:
        return

    permisos_quitar = Permission.objects.using(db_alias).filter(
        content_type=ct,
        codename__in=(
            "add_configuraciongeneral",
            "change_configuraciongeneral",
            "delete_configuraciongeneral",
        ),
    )

    try:
        estandar = Group.objects.using(db_alias).get(name="Estandar")
        estandar.permissions.add(perm_view)
        estandar.permissions.remove(*permisos_quitar)
    except Group.DoesNotExist:
        pass


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0010_user_solo_tipos_factura_venta_compra"),
    ]

    operations = [
        migrations.RunPython(
            agregar_view_configuraciongeneral_grupo_estandar,
            noop_reverse,
        ),
    ]
