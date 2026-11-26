"""Renombra ``ctp_regla_depreciacion_activo_fijo`` → ``ctm_tipo_activo_fijo``.

Compatible con BDs que ya tienen la tabla antigua (idempotente en PostgreSQL).
"""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("contabilidad", "0024_regla_depreciacion_permissions"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AlterModelTable(
                    name="regladepreciacionactivofijo",
                    table="ctm_tipo_activo_fijo",
                ),
                migrations.AlterModelOptions(
                    name="regladepreciacionactivofijo",
                    options={
                        "ordering": ["orden", "codigo"],
                        "permissions": [
                            (
                                "regladepreciacionactivofijo_export",
                                "Exportar tipos de activo",
                            ),
                            (
                                "regladepreciacionactivofijo_print",
                                "Imprimir tipos de activo",
                            ),
                        ],
                        "verbose_name": "tipo de activo fijo",
                        "verbose_name_plural": "tipos de activo fijo",
                    },
                ),
            ],
            database_operations=[
                migrations.RunSQL(
                    sql="""
                    DO $$
                    BEGIN
                        IF EXISTS (
                            SELECT 1 FROM information_schema.tables
                            WHERE table_name = 'ctp_regla_depreciacion_activo_fijo'
                              AND table_schema = current_schema()
                        ) AND NOT EXISTS (
                            SELECT 1 FROM information_schema.tables
                            WHERE table_name = 'ctm_tipo_activo_fijo'
                              AND table_schema = current_schema()
                        ) THEN
                            ALTER TABLE ctp_regla_depreciacion_activo_fijo
                                RENAME TO ctm_tipo_activo_fijo;
                        END IF;
                    END $$;
                    """,
                    reverse_sql="""
                    DO $$
                    BEGIN
                        IF EXISTS (
                            SELECT 1 FROM information_schema.tables
                            WHERE table_name = 'ctm_tipo_activo_fijo'
                              AND table_schema = current_schema()
                        ) AND NOT EXISTS (
                            SELECT 1 FROM information_schema.tables
                            WHERE table_name = 'ctp_regla_depreciacion_activo_fijo'
                              AND table_schema = current_schema()
                        ) THEN
                            ALTER TABLE ctm_tipo_activo_fijo
                                RENAME TO ctp_regla_depreciacion_activo_fijo;
                        END IF;
                    END $$;
                    """,
                ),
            ],
        ),
    ]
