from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("cxc", "0011_cxcverificacionsaldoejecucion"),
    ]

    operations = [
        migrations.AddField(
            model_name="cxcverificacionsaldoejecucion",
            name="detalle_cantidad_total",
            field=models.PositiveIntegerField(
                blank=True,
                null=True,
                verbose_name="total de filas de detalle (si se truncó)",
            ),
        ),
        migrations.AddField(
            model_name="cxcverificacionsaldoejecucion",
            name="detalle_registros_truncados",
            field=models.BooleanField(
                default=False,
                help_text="Si True, detalle solo incluye las primeras filas; ver detalle_cantidad_total.",
                verbose_name="detalle persistido truncado",
            ),
        ),
    ]
