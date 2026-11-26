# Generated manually

from django.db import migrations, models
from django.db.models import F


def backfill_hora_lista_desde_fin_preparacion(apps, schema_editor):
    """
    Debe usar explícitamente el alias de la BD que está migrando.

    Si se usa ``.objects`` sin ``.using()``, el router puede enviar la consulta a
    ``default`` mientras el ``migrate --database=empresa_N`` solo aplicó el DDL
    en la BD del tenant, y el UPDATE falla con "column does not exist".
    """
    PosKdsItemInfo = apps.get_model("pos", "PosKdsItemInfo")
    db = schema_editor.connection.alias
    PosKdsItemInfo.objects.using(db).filter(estado_preparacion=1).exclude(
        fin_preparacion__isnull=True
    ).update(hora_lista=F("fin_preparacion"))


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("pos", "0006_rename_pos_kds_item_documen_idx_pos_kds_ite_documen_6e9914_idx"),
    ]

    operations = [
        migrations.AddField(
            model_name="poskdsiteminfo",
            name="hora_lista",
            field=models.DateTimeField(
                blank=True, null=True, verbose_name="hora lista"
            ),
        ),
        migrations.AddField(
            model_name="poskdsiteminfo",
            name="hora_completada",
            field=models.DateTimeField(
                blank=True, null=True, verbose_name="hora completada"
            ),
        ),
        migrations.RunPython(
            backfill_hora_lista_desde_fin_preparacion,
            noop_reverse,
        ),
    ]
