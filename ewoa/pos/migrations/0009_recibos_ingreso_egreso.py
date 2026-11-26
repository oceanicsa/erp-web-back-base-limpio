# Generated manually for POS recibos ingreso/egreso

import decimal

import django.db.models.deletion
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("common", "0008_vendedores_password"),
        ("inventory", "0041_merge_20260327_documentoauditoria"),
        ("pos", "0008_poskdsitemeliminado"),
    ]

    operations = [
        migrations.CreateModel(
            name="PosConsecutivoReciboIngreso",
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
                    "consecutivo",
                    models.IntegerField(
                        default=0,
                        validators=[MinValueValidator(0)],
                        verbose_name="consecutivo",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="creado en")),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
                (
                    "bodega",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pos_consecutivo_recibo_ingreso",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
            ],
            options={
                "verbose_name": "consecutivo recibo ingreso POS",
                "verbose_name_plural": "consecutivos recibo ingreso POS",
                "db_table": "pos_consecutivo_recibo_ingreso",
                "ordering": ("bodega_id",),
            },
        ),
        migrations.CreateModel(
            name="PosConsecutivoReciboEgreso",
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
                    "consecutivo",
                    models.IntegerField(
                        default=0,
                        validators=[MinValueValidator(0)],
                        verbose_name="consecutivo",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="creado en")),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
                (
                    "bodega",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="pos_consecutivo_recibo_egreso",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
            ],
            options={
                "verbose_name": "consecutivo recibo egreso POS",
                "verbose_name_plural": "consecutivos recibo egreso POS",
                "db_table": "pos_consecutivo_recibo_egreso",
                "ordering": ("bodega_id",),
            },
        ),
        migrations.CreateModel(
            name="PosReciboIngreso",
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
                    "numero",
                    models.PositiveIntegerField(
                        validators=[MinValueValidator(1)],
                        verbose_name="número",
                    ),
                ),
                ("fecha", models.DateField(verbose_name="fecha")),
                ("anulado", models.BooleanField(default=False, verbose_name="anulado")),
                (
                    "valor",
                    models.DecimalField(
                        decimal_places=4,
                        default=decimal.Decimal("0"),
                        max_digits=20,
                        validators=[MinValueValidator(decimal.Decimal("0"))],
                        verbose_name="valor",
                    ),
                ),
                (
                    "observaciones",
                    models.TextField(blank=True, default="", verbose_name="observaciones"),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="creado en")),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
                (
                    "bodega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboingreso_set",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
                (
                    "forma_de_pago",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboingreso_set",
                        to="inventory.formadepago",
                        verbose_name="forma de pago",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboingreso_set",
                        to="common.tercero",
                        verbose_name="tercero",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboingreso_set",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
                (
                    "vendedor",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboingreso_set",
                        to="common.vendedores",
                        verbose_name="vendedor",
                    ),
                ),
            ],
            options={
                "verbose_name": "recibo ingreso POS",
                "verbose_name_plural": "recibos ingreso POS",
                "db_table": "pos_recibo_ingreso",
                "ordering": ("-fecha", "-numero"),
            },
        ),
        migrations.CreateModel(
            name="PosReciboEgreso",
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
                    "numero",
                    models.PositiveIntegerField(
                        validators=[MinValueValidator(1)],
                        verbose_name="número",
                    ),
                ),
                ("fecha", models.DateField(verbose_name="fecha")),
                ("anulado", models.BooleanField(default=False, verbose_name="anulado")),
                (
                    "valor",
                    models.DecimalField(
                        decimal_places=4,
                        default=decimal.Decimal("0"),
                        max_digits=20,
                        validators=[MinValueValidator(decimal.Decimal("0"))],
                        verbose_name="valor",
                    ),
                ),
                (
                    "observaciones",
                    models.TextField(blank=True, default="", verbose_name="observaciones"),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="creado en")),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
                (
                    "bodega",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboegreso_set",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
                (
                    "forma_de_pago",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboegreso_set",
                        to="inventory.formadepago",
                        verbose_name="forma de pago",
                    ),
                ),
                (
                    "tercero",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboegreso_set",
                        to="common.tercero",
                        verbose_name="tercero",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboegreso_set",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
                (
                    "vendedor",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="posreciboegreso_set",
                        to="common.vendedores",
                        verbose_name="vendedor",
                    ),
                ),
            ],
            options={
                "verbose_name": "recibo egreso POS",
                "verbose_name_plural": "recibos egreso POS",
                "db_table": "pos_recibo_egreso",
                "ordering": ("-fecha", "-numero"),
            },
        ),
        migrations.AddConstraint(
            model_name="posreciboingreso",
            constraint=models.UniqueConstraint(
                fields=("bodega", "numero"),
                name="pos_recibo_ingreso_bodega_numero_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="posreciboegreso",
            constraint=models.UniqueConstraint(
                fields=("bodega", "numero"),
                name="pos_recibo_egreso_bodega_numero_uniq",
            ),
        ),
    ]
