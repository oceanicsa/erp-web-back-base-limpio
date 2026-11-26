from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0039_merge_20260326_1001"),
    ]

    operations = [
        migrations.AddField(
            model_name="documentokds",
            name="hora_completada",
            field=models.DateTimeField(
                blank=True, null=True, verbose_name="hora completada"
            ),
        ),
    ]
