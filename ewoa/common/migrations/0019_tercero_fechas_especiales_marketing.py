from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0018_merge_20260728_0900"),
    ]

    operations = [
        migrations.AddField(
            model_name="tercero",
            name="fecha_nacimiento",
            field=models.DateField(
                blank=True, null=True, verbose_name="fecha de nacimiento"
            ),
        ),
        migrations.AddField(
            model_name="tercero",
            name="fecha_aniversario",
            field=models.DateField(
                blank=True, null=True, verbose_name="fecha de aniversario"
            ),
        ),
        migrations.AddField(
            model_name="terceroemail",
            name="acepta_marketing",
            field=models.BooleanField(
                default=False, verbose_name="acepta comunicaciones comerciales"
            ),
        ),
    ]
