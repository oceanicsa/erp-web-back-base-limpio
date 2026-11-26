"""Pruebas — catálogo columnas destino exógena (tenant ERP)."""

import pytest

from ewoa.contabilidad.models.dian_exogena import DianExogenaColumnaDestino
from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
    DianExogenaColumnaDestinoService,
)
from ewoa.contabilidad.tests.factories_dian_exogena import (
    DianExogenaColumnaDestinoFactory,
    DianExogenaFormatoFactory,
)
from ewoa.contabilidad.utils.excel_columna_utils import columna_excel_a_indice_1based


class TestExcelColumnaUtils:
    def test_indice_columna_simple(self):
        assert columna_excel_a_indice_1based("M") == 13

    def test_indice_columna_doble(self):
        assert columna_excel_a_indice_1based("AA") == 27
        assert columna_excel_a_indice_1based("AS") == 45


@pytest.mark.django_db
class TestDianExogenaColumnaDestinoService:
    def test_resolver_formato_1001_columna_m(self):
        from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
            invalidar_cache_columnas_destino,
        )

        invalidar_cache_columnas_destino(1001)
        formato = DianExogenaFormatoFactory(formato=1001)
        DianExogenaColumnaDestinoFactory(formato=formato, columna="M", descripcion="A")
        DianExogenaColumnaDestinoFactory(formato=formato, columna="N", descripcion="B")
        invalidar_cache_columnas_destino(1001)

        assert DianExogenaColumnaDestinoService.resolver_indice_1based(1001, "M") == 13
        assert DianExogenaColumnaDestinoService.resolver_indice_1based(1001, "N") == 14

    def test_resolver_default_sin_columna(self):
        from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
            invalidar_cache_columnas_destino,
        )

        invalidar_cache_columnas_destino(1001)
        formato = DianExogenaFormatoFactory(formato=1001)
        DianExogenaColumnaDestino.objects.filter(formato=formato).exclude(
            columna="M"
        ).delete()
        DianExogenaColumnaDestinoFactory(formato=formato, columna="M", descripcion="A")
        invalidar_cache_columnas_destino(1001)

        assert DianExogenaColumnaDestinoService.resolver_indice_1based(1001, None) == 13

    def test_listar_por_formato(self):
        formato = DianExogenaFormatoFactory(formato=9904)
        DianExogenaColumnaDestinoFactory(
            formato=formato, columna="N", descripcion="Valor"
        )

        data = DianExogenaColumnaDestinoService.listar_por_formato(codigo_formato=9904)
        assert len(data) == 1
        assert data[0]["columna"] == "N"
        assert data[0]["formato_desc"] == formato.descripcion


def test_primera_columna_valor_alineada_al_seed():
    from ewoa.contabilidad.constants.dian_exogena_generar import (
        PRIMERA_COLUMNA_VALOR_POR_FORMATO,
        primera_columna_valor,
    )
    from ewoa.contabilidad.data.dian_exogena_columna_destino_seed import (
        COLUMNAS_DESTINO_POR_FORMATO,
    )
    from ewoa.contabilidad.utils.excel_columna_utils import (
        columna_excel_a_indice_1based,
    )

    for codigo, filas in COLUMNAS_DESTINO_POR_FORMATO.items():
        if codigo not in PRIMERA_COLUMNA_VALOR_POR_FORMATO:
            continue
        primera_letra = filas[0][0]
        assert primera_columna_valor(codigo) == columna_excel_a_indice_1based(
            primera_letra
        )


@pytest.mark.django_db
def test_resolver_columna_valor_ignora_columnas_de_identidad():
    from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
        invalidar_cache_columnas_destino,
    )
    from ewoa.contabilidad.services.dian_exogena_generar_excel_service import (
        DianExogenaGenerarExcelService,
    )
    from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
        seed_columnas_destino_formato,
    )

    formato = DianExogenaFormatoFactory(formato=1005)
    seed_columnas_destino_formato(formato)
    DianExogenaColumnaDestino.objects.get_or_create(
        formato=formato, columna="A", defaults={"descripcion": "Basura identidad"}
    )
    invalidar_cache_columnas_destino(1005)

    assert DianExogenaGenerarExcelService._resolver_columna_valor(1005, "A") is None
    assert DianExogenaGenerarExcelService._resolver_columna_valor(1005, "I") == 9
    assert DianExogenaGenerarExcelService._resolver_columna_valor(1001, "M") == 13
    assert DianExogenaGenerarExcelService._resolver_columna_valor(1004, "N") == 14
    assert DianExogenaGenerarExcelService._resolver_columna_valor(1010, "A") is None
    DianExogenaColumnaDestino.objects.filter(formato=formato, columna="A").delete()
    invalidar_cache_columnas_destino(1005)


@pytest.mark.django_db
def test_primera_columna_ignora_letras_identidad_formato_1001():
    from ewoa.contabilidad.services.dian_exogena_columna_destino_service import (
        invalidar_cache_columnas_destino,
    )
    from ewoa.contabilidad.tests.helpers_dian_exogena_generar import (
        seed_columnas_destino_formato,
    )

    formato = DianExogenaFormatoFactory(formato=1001)
    seed_columnas_destino_formato(formato)
    for col, desc in [
        ("A", "Concepto mal"),
        ("B", "Tipo mal"),
        ("F", "Nom1 mal"),
    ]:
        DianExogenaColumnaDestino.objects.get_or_create(
            formato=formato, columna=col, defaults={"descripcion": desc}
        )
    invalidar_cache_columnas_destino(1001)

    assert DianExogenaColumnaDestinoService.primera_columna(1001) == "M"

    DianExogenaColumnaDestino.objects.filter(
        formato=formato, columna__in=["A", "B", "F"]
    ).delete()
    invalidar_cache_columnas_destino(1001)
