import uuid

from django.db import migrations, models
import django.core.validators
import django.db.models.deletion


def seed_columnas_destino(apps, schema_editor):
    from django.db.utils import ProgrammingError

    from ewoa.contabilidad.data.dian_exogena_columna_destino_seed import (
        COLUMNAS_DESTINO_POR_FORMATO,
    )

    db_alias = schema_editor.connection.alias
    connection = schema_editor.connection

    def tabla_existe(nombre: str) -> bool:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.tables
                    WHERE table_schema = CURRENT_SCHEMA()
                      AND table_name = %s
                )
                """,
                [nombre],
            )
            return bool(cursor.fetchone()[0])

    # Empresas sin módulo exógena (0018): omitir seed; datos vía sync admin.
    if not tabla_existe("ctp_dian_exogena_formato"):
        return
    if not tabla_existe("ctp_dian_exogena_columna_destino"):
        return

    Formato = apps.get_model("contabilidad", "DianExogenaFormato")
    Columna = apps.get_model("contabilidad", "DianExogenaColumnaDestino")

    try:
        for codigo_formato, filas in COLUMNAS_DESTINO_POR_FORMATO.items():
            formato = (
                Formato.objects.using(db_alias)
                .filter(formato=codigo_formato)
                .first()
            )
            if not formato:
                continue
            for orden, (columna_excel, descripcion) in enumerate(filas, start=1):
                Columna.objects.using(db_alias).get_or_create(
                    formato_id=formato.id,
                    identificador=orden,
                    defaults={
                        "uuid": uuid.uuid4(),
                        "columna_excel": str(columna_excel).strip().upper(),
                        "descripcion": descripcion,
                        "activo": True,
                        "orden": orden,
                    },
                )
    except ProgrammingError:
        return


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0026_tmp_dian_exogena_formato_1647"),
    ]

    operations = [
        migrations.CreateModel(
            name="DianExogenaColumnaDestino",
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
                    "uuid",
                    models.UUIDField(
                        db_index=True,
                        default=uuid.uuid4,
                        editable=False,
                        unique=True,
                    ),
                ),
                (
                    "identificador",
                    models.PositiveSmallIntegerField(
                        validators=[django.core.validators.MinValueValidator(0)],
                        verbose_name="identificador columna destino",
                    ),
                ),
                (
                    "columna_excel",
                    models.CharField(max_length=3, verbose_name="columna Excel"),
                ),
                (
                    "descripcion",
                    models.CharField(
                        max_length=500,
                        verbose_name="descripción / texto de ayuda",
                    ),
                ),
                ("activo", models.BooleanField(default=True, verbose_name="activo")),
                (
                    "orden",
                    models.PositiveSmallIntegerField(default=0, verbose_name="orden"),
                ),
                (
                    "created_at",
                    models.DateTimeField(auto_now_add=True, verbose_name="creado en"),
                ),
                (
                    "updated_at",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado en"),
                ),
                (
                    "formato",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="columnas_destino",
                        to="contabilidad.dianexogenaformato",
                        verbose_name="formato",
                        db_constraint=False,
                    ),
                ),
            ],
            options={
                "verbose_name": "columna destino exógena",
                "verbose_name_plural": "columnas destino exógena",
                "db_table": "ctp_dian_exogena_columna_destino",
                "ordering": ["formato_id", "orden", "identificador"],
                "permissions": [
                    (
                        "dianexogenacolumnadestino_export",
                        "Exportar columnas destino exógena",
                    ),
                    (
                        "dianexogenacolumnadestino_print",
                        "Imprimir columnas destino exógena",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="dianexogenacolumnadestino",
            constraint=models.UniqueConstraint(
                fields=("formato", "identificador"),
                name="uq_ctp_dex_col_dest_formato_identificador",
            ),
        ),
        migrations.RunPython(seed_columnas_destino, migrations.RunPython.noop),
    ]
