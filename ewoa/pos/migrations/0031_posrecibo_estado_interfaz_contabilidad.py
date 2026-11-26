from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0030_rename_pos_moneder_bodega__a8f3c2_idx_pos_moneder_bodega__617512_idx_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="posreciboingreso",
            name="estado_interfaz_contabilidad",
            field=models.PositiveSmallIntegerField(
                choices=[
                    (0, "Sin interfazar"),
                    (1, "Interfazado"),
                    (2, "Pendiente contabilidad"),
                    (5, "En proceso interfaz"),
                ],
                default=0,
                verbose_name="estado interfaz contabilidad",
            ),
        ),
        migrations.AddField(
            model_name="posreciboegreso",
            name="estado_interfaz_contabilidad",
            field=models.PositiveSmallIntegerField(
                choices=[
                    (0, "Sin interfazar"),
                    (1, "Interfazado"),
                    (2, "Pendiente contabilidad"),
                    (5, "En proceso interfaz"),
                ],
                default=0,
                verbose_name="estado interfaz contabilidad",
            ),
        ),
    ]
