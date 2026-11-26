import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models
import django.core.validators


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("contabilidad", "0017_cuenta_base_retencion_cuenta_unica"),
    ]

    operations = [
        migrations.CreateModel(
            name="TmpSaldoContabilidadVerificacion",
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
                (
                    "identificador",
                    models.CharField(max_length=14, verbose_name="identificador"),
                ),
                (
                    "anio",
                    models.PositiveIntegerField(
                        validators=[
                            django.core.validators.MinValueValidator(2000),
                            django.core.validators.MaxValueValidator(2999),
                        ],
                        verbose_name="año",
                    ),
                ),
                (
                    "mes",
                    models.PositiveSmallIntegerField(
                        help_text="Mes 1-12 operativo; 13 = período de cierre contable.",
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(13),
                        ],
                        verbose_name="mes",
                    ),
                ),
                (
                    "saldo_anterior_sistema",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="saldo anterior sistema",
                    ),
                ),
                (
                    "total_debitos_sistema",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="total débitos sistema",
                    ),
                ),
                (
                    "total_creditos_sistema",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="total créditos sistema",
                    ),
                ),
                (
                    "saldo_anterior_calculado",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="saldo anterior calculado",
                    ),
                ),
                (
                    "total_debitos_calculado",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="total débitos calculado",
                    ),
                ),
                (
                    "total_creditos_calculado",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="total créditos calculado",
                    ),
                ),
                (
                    "saldo_anterior_ajuste",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="saldo anterior ajuste",
                    ),
                ),
                (
                    "total_debitos_ajuste",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="total débitos ajuste",
                    ),
                ),
                (
                    "total_creditos_ajuste",
                    models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        max_digits=21,
                        verbose_name="total créditos ajuste",
                    ),
                ),
                (
                    "created_at",
                    models.DateTimeField(
                        auto_now_add=True,
                        verbose_name="creado en",
                    ),
                ),
                (
                    "cuenta_contable",
                    models.ForeignKey(
                        db_column="cuenta_contable_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tmp_saldos_contabilidad_verificacion",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable",
                    ),
                ),
                (
                    "usuario",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="tmp_saldos_contabilidad_verificacion",
                        to=settings.AUTH_USER_MODEL,
                        verbose_name="usuario",
                    ),
                ),
            ],
            options={
                "verbose_name": "tmp saldo contabilidad verificación",
                "verbose_name_plural": "tmp saldos contabilidad verificación",
                "db_table": "tmp_saldo_contabilidad_verificacion",
                "ordering": ["-created_at"],
                "indexes": [
                    models.Index(
                        fields=["usuario"],
                        name="idx_tmp_sctb_ver_usuario",
                    ),
                    models.Index(
                        fields=["identificador"],
                        name="idx_tmp_sctb_ver_ident",
                    ),
                    models.Index(
                        fields=["anio"],
                        name="idx_tmp_sctb_ver_anio",
                    ),
                    models.Index(
                        fields=["mes"],
                        name="idx_tmp_sctb_ver_mes",
                    ),
                    models.Index(
                        fields=["cuenta_contable"],
                        name="idx_tmp_sctb_ver_cuenta",
                    ),
                ],
            },
        ),
    ]
