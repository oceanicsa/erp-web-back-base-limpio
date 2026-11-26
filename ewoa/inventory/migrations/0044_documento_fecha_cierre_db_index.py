from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0043_merge_20260331_0752"),
        ("inventory", "0042_merge_20260409_1437"),
    ]

    operations = [
        migrations.AlterField(
            model_name="documento",
            name="fecha_cierre",
            field=models.DateField(blank=True, db_index=True, null=True),
        ),
    ]
