# ConceptoRetencion tenant: añadir uuid (réplica admin).

import uuid

from django.db import migrations, models


def backfill_uuid(apps, schema_editor):
    ConceptoRetencion = apps.get_model("contabilidad", "ConceptoRetencion")
    db = schema_editor.connection.alias
    for row in ConceptoRetencion.objects.using(db).filter(uuid__isnull=True).iterator():
        ConceptoRetencion.objects.using(db).filter(pk=row.pk).update(uuid=uuid.uuid4())


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0044_uvt_anio_concepto_retencion"),
    ]

    operations = [
        migrations.AddField(
            model_name="conceptoretencion",
            name="uuid",
            field=models.UUIDField(
                db_index=True,
                editable=False,
                null=True,
                unique=False,
                verbose_name="uuid",
            ),
        ),
        migrations.RunPython(backfill_uuid, noop_reverse),
        migrations.AlterField(
            model_name="conceptoretencion",
            name="uuid",
            field=models.UUIDField(
                db_index=True,
                default=uuid.uuid4,
                editable=False,
                unique=True,
                verbose_name="uuid",
            ),
        ),
    ]
