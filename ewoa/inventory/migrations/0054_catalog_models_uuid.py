# UUID por fila al backfill.

import uuid

from django.db import migrations, models

_FINAL_UUID = dict(
    db_index=True,
    default=uuid.uuid4,
    editable=False,
    unique=True,
    verbose_name="UUID de sincronización",
)

_INVENTORY_UUID_MODELS = (
    "mediopagodian",
    "formadepago",
    "tipodocumento",
    "diantarifaiva",
    "diantarifainc",
    "dianibuaimpuesto",
    "dianibuatarifa",
    "dianicuitarifa",
    "dianmotivosnotasdc",
    "diantiposoperaciones",
    "dianmotivonotaajustedocsoporte",
    "diantiposimpuestolicortipo",
    "dianimpuestolicortarifa",
    "dianimpuestocigarrillotarifa",
)


def _fill_null_uuids(apps, schema_editor):
    import uuid as uuid_mod

    connection = schema_editor.connection

    for model_name in _INVENTORY_UUID_MODELS:
        Model = apps.get_model("inventory", model_name)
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
        ("inventory", "0053_merge_20260506_0944"),
    ]

    operations = (
        [
            migrations.AddField(
                model_name=model_name,
                name="uuid",
                field=models.UUIDField(db_index=True, editable=False, null=True),
            )
            for model_name in _INVENTORY_UUID_MODELS
        ]
        + [
            migrations.RunPython(_fill_null_uuids, migrations.RunPython.noop),
        ]
        + [
            migrations.AlterField(
                model_name=model_name,
                name="uuid",
                field=models.UUIDField(**_FINAL_UUID),
            )
            for model_name in _INVENTORY_UUID_MODELS
        ]
    )
