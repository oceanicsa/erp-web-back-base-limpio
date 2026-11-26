# Permiso dedicado al cuadre de caja POS; se otorga a quien ya tenía consulta/proceso diario.

from django.db import migrations


def otorgar_cuadre_a_quienes_tenian_consulta_o_proceso(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("users", "User")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.filter(app_label="pos", model="poscontroldiario").first()
    if not ct:
        return

    p_cuadre, _ = Permission.objects.get_or_create(
        content_type=ct,
        codename="cuadre_caja_poscontroldiario",
        defaults={"name": "Puede consultar cuadre de caja POS"},
    )

    codenames_previos = {
        "view_poscontroldiario",
        "abrir_dia_poscontroldiario",
        "cerrar_dia_poscontroldiario",
        "reaperturar_dia_poscontroldiario",
    }

    def tiene_alguno(codes: set) -> bool:
        return bool(codenames_previos & codes)

    for group in Group.objects.all():
        codes = set(group.permissions.values_list("codename", flat=True))
        if tiene_alguno(codes):
            group.permissions.add(p_cuadre)

    for user in User.objects.all():
        codes = set(user.user_permissions.values_list("codename", flat=True))
        if tiene_alguno(codes):
            user.user_permissions.add(p_cuadre)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0015_merge_20260413_1721"),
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
                    (
                        "cuadre_caja_poscontroldiario",
                        "Puede consultar cuadre de caja POS",
                    ),
                ],
            },
        ),
        migrations.RunPython(
            otorgar_cuadre_a_quienes_tenian_consulta_o_proceso,
            noop_reverse,
        ),
    ]
