from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("informes_personalizables", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="estructurainforme",
            name="filtros_habilitados",
            field=models.JSONField(default=list, verbose_name="filtros habilitados"),
        ),
    ]
