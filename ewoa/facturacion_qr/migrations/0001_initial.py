# Generated manually for facturacion_qr

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("common", "0023_remove_parametrizaciondashboard_created_by_and_more"),
        ("core", "0021_delete_erppymewebhookindex"),
        ("inventory", "0109_rename_ttp_gastos__nombre_cat_idx_ttp_gastos__nombre_648963_idx_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="FacturacionQrConfig",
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
                    "modo",
                    models.CharField(
                        choices=[
                            ("desactivado", "Desactivado"),
                            ("catalogo", "Catálogo virtual"),
                            ("tienda", "Venta por tienda virtual"),
                        ],
                        default="desactivado",
                        max_length=20,
                        verbose_name="modo de publicación",
                    ),
                ),
                (
                    "todos_los_productos",
                    models.BooleanField(
                        default=True,
                        verbose_name="publicar todos los productos activos",
                    ),
                ),
                (
                    "campos_opcionales_formulario",
                    models.JSONField(
                        blank=True,
                        default=list,
                        verbose_name="campos opcionales del checkout",
                    ),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado"),
                ),
                (
                    "bodega",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="inventory.bodega",
                        verbose_name="bodega",
                    ),
                ),
                (
                    "domiciliario",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="common.domiciliario",
                        verbose_name="domiciliario por defecto",
                    ),
                ),
                (
                    "forma_pago",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="inventory.formadepago",
                        verbose_name="forma de pago al registrar venta",
                    ),
                ),
                (
                    "tipo_documento",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="inventory.tipodocumento",
                        verbose_name="tipo de documento venta",
                    ),
                ),
                (
                    "vendedor",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="common.vendedores",
                        verbose_name="vendedor",
                    ),
                ),
            ],
            options={
                "verbose_name": "configuración tienda virtual",
                "verbose_name_plural": "configuraciones tienda virtual",
                "db_table": "facturacion_qr_config",
            },
        ),
        migrations.CreateModel(
            name="FacturacionQrPublicToken",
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
            ],
            options={
                "verbose_name": "token público tienda virtual",
                "verbose_name_plural": "tokens públicos tienda virtual",
                "db_table": "facturacion_qr_public_token",
            },
        ),
        migrations.CreateModel(
            name="FacturacionQrPublicTokenIndex",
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
                    "empresa",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="facturacion_qr_public_token_index",
                        to="core.suscriptorempresa",
                        verbose_name="empresa",
                    ),
                ),
            ],
            options={
                "verbose_name": "índice token tienda virtual",
                "verbose_name_plural": "índices token tienda virtual",
                "db_table": "facturacion_qr_public_token_index",
            },
        ),
        migrations.CreateModel(
            name="FacturacionQrProductoPublicado",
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
                    "config",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="productos_publicados",
                        to="facturacion_qr.facturacionqrconfig",
                    ),
                ),
                (
                    "producto",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="+",
                        to="inventory.producto",
                    ),
                ),
            ],
            options={
                "verbose_name": "producto publicado tienda virtual",
                "verbose_name_plural": "productos publicados tienda virtual",
                "db_table": "facturacion_qr_producto_publicado",
            },
        ),
        migrations.AddIndex(
            model_name="facturacionqrpublictoken",
            index=models.Index(
                fields=["is_active"], name="facturacion_qr_pub_tok_active_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="facturacionqrpublictokenindex",
            index=models.Index(
                fields=["is_active"], name="facturacion_qr_idx_active_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="facturacionqrproductopublicado",
            constraint=models.UniqueConstraint(
                fields=("config", "producto"), name="facturacion_qr_prod_pub_unique"
            ),
        ),
    ]
