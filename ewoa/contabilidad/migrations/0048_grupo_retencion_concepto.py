# Concepto de retención en parametrización por grupo de producto.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0047_merge_20260723_0932"),
    ]

    operations = [
        migrations.AddField(
            model_name="tipoinventarioretencioncuentacontable",
            name="concepto_retencion",
            field=models.ForeignKey(
                blank=True,
                help_text=(
                    "Catálogo admin (réplica). Las tarifas % se leen del concepto; "
                    "no son editables en esta parametrización."
                ),
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="parametrizaciones_grupo_producto",
                to="contabilidad.conceptoretencion",
                verbose_name="concepto de retención",
            ),
        ),
    ]
