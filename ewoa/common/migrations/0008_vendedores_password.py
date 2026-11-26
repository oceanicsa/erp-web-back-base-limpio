from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0007_merge_0004_0006"),
    ]

    operations = [
        migrations.AddField(
            model_name="vendedores",
            name="password",
            field=models.TextField(
                blank=True,
                help_text="Almacenar siempre como hash (make_password); no en texto plano.",
                null=True,
                verbose_name="contraseña (hash)",
            ),
        ),
    ]
