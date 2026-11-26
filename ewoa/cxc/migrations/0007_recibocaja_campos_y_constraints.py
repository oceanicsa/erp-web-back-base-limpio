from decimal import Decimal

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("cxc", "0006_recibofacturapagada_documento_fk"),
    ]

    operations = [
        migrations.RenameField(
            model_name="recibocaja",
            old_name="numero",
            new_name="numero_recibo",
        ),
        migrations.AddField(
            model_name="recibocaja",
            name="tipo_documento_recibo",
            field=models.CharField(
                choices=[
                    ("recibo", "recibo"),
                    ("nota_credito", "nota crédito"),
                    ("nota_debito", "nota débito"),
                ],
                default="recibo",
                max_length=20,
                verbose_name="tipo documento recibo",
            ),
        ),
        migrations.AddField(
            model_name="recibocaja",
            name="ajuste_al_peso",
            field=models.DecimalField(
                decimal_places=6,
                default=Decimal("0"),
                max_digits=20,
                validators=[django.core.validators.MinValueValidator(Decimal("0"))],
                verbose_name="ajuste al peso",
            ),
        ),
        migrations.AlterField(
            model_name="recibocaja",
            name="tercero",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="cxc_recibos_caja",
                to="common.tercero",
                verbose_name="tercero",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="recibocaja",
            name="cxc_uq_recibo_bodega_numero",
        ),
        migrations.AddConstraint(
            model_name="recibocaja",
            constraint=models.UniqueConstraint(
                fields=("bodega", "tipo_documento_recibo", "numero_recibo"),
                name="cxc_uq_recibo_bodega_tipo_numero",
            ),
        ),
        migrations.AddConstraint(
            model_name="recibocuentabancaria",
            constraint=models.UniqueConstraint(
                fields=("recibo_caja", "cuenta_bancaria_caja"),
                name="cxc_uq_recibo_cuenta_bancaria",
            ),
        ),
    ]
