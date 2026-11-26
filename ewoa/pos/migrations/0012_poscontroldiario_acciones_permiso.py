# Permisos de acción explícitos (abrir / cerrar / reaperturar) y copia desde add/change legacy.

from django.db import migrations


def migrar_permisos_legacy_a_acciones(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("users", "User")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.filter(app_label="pos", model="poscontroldiario").first()
    if not ct:
        return

    def ensure(codename, name):
        perm, _ = Permission.objects.get_or_create(
            content_type=ct,
            codename=codename,
            defaults={"name": name},
        )
        return perm

    p_abrir = ensure(
        "abrir_dia_poscontroldiario",
        "Puede aperturar día operativo POS",
    )
    p_cerrar = ensure(
        "cerrar_dia_poscontroldiario",
        "Puede cerrar día operativo POS",
    )
    p_reap = ensure(
        "reaperturar_dia_poscontroldiario",
        "Puede reaperturar día operativo POS",
    )

    p_add = Permission.objects.filter(
        content_type=ct, codename="add_poscontroldiario"
    ).first()
    p_change = Permission.objects.filter(
        content_type=ct, codename="change_poscontroldiario"
    ).first()

    for group in Group.objects.all():
        codenames = set(group.permissions.values_list("codename", flat=True))
        if p_add and "add_poscontroldiario" in codenames:
            group.permissions.add(p_abrir, p_reap)
        if p_change and "change_poscontroldiario" in codenames:
            group.permissions.add(p_cerrar)

    for user in User.objects.all():
        codenames = set(user.user_permissions.values_list("codename", flat=True))
        if p_add and "add_poscontroldiario" in codenames:
            user.user_permissions.add(p_abrir, p_reap)
        if p_change and "change_poscontroldiario" in codenames:
            user.user_permissions.add(p_cerrar)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0011_merge_20260407_1021"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="poscontroldiario",
            options={
                "ordering": ["-fecha", "bodega_id"],
                "verbose_name": "control diario POS",
                "verbose_name_plural": "controles diarios POS",
                "permissions": [
                    (
                        "abrir_dia_poscontroldiario",
                        "Puede aperturar día operativo POS",
                    ),
                    (
                        "cerrar_dia_poscontroldiario",
                        "Puede cerrar día operativo POS",
                    ),
                    (
                        "reaperturar_dia_poscontroldiario",
                        "Puede reaperturar día operativo POS",
                    ),
                ],
            },
        ),
        migrations.RunPython(migrar_permisos_legacy_a_acciones, noop_reverse),
    ]
