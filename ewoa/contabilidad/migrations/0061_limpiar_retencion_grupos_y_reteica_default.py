"""Quita seed de retención por grupo y asigna ReteICA 236801 (FC/FV)."""

from django.db import migrations

NOMBRES_GRUPOS_SEED = ("Mercancía", "Servicio", "Materia prima")
CUENTA_RETEICA_DEFAULT = "236801"
TABLA_RETENCION_GRUPO = "inp_tipo_inventario_retencion_cuenta_contable"


def limpiar_retencion_grupos_y_asignar_reteica(apps, schema_editor):
    TipoInventarioRetencionCuentaContable = apps.get_model(
        "contabilidad", "TipoInventarioRetencionCuentaContable"
    )
    Grupo = apps.get_model("inventory", "Grupo")
    Subgrupo = apps.get_model("inventory", "Subgrupo")
    Producto = apps.get_model("inventory", "Producto")
    ConfigReteIcaEmpresa = apps.get_model("contabilidad", "ConfigReteIcaEmpresa")
    PlanDeCuentas = apps.get_model("contabilidad", "PlanDeCuentas")

    connection = schema_editor.connection
    db_alias = connection.alias
    tablas = set(connection.introspection.table_names())
    tiene_retencion_grupo = TABLA_RETENCION_GRUPO in tablas

    # 1) Quitar parametrización sembrada de retención por grupo (si la tabla existe).
    # En tenants viejos/parciales la tabla puede no existir aunque el modelo esté
    # en el grafo de migraciones; el collector de delete() fallaría igual.
    if tiene_retencion_grupo:
        TipoInventarioRetencionCuentaContable.objects.using(db_alias).all().delete()

    # 2) Borrar grupos del seed solo si no tienen productos ni subgrupos.
    grupo_table = Grupo._meta.db_table
    for nombre in NOMBRES_GRUPOS_SEED:
        for grupo in Grupo.objects.using(db_alias).filter(descripcion=nombre):
            if Producto.objects.using(db_alias).filter(grupo_id=grupo.pk).exists():
                continue
            if Subgrupo.objects.using(db_alias).filter(grupo_id=grupo.pk).exists():
                continue
            # SQL directo: evita Collector de Django que emite DELETE hacia
            # inp_tipo_inventario_retencion_cuenta_contable aunque no exista.
            with connection.cursor() as cursor:
                if tiene_retencion_grupo:
                    cursor.execute(
                        f'DELETE FROM "{TABLA_RETENCION_GRUPO}" WHERE grupo_id = %s',
                        [grupo.pk],
                    )
                cursor.execute(
                    f'DELETE FROM "{grupo_table}" WHERE id = %s',
                    [grupo.pk],
                )

    # 3) Default ReteICA empresa: 236801 en compras y ventas si faltan.
    config_table = ConfigReteIcaEmpresa._meta.db_table
    if config_table not in tablas:
        return

    cuenta = (
        PlanDeCuentas.objects.using(db_alias)
        .filter(cuenta_contable=CUENTA_RETEICA_DEFAULT)
        .first()
    )
    if cuenta is None:
        return

    for registro in ConfigReteIcaEmpresa.objects.using(db_alias).all():
        updates = {}
        if registro.cuenta_reteica_fc_id is None:
            updates["cuenta_reteica_fc_id"] = cuenta.pk
        if registro.cuenta_reteica_fv_id is None:
            updates["cuenta_reteica_fv_id"] = cuenta.pk
        if updates:
            ConfigReteIcaEmpresa.objects.using(db_alias).filter(pk=registro.pk).update(
                **updates
            )


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0060_tipoinventario_cuenta_descuentos"),
        ("inventory", "0086_quitar_gasto_pruebas_catalogo"),
    ]

    operations = [
        migrations.RunPython(
            limpiar_retencion_grupos_y_asignar_reteica,
            migrations.RunPython.noop,
        ),
    ]
