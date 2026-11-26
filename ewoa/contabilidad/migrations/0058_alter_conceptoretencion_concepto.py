# Generated manually for literal PDF titles (VA26).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0057_consolidar_clases_heredadas_param_contable"),
    ]

    operations = [
        migrations.AlterField(
            model_name="conceptoretencion",
            name="concepto",
            field=models.CharField(max_length=500, verbose_name="concepto"),
        ),
    ]
