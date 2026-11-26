from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("importer", "0022_importar_saldos_contabilidad"),
    ]

    operations = [
        migrations.AlterField(
            model_name="importarsaldoscontabilidad",
            name="naturaleza",
            field=models.CharField(max_length=10),
        ),
    ]
