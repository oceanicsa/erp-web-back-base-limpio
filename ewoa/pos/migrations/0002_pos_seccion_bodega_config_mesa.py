# Generated manually

from django.core.validators import MinValueValidator
from django.db import migrations, models
import django.db.models.deletion

import ewoa.core.utils.validators


class Migration(migrations.Migration):
    dependencies = [
        ("pos", "0001_kds_seccion_grupo_seccion"),
        ("inventory", "0033_producto_idx_referencia"),
        ("common", "0007_merge_0004_0006"),
    ]

    operations = [
        migrations.CreateModel(
            name="PosSeccionBodega",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                (
                    "descripcion",
                    models.CharField(
                        max_length=50,
                        validators=[ewoa.core.utils.validators.validar_descripcion],
                        verbose_name="descripción",
                    ),
                ),
                (
                    "ubicacion",
                    models.CharField(
                        blank=True,
                        max_length=50,
                        null=True,
                        verbose_name="ubicación",
                    ),
                ),
                (
                    "capacidad_mesas",
                    models.IntegerField(
                        default=0,
                        validators=[MinValueValidator(0)],
                        verbose_name="capacidad mesas",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "bodega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="secciones_pos_bodega",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
            ],
            options={
                "verbose_name": "sección bodega POS",
                "verbose_name_plural": "secciones bodega POS",
                "db_table": "pos_seccion_bodega",
                "ordering": ["descripcion"],
                "unique_together": (("bodega", "descripcion"),),
            },
        ),
        migrations.CreateModel(
            name="PosBodegaConfiguracion",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "bodega",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pos_bodega_configuracion",
                        unique=True,
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
                (
                    "tipo_de_documento",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="pos_bodega_configuraciones",
                        to="inventory.tipodocumento",
                        verbose_name="tipo de documento",
                    ),
                ),
                (
                    "vendedor",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="pos_bodega_configuraciones",
                        to="common.vendedores",
                        verbose_name="vendedor",
                    ),
                ),
                (
                    "grupo",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="pos_bodega_configuraciones",
                        to="inventory.grupo",
                        verbose_name="grupo",
                    ),
                ),
                (
                    "forma_de_pago",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="pos_bodega_configuraciones",
                        to="inventory.formadepago",
                        verbose_name="forma de pago",
                    ),
                ),
                (
                    "seccion_bodega",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="bodega_configuracion",
                        to="pos.posseccionbodega",
                        verbose_name="sección bodega",
                    ),
                ),
            ],
            options={
                "verbose_name": "bodega configuración POS",
                "verbose_name_plural": "bodegas configuración POS",
                "db_table": "pos_bodega_configuracion",
            },
        ),
        migrations.CreateModel(
            name="PosSeccionMesa",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                (
                    "descripcion",
                    models.CharField(
                        max_length=50,
                        validators=[ewoa.core.utils.validators.validar_descripcion],
                        verbose_name="descripción",
                    ),
                ),
                (
                    "capacidad",
                    models.IntegerField(
                        default=0,
                        validators=[MinValueValidator(0)],
                        verbose_name="capacidad",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "seccion_bodega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="secciones_mesa",
                        to="pos.posseccionbodega",
                        verbose_name="sección bodega",
                    ),
                ),
            ],
            options={
                "verbose_name": "sección mesa POS",
                "verbose_name_plural": "secciones mesa POS",
                "db_table": "pos_seccion_mesa",
                "ordering": ["descripcion"],
                "unique_together": (("seccion_bodega", "descripcion"),),
            },
        ),
        migrations.AddIndex(
            model_name="posseccionbodega",
            index=models.Index(
                fields=["bodega"],
                name="pos_seccion_bodega_bodega_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="posseccionbodega",
            index=models.Index(
                fields=["descripcion"],
                name="pos_seccion_bodega_descripcion_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="posseccionmesa",
            index=models.Index(
                fields=["seccion_bodega"],
                name="pos_seccion_mesa_seccion_bodega_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="posseccionmesa",
            index=models.Index(
                fields=["descripcion"],
                name="pos_seccion_mesa_descripcion_idx",
            ),
        ),
    ]

