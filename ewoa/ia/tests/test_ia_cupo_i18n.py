"""i18n errores cupo OceanicIA."""

from django.utils import translation

from ewoa.ia.errors.errores_ia import IaCupoAgotadoError, IaVigenciaVencidaError


def test_ia_cupo_agotado_en_ingles():
    with translation.override("en"):
        exc = IaCupoAgotadoError()
    err = exc.detail["errors"][0]
    assert "exceeded" in err["message"].lower()
    assert "sales" in err["solution"].lower()


def test_ia_vigencia_vencida_en_ingles():
    with translation.override("en"):
        exc = IaVigenciaVencidaError()
    err = exc.detail["errors"][0]
    assert "expired" in err["message"].lower()
