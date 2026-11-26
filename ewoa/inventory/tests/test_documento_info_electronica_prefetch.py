"""El serializer de documento no debe consultar de nuevo documentos_electronicos."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from ewoa.inventory.models.documentos import Documento
from ewoa.inventory.serializers.documentos import DocumentoReadSerializer
from ewoa.inventory.tests.factories import (
    DocumentoElectronicoFactory,
    DocumentoFactory,
    TipoDocumentoFactory,
)


@pytest.mark.django_db
@pytest.mark.unit
class TestDocumentoInfoElectronicaPrefetch:
    def test_get_info_electronica_usa_prefetch_sin_consulta_extra(self):
        tipo = TipoDocumentoFactory(es_documento_electronico=True)
        documentos = [DocumentoFactory(tipo_de_documento=tipo) for _ in range(3)]
        for documento in documentos:
            DocumentoElectronicoFactory(
                documento=documento,
                motivo_nota_dian=None,
                tipo_de_operacion_dian=None,
            )

        ids = [documento.id for documento in documentos]
        precargados = list(
            Documento.objects.select_related("tipo_de_documento")
            .prefetch_related("documentos_electronicos")
            .filter(id__in=ids)
        )
        assert len(precargados) == 3

        serializer = DocumentoReadSerializer()
        with CaptureQueriesContext(connection) as ctx:
            for documento in precargados:
                info = serializer.get_info_electronica(documento)
                assert info is not None
                assert "estado_envio" in info

        assert len(ctx.captured_queries) == 0
