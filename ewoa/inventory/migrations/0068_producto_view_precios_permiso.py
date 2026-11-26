# Permiso para ver/editar precios de productos (excluido del rol Estándar).

from django.db import migrations


def configurar_permiso_precios_producto(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.filter(app_label="inventory", model="producto").first()
    if not ct:
        return

    perm, _ = Permission.objects.get_or_create(
        content_type=ct,
        codename="view_producto_precios",
        defaults={"name": "Puede ver y editar precios de productos"},
    )

    try:
        estandar = Group.objects.get(name="Estandar")
        estandar.permissions.remove(perm)
    except Group.DoesNotExist:
        pass

    try:
        admin = Group.objects.get(name="Administrador")
        admin.permissions.add(perm)
    except Group.DoesNotExist:
        pass


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0067_alter_dianimpuestocigarrillotarifa_tarifa"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="producto",
            options={
                "ordering": ["descripcion", "codigo"],
                "permissions": [
                    (
                        "view_producto_precios",
                        "Puede ver y editar precios de productos",
                    ),
                ],
                "verbose_name": "producto",
                "verbose_name_plural": "productos",
            },
        ),
        migrations.RunPython(
            configurar_permiso_precios_producto,
            noop_reverse,
        ),
    ]
