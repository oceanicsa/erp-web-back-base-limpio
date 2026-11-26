# Generated manually — títulos literales VA26 (relación laboral).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0058_alter_conceptoretencion_concepto"),
    ]

    operations = [
        migrations.AlterField(
            model_name="conceptoretencion",
            name="concepto",
            field=models.CharField(max_length=1000, verbose_name="concepto"),
        ),
    ]
