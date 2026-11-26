"""PROTECT trazabilidad periodo al borrar ejecución."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0131_facturacion_masiva"),
    ]

    operations = [
        migrations.AlterField(
            model_name="facturacionmasivaperiodofacturado",
            name="ejecucion",
            field=models.ForeignKey(
                on_delete=models.deletion.PROTECT,
                related_name="periodos_facturados",
                to="inventory.facturacionmasivaejecucion",
            ),
        ),
    ]
