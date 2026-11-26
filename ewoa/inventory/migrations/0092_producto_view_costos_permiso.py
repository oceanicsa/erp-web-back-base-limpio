# Permiso para ver costos de productos (excluido del rol Estándar).

from django.db import migrations


def configurar_permiso_costos_producto(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.filter(app_label="inventory", model="producto").first()
    if not ct:
        return

    perm, _ = Permission.objects.get_or_create(
        content_type=ct,
        codename="view_producto_costos",
        defaults={"name": "Puede ver costos de productos"},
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
        ("inventory", "0091_documentoitemrelacion_origen_protect"),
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
                    (
                        "view_producto_costos",
                        "Puede ver costos de productos",
                    ),
                ],
                "verbose_name": "producto",
                "verbose_name_plural": "productos",
            },
        ),
        migrations.RunPython(
            configurar_permiso_costos_producto,
            noop_reverse,
        ),
    ]
