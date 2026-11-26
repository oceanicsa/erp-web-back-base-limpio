# UVT: fecha → anio + catálogo ConceptoRetencion (réplica admin).

import logging

from django.db import migrations, models
from django.core.validators import MaxValueValidator, MinValueValidator

logger = logging.getLogger(__name__)


def fecha_a_anio(apps, schema_editor):
    Uvt = apps.get_model("contabilidad", "Uvt")
    db = schema_editor.connection.alias
    por_anio = {}
    descartadas = []
    for row in Uvt.objects.using(db).order_by("fecha").iterator():
        anio = row.fecha.year
        previa = por_anio.get(anio)
        if previa is not None:
            descartadas.append(
                {
                    "id": previa.id,
                    "fecha": str(previa.fecha),
                    "valor": str(previa.valor),
                    "anio": anio,
                    "conservada_id": None,
                }
            )
        por_anio[anio] = row
    for item in descartadas:
        item["conservada_id"] = por_anio[item["anio"]].id
    if descartadas:
        logger.warning(
            "UVT fecha→anio (db=%s): se eliminan %s fila(s) duplicadas por año "
            "(se conserva la de mayor fecha): %s",
            db,
            len(descartadas),
            descartadas,
        )
    ids_keep = {r.id for r in por_anio.values()}
    Uvt.objects.using(db).exclude(id__in=ids_keep).delete()
    for anio, row in por_anio.items():
        Uvt.objects.using(db).filter(pk=row.pk).update(anio=anio)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0043_merge_gastos_af_depreciacion"),
    ]

    operations = [
        migrations.AddField(
            model_name="uvt",
            name="anio",
            field=models.PositiveSmallIntegerField(
                db_index=True,
                null=True,
                validators=[MinValueValidator(1990), MaxValueValidator(2100)],
                verbose_name="año",
            ),
        ),
        migrations.RunPython(fecha_a_anio, noop_reverse),
        migrations.RemoveField(model_name="uvt", name="fecha"),
        migrations.AlterField(
            model_name="uvt",
            name="anio",
            field=models.PositiveSmallIntegerField(
                db_index=True,
                unique=True,
                validators=[MinValueValidator(1990), MaxValueValidator(2100)],
                verbose_name="año",
            ),
        ),
        migrations.AlterModelOptions(
            name="uvt",
            options={
                "ordering": ["-anio"],
                "permissions": [
                    ("uvt_export", "Exportar UVT"),
                    ("uvt_print", "Imprimir UVT"),
                ],
                "verbose_name": "UVT",
                "verbose_name_plural": "UVTs",
            },
        ),
        migrations.CreateModel(
            name="ConceptoRetencion",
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
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("concepto", models.CharField(max_length=255, verbose_name="concepto")),
                (
                    "anio",
                    models.PositiveSmallIntegerField(
                        db_index=True,
                        validators=[
                            MinValueValidator(1990),
                            MaxValueValidator(2100),
                        ],
                        verbose_name="año vigencia",
                    ),
                ),
                (
                    "valor_base_uvt",
                    models.DecimalField(
                        decimal_places=6,
                        default=0,
                        max_digits=20,
                        validators=[MinValueValidator(0)],
                        verbose_name="valor base mínimo (UVT)",
                    ),
                ),
                (
                    "pct_declarante",
                    models.DecimalField(
                        decimal_places=4,
                        max_digits=8,
                        validators=[
                            MinValueValidator(0),
                            MaxValueValidator(100),
                        ],
                        verbose_name="% declarante",
                    ),
                ),
                (
                    "pct_no_declarante",
                    models.DecimalField(
                        decimal_places=4,
                        max_digits=8,
                        validators=[
                            MinValueValidator(0),
                            MaxValueValidator(100),
                        ],
                        verbose_name="% no declarante",
                    ),
                ),
            ],
            options={
                "verbose_name": "concepto de retención",
                "verbose_name_plural": "conceptos de retención",
                "db_table": "ttp_concepto_retencion",
                "ordering": ["-anio", "concepto"],
                "permissions": [
                    (
                        "conceptoretencion_export",
                        "Exportar conceptos de retención",
                    ),
                    (
                        "conceptoretencion_print",
                        "Imprimir conceptos de retención",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="conceptoretencion",
            constraint=models.UniqueConstraint(
                fields=("concepto", "anio"),
                name="uq_ttp_concepto_retencion_concepto_anio",
            ),
        ),
    ]
