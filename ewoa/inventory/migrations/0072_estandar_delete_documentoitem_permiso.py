# Quitar eliminar ítems de documento del rol Estándar.

from django.db import migrations


def quitar_delete_documentoitem_grupo_estandar(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.filter(
        app_label="inventory", model="documentoitem"
    ).first()
    if not ct:
        return

    perm = Permission.objects.filter(
        content_type=ct,
        codename="delete_documentoitem",
    ).first()
    if not perm:
        return

    try:
        estandar = Group.objects.get(name="Estandar")
        estandar.permissions.remove(perm)
    except Group.DoesNotExist:
        pass


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0071_estandar_delete_documento_permiso"),
    ]

    operations = [
        migrations.RunPython(
            quitar_delete_documentoitem_grupo_estandar,
            noop_reverse,
        ),
    ]
