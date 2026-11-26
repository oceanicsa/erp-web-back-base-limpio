# Permiso dashboard «¿Cómo va mi negocio?» (excluido del rol Estándar).

from django.db import migrations


def configurar_permiso_balance_negocio(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.filter(app_label="inventory", model="producto").first()
    if not ct:
        return

    perm, _ = Permission.objects.get_or_create(
        content_type=ct,
        codename="view_dashboard_balance_negocio",
        defaults={
            "name": "Puede ver balance ¿Cómo va mi negocio? en dashboard",
        },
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
        ("inventory", "0114_grupo_usar_en_facturacion"),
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
                    (
                        "view_dashboard_balance_negocio",
                        "Puede ver balance ¿Cómo va mi negocio? en dashboard",
                    ),
                ],
                "verbose_name": "producto",
                "verbose_name_plural": "productos",
            },
        ),
        migrations.RunPython(
            configurar_permiso_balance_negocio,
            noop_reverse,
        ),
    ]
