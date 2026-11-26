# Mueve [FQR_TOKEN:…] de observaciones al campo facturacion_qr_public_token

import re

from django.db import migrations

FQR_TOKEN_MARKER_RE = re.compile(r"\[FQR_TOKEN:([^\]]+)\]")


def _migrar_token_desde_observaciones(apps, schema_editor):
    Documento = apps.get_model("inventory", "Documento")
    conn = schema_editor.connection.alias
    rows = list(
        Documento.objects.using(conn)
        .filter(observaciones__contains="[FQR_TOKEN:")
        .values_list("id", "observaciones")
    )
    for doc_id, obs in rows:
        obs = obs or ""
        match = FQR_TOKEN_MARKER_RE.search(obs)
        if not match:
            continue
        token = (match.group(1) or "").strip()
        if not token:
            continue
        nueva_obs = FQR_TOKEN_MARKER_RE.sub("", obs)
        nueva_obs = re.sub(r"[ \t]{2,}", " ", nueva_obs).strip()
        Documento.objects.using(conn).filter(pk=doc_id).update(
            facturacion_qr_public_token=token,
            observaciones=nueva_obs or None,
        )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0112_merge_20260925_1147"),
    ]

    operations = [
        migrations.RunPython(
            _migrar_token_desde_observaciones,
            migrations.RunPython.noop,
        ),
    ]
