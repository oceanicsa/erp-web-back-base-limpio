from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0014_parametrizaciondashboard"),
    ]

    operations = [
        migrations.AddField(
            model_name="parametrizaciondashboard",
            name="activo",
            field=models.BooleanField(default=True, verbose_name="activo"),
        ),
    ]
