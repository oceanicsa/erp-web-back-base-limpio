"""Imagen opcional en catálogo de gastos (S3, igual que productos)."""

from django.db import migrations

import ewoa.users.fields


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0078_inm_documento_gasto"),
    ]

    operations = [
        migrations.AddField(
            model_name="gasto",
            name="foto",
            field=ewoa.users.fields.Base64Field(
                blank=True,
                help_text="Key S3 de la imagen del gasto (misma estrategia que productos).",
                null=True,
                verbose_name="foto",
            ),
        ),
    ]
