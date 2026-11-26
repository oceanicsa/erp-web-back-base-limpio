"""
Lookups personalizados para Django ORM.
"""

from django.db.models import Lookup
from django.db.models.fields import Field


class UnaccentLookup(Lookup):
    """
    Lookup que ignora tildes/acentos en las búsquedas usando PostgreSQL unaccent.
    Ejemplo: Modelo.objects.filter(campo__unaccent='valor')
    """

    lookup_name = "unaccent"

    def as_sql(self, compiler, connection):
        lhs, lhs_params = self.process_lhs(compiler, connection)
        _rhs, rhs_params = self.process_rhs(compiler, connection)

        # Usar unaccent de PostgreSQL
        sql = f"unaccent({lhs}) ILIKE unaccent(%s)"
        params = lhs_params + [f"%{rhs_params[0]}%"]

        return sql, params


# Registrar el lookup
Field.register_lookup(UnaccentLookup)
