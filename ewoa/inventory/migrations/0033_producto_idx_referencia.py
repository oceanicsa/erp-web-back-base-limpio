from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0032_merge_20260309_1816"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="producto",
            index=models.Index(fields=["referencia"], name="inv_prod_referencia_idx"),
        ),
    ]
