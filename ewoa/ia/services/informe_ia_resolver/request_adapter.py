"""Adapta HttpRequest con query params de filtros IA."""

from __future__ import annotations

from django.http import QueryDict

from ewoa.ia.services.informe_ia_resolver.filtros import preparar_filtros_query


class InformeIaRequestAdapter:
    """Delega al request real; sustituye query_params para servicios de informe."""

    def __init__(self, base_request, query_params: QueryDict):
        self._base = base_request
        self.query_params = query_params

    def __getattr__(self, name: str):
        return getattr(self._base, name)


def filtros_a_querydict(params: dict[str, object]) -> QueryDict:
    q = QueryDict(mutable=True)
    planos = preparar_filtros_query(params)
    for key, value in planos.items():
        if value is None or value == "":
            continue
        if isinstance(value, bool):
            q[key] = "true" if value else "false"
        elif isinstance(value, (list, tuple)):
            q[key] = ",".join(str(v) for v in value if v is not None and v != "")
        else:
            q[key] = str(value)
    return q


def adaptar_request(base_request, params: dict[str, object]) -> InformeIaRequestAdapter:
    return InformeIaRequestAdapter(base_request, filtros_a_querydict(params))
