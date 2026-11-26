# Generated manually — AF: IVA tarifa, foto, vínculo depreciación→maestro

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0076_merge_20260714_1029"),
        ("contabilidad", "0039_remove_tipo_activo_fijo_orden_cuentas"),
    ]

    operations = [
        migrations.AddField(
            model_name="activofijo",
            name="foto",
            field=models.TextField(
                blank=True, max_length=3145728, null=True, verbose_name="foto"
            ),
        ),
        migrations.AlterModelOptions(
            name="activofijo",
            options={
                "ordering": ["descripcion", "id"],
                "permissions": [
                    ("activo_fijo_export", "Exportar activos fijos"),
                    ("activo_fijo_print", "Imprimir activos fijos"),
                ],
                "verbose_name": "activo fijo",
                "verbose_name_plural": "activos fijos",
            },
        ),
        migrations.AlterModelOptions(
            name="regladepreciacionactivofijo",
            options={
                "ordering": ["descripcion", "id"],
                "permissions": [
                    ("regladepreciacionactivofijo_export", "Exportar tipos de activo"),
                    ("regladepreciacionactivofijo_print", "Imprimir tipos de activo"),
                ],
                "verbose_name": "tipo de activo fijo",
                "verbose_name_plural": "tipos de activo fijo",
            },
        ),
        migrations.AddField(
            model_name="activofijodocumento",
            name="impuesto_iva",
            field=models.ForeignKey(
                blank=True,
                db_index=True,
                null=True,
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="activos_fijos_documento",
                to="inventory.diantarifaiva",
                verbose_name="tarifa IVA",
            ),
        ),
        migrations.AddField(
            model_name="activofijodepreciacion",
            name="activo_fijo",
            field=models.OneToOneField(
                blank=True,
                db_index=True,
                help_text=(
                    "Maestro operativo. Un activo solo puede tener una configuración "
                    "de depreciación vigente."
                ),
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="config_depreciacion",
                to="contabilidad.activofijo",
                verbose_name="activo fijo",
            ),
        ),
        migrations.AddConstraint(
            model_name="activofijodepreciacion",
            constraint=models.UniqueConstraint(
                condition=models.Q(activo_fijo__isnull=False),
                fields=("activo_fijo",),
                name="uniq_activo_fijo_depreciacion_maestro",
            ),
        ),
    ]
