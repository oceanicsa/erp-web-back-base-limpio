import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0031_merge_20261026_1536"),
        ("nomina", "0029_conceptos_nel_faclatam"),
    ]

    operations = [
        migrations.AddField(
            model_name="nominaelectronica",
            name="inc_folio",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="nomina_electronica_docs",
                to="core.incfolio",
                verbose_name="folio DIAN",
            ),
        ),
    ]
