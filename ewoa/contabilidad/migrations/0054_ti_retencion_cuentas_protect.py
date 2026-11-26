# Generated manually for PR review: PROTECT on retention account FKs.

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0053_documentoctitem_regla_motor"),
    ]

    operations = [
        migrations.AlterField(
            model_name="tipoinventarioretencioncuentacontable",
            name="cuenta_retefuente_declarante",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="ti_ret_rf_decl",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta retefuente declarante",
            ),
        ),
        migrations.AlterField(
            model_name="tipoinventarioretencioncuentacontable",
            name="cuenta_retefuente_no_declarante",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="ti_ret_rf_no_decl",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta retefuente no declarante",
            ),
        ),
        migrations.AlterField(
            model_name="tipoinventarioretencioncuentacontable",
            name="cuenta_reteica_declarante",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="ti_ret_ri_decl",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta reteica declarante",
            ),
        ),
        migrations.AlterField(
            model_name="tipoinventarioretencioncuentacontable",
            name="cuenta_reteica_no_declarante",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="ti_ret_ri_no_decl",
                to="contabilidad.plandecuentas",
                verbose_name="cuenta reteica no declarante",
            ),
        ),
    ]
