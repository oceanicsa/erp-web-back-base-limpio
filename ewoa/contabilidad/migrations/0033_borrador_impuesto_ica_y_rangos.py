"""ICA actividades dinámicas y rangos PUC — migración 0033."""

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0032_borrador_impuesto_fase2"),
    ]

    operations = [
        migrations.CreateModel(
            name="BorradorImpuestoIcaActividad",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("orden", models.PositiveIntegerField(default=1, verbose_name="orden")),
                ("municipio", models.CharField(max_length=120, verbose_name="municipio")),
                (
                    "codigo_actividad",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=30,
                        verbose_name="código actividad",
                    ),
                ),
                (
                    "descripcion",
                    models.CharField(
                        blank=True,
                        default="",
                        max_length=200,
                        verbose_name="descripción",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="creado en")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="actualizado en")),
                (
                    "declaracion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="ica_actividades",
                        to="contabilidad.borradorimpuestodeclaracion",
                        verbose_name="declaración ICA",
                    ),
                ),
            ],
            options={
                "verbose_name": "actividad ICA borrador impuesto",
                "verbose_name_plural": "actividades ICA borrador impuesto",
                "db_table": "ctp_borrador_impuesto_ica_actividad",
                "ordering": ["declaracion_id", "orden", "id"],
            },
        ),
        migrations.AddField(
            model_name="borradorimpuestodeclaracionvalor",
            name="ica_actividad",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="valores",
                to="contabilidad.borradorimpuestoicaactividad",
                verbose_name="actividad ICA",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="borradorimpuestodeclaracionvalor",
            name="uq_ctp_borrador_imp_decl_valor_casilla",
        ),
        migrations.AddConstraint(
            model_name="borradorimpuestodeclaracionvalor",
            constraint=models.UniqueConstraint(
                condition=models.Q(("ica_actividad__isnull", True)),
                fields=("declaracion", "casilla"),
                name="uq_ctp_borrador_imp_valor_sin_actividad",
            ),
        ),
        migrations.AddConstraint(
            model_name="borradorimpuestodeclaracionvalor",
            constraint=models.UniqueConstraint(
                condition=models.Q(("ica_actividad__isnull", False)),
                fields=("declaracion", "casilla", "ica_actividad"),
                name="uq_ctp_borrador_imp_valor_con_actividad",
            ),
        ),
    ]
