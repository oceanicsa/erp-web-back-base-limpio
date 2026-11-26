from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0035_print_bridge"),
    ]

    operations = [
        migrations.AlterField(
            model_name="printbridgeagente",
            name="bodega",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="print_bridge_agentes",
                to="inventory.bodega",
            ),
        ),
        migrations.AlterField(
            model_name="printbridgeenrollcode",
            name="bodega",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                to="inventory.bodega",
            ),
        ),
    ]
