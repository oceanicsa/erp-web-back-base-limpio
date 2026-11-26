# UUID por fila al backfill; AlterField en país solo fuerza unicidad sin regenerar.

import uuid

from django.db import migrations, models

_FINAL_UUID = dict(
    db_index=True,
    default=uuid.uuid4,
    editable=False,
    unique=True,
    verbose_name="UUID de sincronización",
)


def _fill_null_uuids(apps, schema_editor):
    import uuid as uuid_mod

    connection = schema_editor.connection
    models_to_fill = (
        ("common", "region"),
        ("common", "ciudad"),
        ("common", "tipodeidentificacion"),
        ("common", "dianresponsabilidad"),
        ("common", "diantipodeimpuesto"),
        ("common", "nomenclaturadireccionesdian"),
    )

    for app_label, model_name in models_to_fill:
        Model = apps.get_model(app_label, model_name)
        table = Model._meta.db_table
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                qn = connection.ops.quote_name
                cursor.execute(
                    f"UPDATE {qn(table)} SET {qn('uuid')} = gen_random_uuid() "
                    f"WHERE {qn('uuid')} IS NULL"
                )
        else:
            for pk in (
                Model.objects.filter(uuid__isnull=True)
                .values_list("pk", flat=True)
                .iterator(chunk_size=500)
            ):
                Model.objects.filter(pk=pk).update(uuid=uuid_mod.uuid4())


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0010_remove_actividadeconomica_uuid_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="pais",
            name="uuid",
            field=models.UUIDField(**_FINAL_UUID),
        ),
        migrations.AddField(
            model_name="region",
            name="uuid",
            field=models.UUIDField(db_index=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="ciudad",
            name="uuid",
            field=models.UUIDField(db_index=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="tipodeidentificacion",
            name="uuid",
            field=models.UUIDField(db_index=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="dianresponsabilidad",
            name="uuid",
            field=models.UUIDField(db_index=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="diantipodeimpuesto",
            name="uuid",
            field=models.UUIDField(db_index=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="nomenclaturadireccionesdian",
            name="uuid",
            field=models.UUIDField(db_index=True, editable=False, null=True),
        ),
        migrations.RunPython(_fill_null_uuids, migrations.RunPython.noop),
        migrations.AlterField(model_name="region", name="uuid", field=models.UUIDField(**_FINAL_UUID)),
        migrations.AlterField(model_name="ciudad", name="uuid", field=models.UUIDField(**_FINAL_UUID)),
        migrations.AlterField(
            model_name="tipodeidentificacion",
            name="uuid",
            field=models.UUIDField(**_FINAL_UUID),
        ),
        migrations.AlterField(
            model_name="dianresponsabilidad",
            name="uuid",
            field=models.UUIDField(**_FINAL_UUID),
        ),
        migrations.AlterField(
            model_name="diantipodeimpuesto",
            name="uuid",
            field=models.UUIDField(**_FINAL_UUID),
        ),
        migrations.AlterField(
            model_name="nomenclaturadireccionesdian",
            name="uuid",
            field=models.UUIDField(**_FINAL_UUID),
        ),
    ]
