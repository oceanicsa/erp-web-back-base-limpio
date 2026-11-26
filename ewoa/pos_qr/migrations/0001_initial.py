# Generated manually for pos_qr

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("core", "0013_denominacionesefectivo"),
        ("pos", "0026_alter_poskdsseccion_bodega"),
    ]

    operations = [
        migrations.CreateModel(
            name="QrTableToken",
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
                    "token",
                    models.CharField(
                        db_index=True,
                        max_length=64,
                        unique=True,
                        verbose_name="token",
                    ),
                ),
                (
                    "is_active",
                    models.BooleanField(default=True, verbose_name="activo"),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado"),
                ),
                (
                    "regenerated_at",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="regenerado"
                    ),
                ),
                (
                    "mesa",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="qr_token",
                        to="pos.posseccionmesa",
                        verbose_name="mesa",
                    ),
                ),
            ],
            options={
                "verbose_name": "token QR de mesa",
                "verbose_name_plural": "tokens QR de mesa",
                "db_table": "pos_qr_table_token",
            },
        ),
        migrations.CreateModel(
            name="QrTableTokenIndex",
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
                    "mesa_id",
                    models.PositiveBigIntegerField(
                        verbose_name="id mesa en BD tenant"
                    ),
                ),
                (
                    "token",
                    models.CharField(
                        db_index=True,
                        max_length=64,
                        unique=True,
                        verbose_name="token",
                    ),
                ),
                (
                    "is_active",
                    models.BooleanField(default=True, verbose_name="activo"),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado"),
                ),
                (
                    "regenerated_at",
                    models.DateTimeField(
                        blank=True, null=True, verbose_name="regenerado"
                    ),
                ),
                (
                    "empresa",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="qr_table_token_indices",
                        to="core.suscriptorempresa",
                        verbose_name="empresa",
                    ),
                ),
            ],
            options={
                "verbose_name": "índice token QR",
                "verbose_name_plural": "índices token QR",
                "db_table": "pos_qr_table_token_index",
            },
        ),
        migrations.AddIndex(
            model_name="qrtabletoken",
            index=models.Index(
                fields=["is_active"], name="pos_qr_tabl_is_acti_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="qrtabletokenindex",
            index=models.Index(
                fields=["is_active"], name="pos_qr_tabl_is_acti_2_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="qrtabletokenindex",
            constraint=models.UniqueConstraint(
                fields=("empresa", "mesa_id"),
                name="pos_qr_token_index_empresa_mesa_unique",
            ),
        ),
    ]
