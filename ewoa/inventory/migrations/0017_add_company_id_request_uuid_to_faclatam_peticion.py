# Generated manually for adding company_id and request_uuid to FaclatamPeticion

from django.db import migrations, models
from django.db.utils import ProgrammingError, OperationalError
import uuid


def generate_uuids_for_existing_records(apps, _schema_editor):
    """Un UUID por fila con request_uuid nulo.

    No usar AddField(..., unique=True, default=uuid4): en Postgres el DEFAULT de
    ADD COLUMN rellena filas existentes con el mismo valor y luego falla el
    índice único.
    """
    try:
        FaclatamPeticion = apps.get_model("inventory", "FaclatamPeticion")
        for peticion in FaclatamPeticion.objects.filter(request_uuid__isnull=True):
            peticion.request_uuid = uuid.uuid4()
            peticion.save(update_fields=["request_uuid"])
    except (ProgrammingError, OperationalError):
        pass


def dedupe_request_uuid_existing_rows(_apps, schema_editor):
    """Quita duplicados en request_uuid antes de crear índice único."""
    try:
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE inventory_faclatampeticion AS t
                SET request_uuid = gen_random_uuid()
                FROM (
                    SELECT id,
                        ROW_NUMBER() OVER (
                            PARTITION BY request_uuid ORDER BY id
                        ) AS rn
                    FROM inventory_faclatampeticion
                    WHERE request_uuid IS NOT NULL
                ) AS r
                WHERE t.id = r.id AND r.rn > 1
                """
            )
    except ProgrammingError:
        pass


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0016_merge_20260204_1448"),
    ]

    operations = [
        migrations.AddField(
            model_name="faclatampeticion",
            name="request_uuid",
            field=models.UUIDField(
                db_index=False,
                default=uuid.uuid4,
                editable=False,
                help_text=(
                    "UUID único enviado a Faclatam para identificar la petición"
                ),
                null=True,
                unique=False,
                verbose_name="UUID de la petición",
            ),
        ),
        migrations.AddField(
            model_name="faclatampeticion",
            name="company_id",
            field=models.IntegerField(
                blank=True,
                db_index=True,
                help_text="ID de SuscriptorEmpresa en la base de datos de Admin",
                null=True,
                verbose_name="ID de la empresa",
            ),
        ),
        migrations.RunPython(
            generate_uuids_for_existing_records, migrations.RunPython.noop
        ),
        migrations.RunPython(
            dedupe_request_uuid_existing_rows, migrations.RunPython.noop
        ),
        migrations.AddIndex(
            model_name="faclatampeticion",
            index=models.Index(
                fields=["request_uuid"], name="inventory_f_request_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="faclatampeticion",
            index=models.Index(
                fields=["company_id", "-created_at"],
                name="inventory_f_company_idx",
            ),
        ),
        migrations.AlterField(
            model_name="faclatampeticion",
            name="request_uuid",
            field=models.UUIDField(
                db_index=True,
                default=uuid.uuid4,
                editable=False,
                help_text=(
                    "UUID único enviado a Faclatam para identificar la petición"
                ),
                unique=True,
                verbose_name="UUID de la petición",
            ),
        ),
    ]
