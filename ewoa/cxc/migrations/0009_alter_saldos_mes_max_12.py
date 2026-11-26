from django.core import validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("cxc", "0008_merge_20260422_0830"),
    ]

    operations = [
        migrations.AlterField(
            model_name="saldocxc",
            name="mes",
            field=models.PositiveSmallIntegerField(
                validators=[validators.MinValueValidator(1), validators.MaxValueValidator(12)],
                verbose_name="mes",
            ),
        ),
        migrations.AlterField(
            model_name="saldoanticipotercero",
            name="mes",
            field=models.PositiveSmallIntegerField(
                validators=[validators.MinValueValidator(1), validators.MaxValueValidator(12)],
                verbose_name="mes",
            ),
        ),
    ]
