# Generated manually for split devoluciones / descuentos

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0059_alter_conceptoretencion_concepto_1000"),
    ]

    operations = [
        migrations.AlterField(
            model_name="tipoinventariocuentacontable",
            name="cuenta_contable_devoluciones_descuentos",
            field=models.ForeignKey(
                blank=True,
                help_text=(
                    "Cuenta puente para Notas Crédito de venta (devoluciones): el "
                    "ingreso (proceso/ventas) nunca se asienta directo en NC."
                ),
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="tipos_inventario_cuenta_devoluciones_descuentos",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable devoluciones",
            ),
        ),
        migrations.AddField(
            model_name="tipoinventariocuentacontable",
            name="cuenta_contable_descuentos",
            field=models.ForeignKey(
                blank=True,
                help_text=(
                    "Cuenta puente para Notas Débito de venta (descuentos). "
                    "Parametrización individual; no se siembra en BD en blanco. "
                    "Si está vacía, la ND usa la cuenta de devoluciones por "
                    "compatibilidad."
                ),
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="tipos_inventario_cuenta_descuentos",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta contable descuentos",
            ),
        ),
    ]
