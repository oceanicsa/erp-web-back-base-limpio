from django.db import migrations, models


def migrar_regimen_a_responsable_de_iva(apps, schema_editor):
    """
    Migra datos con SQL para evitar que auditlog/managers del modelo vivo
    incluyan responsable_de_iva en el SELECT antes de que la columna exista.
    """
    Regimen = apps.get_model("common", "Regimen")
    Tercero = apps.get_model("common", "Tercero")
    PapeleraTercero = apps.get_model("common", "PapeleraTercero")

    regimen_table = Regimen._meta.db_table
    qn = schema_editor.quote_name

    for model in (Tercero, PapeleraTercero):
        table = model._meta.db_table
        schema_editor.execute(
            f"""
            UPDATE {qn(table)} AS t
            SET responsable_de_iva = TRUE
            FROM {qn(regimen_table)} AS r
            WHERE t.regimen_id = r.id
              AND LOWER(TRIM(r.descripcion)) = LOWER(%s)
            """,
            ["Responsable de IVA"],
        )


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0012_alter_actividadeconomica_descripcion"),
    ]

    operations = [
        migrations.AddField(
            model_name="tercero",
            name="responsable_de_iva",
            field=models.BooleanField(
                default=False, verbose_name="responsable de IVA"
            ),
        ),
        migrations.AddField(
            model_name="papeleratercero",
            name="responsable_de_iva",
            field=models.BooleanField(
                default=False, verbose_name="responsable de IVA"
            ),
        ),
        migrations.RunPython(
            migrar_regimen_a_responsable_de_iva,
            migrations.RunPython.noop,
        ),
        migrations.RemoveField(
            model_name="tercero",
            name="regimen",
        ),
        migrations.RemoveField(
            model_name="papeleratercero",
            name="regimen",
        ),
    ]
