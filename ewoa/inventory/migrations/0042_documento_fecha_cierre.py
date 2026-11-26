from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0041_merge_20260327_documentoauditoria"),
    ]

    operations = [
        migrations.AddField(
            model_name="documento",
            name="fecha_cierre",
            field=models.DateField(blank=True, null=True),
        ),
    ]
