"""
Actualiza cuenta 417501 a Mayor y cuentas de detalle de clases 4, 5, 6 y 7
para que requieran NIT y centro de costo.
"""

from django.db import migrations

CUENTAS_CON_HIJAS_A_MAYOR = [
    "417501",  # Devolución en ventas (tiene 41750101, etc.)
    "413501",  # Ventas
    "613501",  # Costo mcia no fab.empresa
    "720542",  # Primas extralegales
    "720545",  # Auxilios
    "720595",  # Otros
]


def actualizar_cuentas_puc(apps, schema_editor):
    PlanDeCuentas = apps.get_model("contabilidad", "PlanDeCuentas")
    connection = schema_editor.connection
    db_alias = connection.alias
    tablas = set(connection.introspection.table_names())

    if PlanDeCuentas._meta.db_table not in tablas:
        return

    # 1. Cuentas con subcuentas deben ser de tipo Mayor ('M') y no requieren NIT ni CC
    for codigo in CUENTAS_CON_HIJAS_A_MAYOR:
        cuenta = (
            PlanDeCuentas.objects.using(db_alias)
            .filter(cuenta_contable=codigo)
            .first()
        )
        if cuenta:
            # Solo actualizar a Mayor si tiene subcuentas asociadas
            tiene_hijas = PlanDeCuentas.objects.using(db_alias).filter(cuenta_padre_id=cuenta.pk).exists()
            if tiene_hijas or cuenta.tipo_cuenta == "D":
                PlanDeCuentas.objects.using(db_alias).filter(pk=cuenta.pk).update(
                    tipo_cuenta="M",
                    requiere_nit=False,
                    requiere_centro_costo=False,
                )

    # También cualquier otra cuenta que tenga subcuentas y esté como Detalle
    cuentas_padre_ids = (
        PlanDeCuentas.objects.using(db_alias)
        .filter(cuenta_padre__isnull=False)
        .values_list("cuenta_padre_id", flat=True)
        .distinct()
    )
    PlanDeCuentas.objects.using(db_alias).filter(
        id__in=cuentas_padre_ids,
        tipo_cuenta="D",
    ).update(
        tipo_cuenta="M",
        requiere_nit=False,
        requiere_centro_costo=False,
    )

    # 2. Todas las cuentas de detalle de las clases 4, 5, 6 y 7 deben exigir NIT y CC
    for clase in ("4", "5", "6", "7"):
        PlanDeCuentas.objects.using(db_alias).filter(
            cuenta_contable__startswith=clase,
            tipo_cuenta="D",
        ).update(
            requiere_nit=True,
            requiere_centro_costo=True,
        )


def revertir_actualizacion(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0062_indicadores_proyeccion_impuesto_cuenta"),
    ]

    operations = [
        migrations.RunPython(
            actualizar_cuentas_puc,
            reverse_code=revertir_actualizacion,
        ),
    ]
