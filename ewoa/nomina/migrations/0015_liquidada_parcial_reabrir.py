from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("nomina", "0014_nominanovedad"),
    ]

    operations = [
        migrations.AlterField(
            model_name="nominaencabezado",
            name="estado",
            field=models.CharField(
                choices=[
                    ("borrador", "Borrador"),
                    ("liquidada_parcial", "Liquidada parcial"),
                    ("liquidada", "Liquidada"),
                    ("enviada_dian", "Enviada DIAN"),
                ],
                db_index=True,
                default="borrador",
                max_length=20,
                verbose_name="estado",
            ),
        ),
        migrations.AlterField(
            model_name="nominadetalle",
            name="estado",
            field=models.CharField(
                choices=[
                    ("borrador", "Borrador"),
                    ("liquidada_parcial", "Liquidada parcial"),
                    ("liquidada", "Liquidada"),
                    ("enviada_dian", "Enviada DIAN"),
                ],
                db_index=True,
                default="borrador",
                max_length=20,
                verbose_name="estado",
            ),
        ),
        migrations.AlterModelOptions(
            name="nominaencabezado",
            options={
                "ordering": ["-fecha_fin", "-id"],
                "permissions": [
                    ("liquidar", "Puede liquidar nómina"),
                    ("reabrir", "Puede devolver nómina a borrador"),
                ],
                "verbose_name": "nómina encabezado",
                "verbose_name_plural": "nóminas encabezado",
            },
        ),
    ]
