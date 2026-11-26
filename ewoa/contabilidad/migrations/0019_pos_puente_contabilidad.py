import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0018_cuentabancariacajacuentacontable"),
        ("contabilidad", "0018_remove_tipocomprobante_idx_ctp_tipo_comp_tipo_doc"),
        ("pos", "0031_posrecibo_estado_interfaz_contabilidad"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipocomprobante",
            name="pos_recibo_egreso",
            field=models.BooleanField(
                default=False, verbose_name="POS recibo de egreso"
            ),
        ),
        migrations.AddField(
            model_name="tipocomprobante",
            name="pos_recibo_ingreso",
            field=models.BooleanField(
                default=False, verbose_name="POS recibo de ingreso"
            ),
        ),
        migrations.AddField(
            model_name="documentoct",
            name="pos_recibo_egreso_origen",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="documentos_ct_origen",
                to="pos.posreciboegreso",
                verbose_name="recibo egreso POS origen",
            ),
        ),
        migrations.AddField(
            model_name="documentoct",
            name="pos_recibo_ingreso_origen",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="documentos_ct_origen",
                to="pos.posreciboingreso",
                verbose_name="recibo ingreso POS origen",
            ),
        ),
        migrations.CreateModel(
            name="PosReciboCuentaContable",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "tipo_recibo",
                    models.SmallIntegerField(
                        choices=[(1, "Ingreso"), (2, "Egreso")],
                        verbose_name="tipo de recibo",
                    ),
                ),
                (
                    "cuenta_contable",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pos_recibos_cuenta",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable",
                    ),
                ),
            ],
            options={
                "verbose_name": "POS recibo cuenta contable",
                "verbose_name_plural": "POS recibos cuentas contables",
                "db_table": "ttp_pos_recibo_cuenta_contable",
                "ordering": ["tipo_recibo"],
            },
        ),
        migrations.AddConstraint(
            model_name="posrecibocuentacontable",
            constraint=models.UniqueConstraint(
                fields=("tipo_recibo",),
                name="uq_ttp_pos_recibo_cuenta_tipo",
            ),
        ),
    ]
