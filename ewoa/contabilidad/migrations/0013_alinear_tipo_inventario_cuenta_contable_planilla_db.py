import django.db.models.deletion
from django.db import migrations, models


def _completar_tarifas_iva_faltantes(apps, schema_editor):
    db_alias = schema_editor.connection.alias
    modelo = apps.get_model("contabilidad", "TipoInventarioTarifaIvaCuentaContable")
    tabla = modelo._meta.db_table
    if tabla not in schema_editor.connection.introspection.table_names():
        return

    qs = modelo.objects.using(db_alias)
    for registro in qs.filter(cuenta_contable_inventario__isnull=True):
        registro.cuenta_contable_inventario_id = registro.cuenta_contable_proceso_id
        registro.save(using=db_alias, update_fields=["cuenta_contable_inventario_id"])
    for registro in qs.filter(cuenta_contable_costo__isnull=True):
        registro.cuenta_contable_costo_id = registro.cuenta_contable_proceso_id
        registro.save(using=db_alias, update_fields=["cuenta_contable_costo_id"])


class Migration(migrations.Migration):
    dependencies = [
        (
            "contabilidad",
            "0012_tipoinventariotarifaivacuentacontable_cuentas_inv_costo",
        ),
    ]

    operations = [
        migrations.RenameField(
            model_name="tipoinventariotarifaivacuentacontable",
            old_name="cuenta_contable",
            new_name="cuenta_contable_iva",
        ),
        migrations.AlterField(
            model_name="tipoinventariocuentacontable",
            name="cuenta_contable_proceso",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="tipos_inventario_cuenta_proceso",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable proceso",
            ),
        ),
        migrations.AlterField(
            model_name="tipoinventariocuentacontable",
            name="tipo_inventario",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="cuentas_contables",
                to="inventory.tipodeinventario",
                verbose_name="tipo de inventario",
            ),
        ),
        migrations.AlterField(
            model_name="tipoinventariotarifaivacuentacontable",
            name="cuenta_contable_iva",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tipos_inventario_tarifa_iva",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable IVA",
            ),
        ),
        migrations.AlterField(
            model_name="tipoinventariotarifaivacuentacontable",
            name="cuenta_contable_proceso",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tipos_inventario_tarifa_iva_proceso",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable proceso",
            ),
        ),
        migrations.RunPython(
            _completar_tarifas_iva_faltantes,
            migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name="tipoinventariotarifaivacuentacontable",
            name="cuenta_contable_costo",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tipos_inventario_tarifa_iva_costo",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable costo",
            ),
        ),
        migrations.AlterField(
            model_name="tipoinventariotarifaivacuentacontable",
            name="cuenta_contable_inventario",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tipos_inventario_tarifa_iva_inventario",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable inventario",
            ),
        ),
        migrations.AlterField(
            model_name="tipoinventariotarifainccuentacontable",
            name="cuenta_contable",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="tipos_inventario_tarifa_inc",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable",
            ),
        ),
    ]
