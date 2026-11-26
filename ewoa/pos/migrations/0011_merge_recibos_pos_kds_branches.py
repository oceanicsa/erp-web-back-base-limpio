# Une la rama de recibos POS (0009_recibos → 0010_activo) con la de índice KDS
# (0009_rename…), sin repetir CreateModel sobre tablas ya creadas.

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("pos", "0010_posreciboingreso_posreciboegreso_activo"),
        ("pos", "0009_rename_pos_kds_item_elim_doc_idx_pos_kds_ite_documen_aa5410_idx"),
    ]

    operations = []
