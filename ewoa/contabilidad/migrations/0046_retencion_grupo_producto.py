# Cambia parametrización de retenciones: tipo inventario -> grupo de producto

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0079_gasto_foto"),
        ("contabilidad", "0043_merge_gastos_af_depreciacion"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="tipoinventarioretencioncuentacontable",
            name="uq_inp_ti_ret_cuenta_ti_clase",
        ),
        migrations.RemoveField(
            model_name="tipoinventarioretencioncuentacontable",
            name="tipo_inventario",
        ),
        migrations.AddField(
            model_name="tipoinventarioretencioncuentacontable",
            name="grupo",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="retenciones_cuentas_contables",
                to="inventory.grupo",
                verbose_name="grupo de producto",
                null=True,
            ),
        ),
        migrations.RunSQL(
            sql="DELETE FROM inp_tipo_inventario_retencion_cuenta_contable;",
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.AlterField(
            model_name="tipoinventarioretencioncuentacontable",
            name="grupo",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="retenciones_cuentas_contables",
                to="inventory.grupo",
                verbose_name="grupo de producto",
            ),
        ),
        migrations.AddConstraint(
            model_name="tipoinventarioretencioncuentacontable",
            constraint=models.UniqueConstraint(
                fields=("grupo", "clase_documento"),
                name="uq_inp_ti_ret_cuenta_grupo_clase",
            ),
        ),
    ]
