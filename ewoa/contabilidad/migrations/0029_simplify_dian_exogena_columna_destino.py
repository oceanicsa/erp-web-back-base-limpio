"""Simplifica ctp_dian_exogena_columna_destino al spec (columna + descripcion)."""

from django.db import migrations, models

TABLA_COLUMNA = "ctp_dian_exogena_columna_destino"
TABLA_FORMATO = "ctp_dian_exogena_formato"
TABLA_CUENTA = "ctp_dian_exogena_cuenta_contable"
TABLA_CONCEPTO = "ctp_dian_exogena_concepto"
TABLA_TMP_NITS = "tmp_dian_exogena_nits"
TABLA_TMP_NITS_CUENTA = "tmp_dian_exogena_nits_cuentas"
CONSTRAINT_VIEJO = "uq_ctp_dex_col_dest_formato_identificador"
CONSTRAINT_NUEVO = "uq_ctp_dex_col_dest_formato_columna"
CONSTRAINT_TMP_VIEJO = "uq_tmp_dex_nits_only_ej"


def _tabla_existe(schema_editor, nombre: str) -> bool:
    with schema_editor.connection.cursor() as cursor:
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


def _columnas_tabla(schema_editor, nombre: str) -> set[str]:
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = CURRENT_SCHEMA()
              AND table_name = %s
            """,
            [nombre],
        )
        return {row[0] for row in cursor.fetchall()}


def _constraints_tabla(schema_editor, nombre: str) -> dict:
    with schema_editor.connection.cursor() as cursor:
        return schema_editor.connection.introspection.get_constraints(
            cursor,
            nombre,
        )


def _ensure_columna_destino_table(schema_editor) -> None:
    """Si 0027 quedó registrada sin CreateModel, crea la tabla con esquema previo."""
    if _tabla_existe(schema_editor, TABLA_COLUMNA):
        return
    if not _tabla_existe(schema_editor, TABLA_FORMATO):
        return

    quote = schema_editor.quote_name
    schema_editor.execute(
        f"""
        CREATE TABLE {quote(TABLA_COLUMNA)} (
            id BIGSERIAL PRIMARY KEY,
            uuid UUID NOT NULL UNIQUE,
            identificador SMALLINT NOT NULL CHECK (identificador >= 0),
            columna_excel VARCHAR(3) NOT NULL,
            descripcion VARCHAR(500) NOT NULL,
            activo BOOLEAN NOT NULL DEFAULT TRUE,
            orden SMALLINT NOT NULL DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            formato_id BIGINT NOT NULL
        )
        """
    )
    schema_editor.execute(
        f"""
        ALTER TABLE {quote(TABLA_COLUMNA)}
        ADD CONSTRAINT {quote(CONSTRAINT_VIEJO)}
        UNIQUE (formato_id, identificador)
        """
    )


def _uppercase_columna(apps, schema_editor):
    _ensure_columna_destino_table(schema_editor)
    if not _tabla_existe(schema_editor, TABLA_COLUMNA):
        return

    columnas = _columnas_tabla(schema_editor, TABLA_COLUMNA)
    if "columna_excel" not in columnas:
        return

    quote = schema_editor.quote_name
    schema_editor.execute(
        f"""
        UPDATE {quote(TABLA_COLUMNA)}
        SET columna_excel = UPPER(TRIM(columna_excel))
        WHERE columna_excel IS NOT NULL
          AND columna_excel <> UPPER(TRIM(columna_excel))
        """
    )


def _migrar_cuenta_identificador_a_columna(apps, schema_editor):
    if not _tabla_existe(schema_editor, TABLA_CUENTA):
        return
    if not _tabla_existe(schema_editor, TABLA_COLUMNA):
        return
    if not _tabla_existe(schema_editor, TABLA_CONCEPTO):
        return

    columnas_cuenta = _columnas_tabla(schema_editor, TABLA_CUENTA)
    if (
        "identificador_columna_destino" not in columnas_cuenta
        or "columna_destino" not in columnas_cuenta
    ):
        return

    columnas_col = _columnas_tabla(schema_editor, TABLA_COLUMNA)
    if "identificador" not in columnas_col:
        return

    Cuenta = apps.get_model("contabilidad", "DianExogenaCuentaContable")
    Columna = apps.get_model("contabilidad", "DianExogenaColumnaDestino")
    db = schema_editor.connection.alias

    for cuenta in Cuenta.objects.using(db).filter(
        identificador_columna_destino__isnull=False
    ).select_related("concepto"):
        formato_id = cuenta.concepto.formato_id
        id_val = cuenta.identificador_columna_destino
        if id_val == 0:
            col = (
                Columna.objects.using(db)
                .filter(formato_id=formato_id)
                .order_by("orden", "identificador")
                .first()
            )
        else:
            col = (
                Columna.objects.using(db)
                .filter(formato_id=formato_id, identificador=id_val)
                .first()
            )
        if col:
            cuenta.columna_destino = str(col.columna_excel).strip().upper()
            cuenta.save(update_fields=["columna_destino"], using=db)


def _migrar_tmp_identificador_a_columna(apps, schema_editor):
    if not _tabla_existe(schema_editor, TABLA_COLUMNA):
        return
    if not _tabla_existe(schema_editor, TABLA_CONCEPTO):
        return

    columnas_col = _columnas_tabla(schema_editor, TABLA_COLUMNA)
    if "identificador" not in columnas_col:
        return

    Columna = apps.get_model("contabilidad", "DianExogenaColumnaDestino")
    Concepto = apps.get_model("contabilidad", "DianExogenaConcepto")
    db = schema_editor.connection.alias

    mapa: dict[tuple[int, int], str] = {}
    for col in Columna.objects.using(db).order_by("id"):
        letra = str(col.columna_excel).strip().upper()
        mapa[(col.formato_id, int(col.identificador))] = letra

    primera_por_formato: dict[int, str] = {}
    for (formato_id, ident), letra in sorted(
        mapa.items(), key=lambda x: (x[0][0], x[0][1])
    ):
        primera_por_formato.setdefault(formato_id, letra)

    concepto_formato = {
        c.concepto: c.formato_id
        for c in Concepto.objects.using(db).only("concepto", "formato_id")
    }

    if _tabla_existe(schema_editor, TABLA_TMP_NITS):
        columnas_tmp = _columnas_tabla(schema_editor, TABLA_TMP_NITS)
        if "identificador_columna_destino" in columnas_tmp:
            TmpNits = apps.get_model("contabilidad", "TmpDianExogenaNits")
            for tmp in TmpNits.objects.using(db).all():
                formato_id = concepto_formato.get(tmp.concepto_dian)
                if not formato_id:
                    continue
                id_val = int(tmp.identificador_columna_destino or 0)
                letra = mapa.get((formato_id, id_val)) or primera_por_formato.get(
                    formato_id, ""
                )
                tmp.columna_destino = letra
                tmp.save(update_fields=["columna_destino"], using=db)

    if _tabla_existe(schema_editor, TABLA_TMP_NITS_CUENTA):
        columnas_tmp = _columnas_tabla(schema_editor, TABLA_TMP_NITS_CUENTA)
        if "identificador_columna_destino" in columnas_tmp:
            TmpNitsCuenta = apps.get_model("contabilidad", "TmpDianExogenaNitsCuenta")
            for tmp in TmpNitsCuenta.objects.using(db).all():
                formato_id = concepto_formato.get(tmp.concepto_dian)
                if not formato_id:
                    continue
                id_val = int(tmp.identificador_columna_destino or 0)
                letra = mapa.get((formato_id, id_val)) or primera_por_formato.get(
                    formato_id, ""
                )
                tmp.columna_destino = letra
                tmp.save(update_fields=["columna_destino"], using=db)


def _aplicar_esquema_columna_destino(apps, schema_editor):
    if not _tabla_existe(schema_editor, TABLA_COLUMNA):
        return

    quote = schema_editor.quote_name
    columnas = _columnas_tabla(schema_editor, TABLA_COLUMNA)

    if "columna_excel" in columnas and "columna" not in columnas:
        schema_editor.execute(
            f"ALTER TABLE {quote(TABLA_COLUMNA)} "
            f"RENAME COLUMN {quote('columna_excel')} TO {quote('columna')}"
        )
        columnas = _columnas_tabla(schema_editor, TABLA_COLUMNA)

    if "columna" in columnas:
        schema_editor.execute(
            f"ALTER TABLE {quote(TABLA_COLUMNA)} "
            f"ALTER COLUMN {quote('columna')} TYPE varchar(2)"
        )
    if "descripcion" in columnas:
        schema_editor.execute(
            f"ALTER TABLE {quote(TABLA_COLUMNA)} "
            f"ALTER COLUMN {quote('descripcion')} TYPE varchar(250)"
        )

    constraints = _constraints_tabla(schema_editor, TABLA_COLUMNA)
    if CONSTRAINT_VIEJO in constraints:
        schema_editor.execute(
            f"ALTER TABLE {quote(TABLA_COLUMNA)} "
            f"DROP CONSTRAINT {quote(CONSTRAINT_VIEJO)}"
        )

    for col in ("identificador", "activo", "orden"):
        if col in columnas:
            schema_editor.execute(
                f"ALTER TABLE {quote(TABLA_COLUMNA)} DROP COLUMN {quote(col)}"
            )

    constraints = _constraints_tabla(schema_editor, TABLA_COLUMNA)
    if CONSTRAINT_NUEVO not in constraints:
        schema_editor.execute(
            f"ALTER TABLE {quote(TABLA_COLUMNA)} "
            f"ADD CONSTRAINT {quote(CONSTRAINT_NUEVO)} "
            f"UNIQUE ({quote('formato_id')}, {quote('columna')})"
        )


def _aplicar_esquema_cuenta_y_tmp(apps, schema_editor):
    quote = schema_editor.quote_name

    if _tabla_existe(schema_editor, TABLA_CUENTA):
        columnas = _columnas_tabla(schema_editor, TABLA_CUENTA)
        if "identificador_columna_destino" in columnas:
            schema_editor.execute(
                f"ALTER TABLE {quote(TABLA_CUENTA)} "
                f"DROP COLUMN {quote('identificador_columna_destino')}"
            )

    if _tabla_existe(schema_editor, TABLA_TMP_NITS):
        columnas = _columnas_tabla(schema_editor, TABLA_TMP_NITS)
        constraints = _constraints_tabla(schema_editor, TABLA_TMP_NITS)
        if CONSTRAINT_TMP_VIEJO in constraints:
            schema_editor.execute(
                f"ALTER TABLE {quote(TABLA_TMP_NITS)} "
                f"DROP CONSTRAINT {quote(CONSTRAINT_TMP_VIEJO)}"
            )
        if "identificador_columna_destino" in columnas:
            schema_editor.execute(
                f"ALTER TABLE {quote(TABLA_TMP_NITS)} "
                f"DROP COLUMN {quote('identificador_columna_destino')}"
            )
        constraints = _constraints_tabla(schema_editor, TABLA_TMP_NITS)
        if CONSTRAINT_TMP_VIEJO not in constraints:
            schema_editor.execute(
                f"ALTER TABLE {quote(TABLA_TMP_NITS)} "
                f"ADD CONSTRAINT {quote(CONSTRAINT_TMP_VIEJO)} "
                f"UNIQUE ({quote('ejecucion_uuid')}, {quote('concepto_dian')}, "
                f"{quote('nit')}, {quote('columna_destino')})"
            )

    if _tabla_existe(schema_editor, TABLA_TMP_NITS_CUENTA):
        columnas = _columnas_tabla(schema_editor, TABLA_TMP_NITS_CUENTA)
        if "identificador_columna_destino" in columnas:
            schema_editor.execute(
                f"ALTER TABLE {quote(TABLA_TMP_NITS_CUENTA)} "
                f"DROP COLUMN {quote('identificador_columna_destino')}"
            )


COLUMNA_DESTINO_STATE_OPS = [
    migrations.RenameField(
        model_name="dianexogenacolumnadestino",
        old_name="columna_excel",
        new_name="columna",
    ),
    migrations.AlterField(
        model_name="dianexogenacolumnadestino",
        name="columna",
        field=models.CharField(max_length=2, verbose_name="columna"),
    ),
    migrations.AlterField(
        model_name="dianexogenacolumnadestino",
        name="descripcion",
        field=models.CharField(max_length=250, verbose_name="descripción"),
    ),
    migrations.RemoveConstraint(
        model_name="dianexogenacolumnadestino",
        name="uq_ctp_dex_col_dest_formato_identificador",
    ),
    migrations.RemoveField(
        model_name="dianexogenacolumnadestino",
        name="identificador",
    ),
    migrations.RemoveField(
        model_name="dianexogenacolumnadestino",
        name="activo",
    ),
    migrations.RemoveField(
        model_name="dianexogenacolumnadestino",
        name="orden",
    ),
    migrations.AddConstraint(
        model_name="dianexogenacolumnadestino",
        constraint=models.UniqueConstraint(
            fields=("formato", "columna"),
            name="uq_ctp_dex_col_dest_formato_columna",
        ),
    ),
    migrations.AlterModelOptions(
        name="dianexogenacolumnadestino",
        options={
            "ordering": ["formato_id", "columna"],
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
            "verbose_name": "columna destino exógena",
            "verbose_name_plural": "columnas destino exógena",
        },
    ),
]

CUENTA_TMP_STATE_OPS = [
    migrations.RemoveField(
        model_name="dianexogenacuentacontable",
        name="identificador_columna_destino",
    ),
    migrations.RemoveConstraint(
        model_name="tmpdianexogenanits",
        name="uq_tmp_dex_nits_only_ej",
    ),
    migrations.RemoveField(
        model_name="tmpdianexogenanits",
        name="identificador_columna_destino",
    ),
    migrations.RemoveField(
        model_name="tmpdianexogenanitscuenta",
        name="identificador_columna_destino",
    ),
    migrations.AddConstraint(
        model_name="tmpdianexogenanits",
        constraint=models.UniqueConstraint(
            fields=["ejecucion_uuid", "concepto_dian", "nit", "columna_destino"],
            name="uq_tmp_dex_nits_only_ej",
        ),
    ),
]


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0028_seed_exogena_formatos_y_columnas_destino"),
    ]

    operations = [
        migrations.AddField(
            model_name="dianexogenacuentacontable",
            name="columna_destino",
            field=models.CharField(
                blank=True,
                max_length=2,
                null=True,
                verbose_name="columna destino",
            ),
        ),
        migrations.AddField(
            model_name="tmpdianexogenanits",
            name="columna_destino",
            field=models.CharField(
                blank=True,
                default="",
                max_length=2,
                verbose_name="columna destino",
            ),
        ),
        migrations.AddField(
            model_name="tmpdianexogenanitscuenta",
            name="columna_destino",
            field=models.CharField(
                blank=True,
                default="",
                max_length=2,
                verbose_name="columna destino",
            ),
        ),
        migrations.RunPython(_uppercase_columna, migrations.RunPython.noop),
        migrations.RunPython(
            _migrar_cuenta_identificador_a_columna,
            migrations.RunPython.noop,
        ),
        migrations.RunPython(
            _migrar_tmp_identificador_a_columna,
            migrations.RunPython.noop,
        ),
        migrations.SeparateDatabaseAndState(
            state_operations=COLUMNA_DESTINO_STATE_OPS,
            database_operations=[
                migrations.RunPython(
                    _aplicar_esquema_columna_destino,
                    migrations.RunPython.noop,
                ),
            ],
        ),
        migrations.SeparateDatabaseAndState(
            state_operations=CUENTA_TMP_STATE_OPS,
            database_operations=[
                migrations.RunPython(
                    _aplicar_esquema_cuenta_y_tmp,
                    migrations.RunPython.noop,
                ),
            ],
        ),
    ]
