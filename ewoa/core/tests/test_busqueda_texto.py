"""
Pruebas de reglas de búsqueda terceros / productos.
"""

from ewoa.core.utils.busqueda_texto import (
    consulta_es_busqueda_nit,
    nit_inicia_con,
    palabra_inicia_con_alguna_palabra,
    producto_coincide_busqueda_texto,
    tercero_coincide_busqueda,
)


class TestPalabraInicia:
    def test_no_coincide_en_medio_de_palabra(self):
        assert palabra_inicia_con_alguna_palabra("Antonia", "to") is False

    def test_coincide_inicio_palabra_sin_importar_tildes(self):
        assert palabra_inicia_con_alguna_palabra("Tomás Torres", "to") is True
        assert palabra_inicia_con_alguna_palabra("CASTAÑO", "castano") is True


class TestNit:
    def test_prefijo_numerico(self):
        assert nit_inicia_con("124567", "12") is True
        assert nit_inicia_con("0124", "12") is False
        assert nit_inicia_con("9012", "12") is False

    def test_ignora_separadores(self):
        assert nit_inicia_con("900.123-4", "900123") is True

    def test_no_matchea_letras_en_identificacion(self):
        assert nit_inicia_con("ABC123", "12") is False

    def test_consulta_solo_digitos(self):
        assert consulta_es_busqueda_nit("12") is True
        assert consulta_es_busqueda_nit("900.123") is True
        assert consulta_es_busqueda_nit("nico cast") is False


class TestTerceroBusqueda:
    def test_varias_palabras_cualquier_orden(self):
        base = {
            "identificacion": "108960",
            "nombre_1": "NICOLAS",
            "nombre_2": "",
            "apellido_1": "CASTAÑO",
            "apellido_2": "RAMIREZ",
            "descripcion": "",
        }
        assert tercero_coincide_busqueda(**base, consulta="nico cast") is True
        assert tercero_coincide_busqueda(**base, consulta="ramirez katherine") is False

    def test_minimo_dos_caracteres(self):
        assert (
            tercero_coincide_busqueda(
                identificacion="1",
                descripcion="Ana",
                consulta="a",
            )
            is False
        )


class TestProductoBusqueda:
    def test_inicio_de_palabra_en_nombre(self):
        assert (
            producto_coincide_busqueda_texto(
                descripcion="Arroz", consulta="a", codigo=""
            )
            is True
        )
        assert (
            producto_coincide_busqueda_texto(
                descripcion="Carne", consulta="a", codigo=""
            )
            is False
        )
        assert (
            producto_coincide_busqueda_texto(
                descripcion="Camisa Blanca", consulta="bla", codigo=""
            )
            is True
        )

    def test_ca_trae_varios(self):
        assert (
            producto_coincide_busqueda_texto(
                descripcion="Carne", consulta="ca", codigo=""
            )
            is True
        )
        assert (
            producto_coincide_busqueda_texto(
                descripcion="Camisa", consulta="ca", codigo=""
            )
            is True
        )
