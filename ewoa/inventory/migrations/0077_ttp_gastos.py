"""Catálogo de gastos (ttp_gastos) + categorías + seed HU-01."""

from django.db import migrations, models
import django.db.models.deletion

from ewoa.core.utils.validators import validar_codigo


CATEGORIAS = [
    ("ADM", "Administrativos"),
    ("OPE", "Operativos"),
    ("VEN", "Ventas"),
    ("FIN", "Financieros"),
    ("PER", "Personal"),
]

GASTOS = [
    ("G000001", "Arrendamiento", "ADM"),
    ("G000002", "Energía eléctrica", "ADM"),
    ("G000003", "Acueducto y alcantarillado", "ADM"),
    ("G000004", "Internet y telefonía", "ADM"),
    ("G000005", "Papelería y útiles de oficina", "ADM"),
    ("G000006", "Aseo y cafetería", "ADM"),
    ("G000007", "Elementos de aseo", "ADM"),
    ("G000008", "Mantenimiento de equipos", "OPE"),
    ("G000009", "Combustible", "OPE"),
    ("G000010", "Peajes y parqueaderos", "OPE"),
    ("G000011", "Mensajería y transporte de mercancía", "OPE"),
    ("G000012", "Viáticos y alojamiento", "OPE"),
    ("G000013", "Honorarios profesionales", "ADM"),
    ("G000014", "Publicidad y mercadeo", "VEN"),
    ("G000017", "Software y licencias", "ADM"),
    ("G000018", "Seguros generales", "ADM"),
    ("G000019", "Capacitación y formación", "PER"),
]


def seed_gastos(apps, schema_editor):
    db_alias = schema_editor.connection.alias
    CategoriaGasto = apps.get_model("inventory", "CategoriaGasto")
    Gasto = apps.get_model("inventory", "Gasto")

    cats = {}
    for codigo, nombre in CATEGORIAS:
        cat, _ = CategoriaGasto.objects.using(db_alias).get_or_create(
            codigo=codigo,
            defaults={"nombre": nombre, "activo": True},
        )
        cats[codigo] = cat

    for codigo, nombre, cat_cod in GASTOS:
        Gasto.objects.using(db_alias).get_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "categoria": cats.get(cat_cod),
                "activo": True,
            },
        )


def unseed_gastos(apps, schema_editor):
    db_alias = schema_editor.connection.alias
    Gasto = apps.get_model("inventory", "Gasto")
    CategoriaGasto = apps.get_model("inventory", "CategoriaGasto")
    Gasto.objects.using(db_alias).filter(
        codigo__in=[c for c, _, _ in GASTOS]
    ).delete()
    CategoriaGasto.objects.using(db_alias).filter(
        codigo__in=[c for c, _ in CATEGORIAS]
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0076_merge_20260714_1029"),
    ]

    operations = [
        migrations.CreateModel(
            name="CategoriaGasto",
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
                    "activo",
                    models.BooleanField(
                        blank=False, default=True, null=False, verbose_name="activo"
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "codigo",
                    models.SlugField(
                        max_length=50,
                        unique=True,
                        validators=[validar_codigo],
                        verbose_name="código",
                    ),
                ),
                (
                    "nombre",
                    models.CharField(max_length=250, unique=True, verbose_name="nombre"),
                ),
            ],
            options={
                "verbose_name": "categoría de gasto",
                "verbose_name_plural": "categorías de gasto",
                "db_table": "ttp_gastos_categoria",
                "ordering": ["nombre"],
            },
        ),
        migrations.CreateModel(
            name="Gasto",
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
                    "activo",
                    models.BooleanField(
                        blank=False, default=True, null=False, verbose_name="activo"
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "codigo",
                    models.SlugField(
                        max_length=50,
                        unique=True,
                        validators=[validar_codigo],
                        verbose_name="código",
                    ),
                ),
                (
                    "nombre",
                    models.CharField(max_length=250, unique=True, verbose_name="nombre"),
                ),
                (
                    "categoria",
                    models.ForeignKey(
                        blank=True,
                        db_index=True,
                        null=True,
                        on_delete=django.db.models.deletion.RESTRICT,
                        related_name="gastos",
                        to="inventory.categoriagasto",
                        verbose_name="categoría",
                    ),
                ),
            ],
            options={
                "verbose_name": "gasto",
                "verbose_name_plural": "gastos",
                "db_table": "ttp_gastos",
                "ordering": ["nombre"],
            },
        ),
        migrations.AddIndex(
            model_name="categoriagasto",
            index=models.Index(fields=["nombre"], name="ttp_gastos__nombre_cat_idx"),
        ),
        migrations.AddIndex(
            model_name="categoriagasto",
            index=models.Index(fields=["activo"], name="ttp_gastos__activo_cat_idx"),
        ),
        migrations.AddIndex(
            model_name="gasto",
            index=models.Index(fields=["nombre"], name="ttp_gastos__nombre_idx"),
        ),
        migrations.AddIndex(
            model_name="gasto",
            index=models.Index(fields=["activo"], name="ttp_gastos__activo_idx"),
        ),
        migrations.AddIndex(
            model_name="gasto",
            index=models.Index(fields=["codigo"], name="ttp_gastos__codigo_idx"),
        ),
        migrations.RunPython(seed_gastos, unseed_gastos),
    ]
