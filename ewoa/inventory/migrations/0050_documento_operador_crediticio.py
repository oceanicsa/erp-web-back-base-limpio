# Generated manually

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("common", "0008_vendedores_password"),
        ("inventory", "0049_tipodocumento_cab_req_operador_crediticio"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="operador_crediticio",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="documentos_operador_crediticio",
                to="common.tercero",
                verbose_name="operador crediticio",
            ),
        ),
    ]
