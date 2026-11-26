import pytest

from ewoa.agenda.models import Cita
from ewoa.agenda.services.cita_service import AgendaCitaService
from ewoa.agenda.services.tercero_agenda_service import AgendaTerceroService
from ewoa.common.models.tercero import Tercero
from ewoa.common.tests.factories import TerceroFactory


@pytest.mark.django_db
def test_resolver_reusa_tercero_por_documento(agenda_cliente_form, user):
    existente = TerceroFactory(
        identificacion="900111222",
        es_cliente=True,
    )
    data = {
        **agenda_cliente_form,
        "documento_identidad": "900111222",
        "celular": "3001112233",
    }
    tercero = AgendaTerceroService.resolver_desde_formulario(data, user=user)
    assert tercero.id == existente.id


@pytest.mark.django_db
def test_buscar_tercero_identificacion_con_formato():
    existente = TerceroFactory(
        identificacion="12.345.678",
        es_cliente=True,
    )
    encontrado = AgendaTerceroService.buscar_por_documento("12345678")
    assert encontrado is not None
    assert encontrado.id == existente.id


@pytest.mark.django_db
def test_resumen_incluye_celular_y_ciudad(agenda_cliente_form, user):
    from ewoa.common.tests.factories import CiudadFactory

    ciudad = CiudadFactory()
    existente = TerceroFactory(
        identificacion="900333444",
        es_cliente=True,
        ciudad=ciudad,
    )
    from ewoa.common.models.tercero import TerceroTelefono

    TerceroTelefono.objects.create(
        tercero=existente,
        telefono="3007778899",
        es_whatsapp=True,
    )
    resumen = AgendaTerceroService.resumen_cliente(existente, "900333444")
    assert resumen["celular"] == "3007778899"
    assert resumen["ciudad_id"] == ciudad.id
    assert resumen["tipo_identificacion_id"] == existente.tipo_identificacion_id


@pytest.mark.django_db
def test_resumen_desde_cita_sin_tercero_en_catalogo(
    agenda_cita_base, user
):
    doc = "901555666"
    cel = "3009998877"
    resultado = AgendaCitaService.crear(
        user=user,
        documento_identidad=doc,
        celular=cel,
        **agenda_cita_base,
    )
    cita = resultado["cita"]
    tid = cita.tercero_id
    Tercero.objects.filter(pk=tid).delete()
    Cita.objects.filter(pk=cita.id).update(tercero_id=None)

    resumen = AgendaTerceroService.resumen_cliente(None, doc)
    assert resumen["encontrado"] is True
    assert resumen["celular"] == cel


@pytest.mark.django_db
def test_agenda_no_reusa_tercero_por_correo_con_documento_nuevo(
    agenda_cliente_form, user
):
    from ewoa.common.models.tercero import TerceroEmail

    otro = TerceroFactory(
        identificacion="800111222",
        descripcion="Cliente Viejo",
        es_cliente=True,
    )
    TerceroEmail.objects.create(
        tercero=otro,
        email="compartido@example.com",
        envio_factura_electronica=True,
    )
    data = {
        **agenda_cliente_form,
        "documento_identidad": "990888777",
        "nombre": "Nombre Nuevo Agenda",
        "correo": "compartido@example.com",
        "celular": "3005554433",
    }
    tercero = AgendaTerceroService.resolver_desde_formulario(data, user=user)
    assert tercero.id != otro.id
    assert tercero.identificacion == "990888777"
    assert "Nombre Nuevo" in (tercero.descripcion or "")


@pytest.mark.django_db
def test_agenda_no_reusa_tercero_por_descripcion_duplicada(
    agenda_cliente_form, user
):
    samuel = TerceroFactory(
        identificacion="1093215789",
        descripcion="Samuel Diana Paola Largo Martinez",
        es_cliente=True,
    )
    data = {
        **agenda_cliente_form,
        "documento_identidad": "1122334455",
        "nombre": "Samuel Diana Paola Largo Martinez",
        "celular": "3001112233",
    }
    tercero = AgendaTerceroService.resolver_desde_formulario(data, user=user)
    assert tercero.id != samuel.id
    assert tercero.identificacion == "1122334455"


@pytest.mark.django_db
def test_crear_cita_asigna_tercero(agenda_cita_base, user):
    resultado = AgendaCitaService.crear(
        user=user,
        documento_identidad="901222333",
        celular="3004445566",
        **agenda_cita_base,
    )
    assert resultado["cita"].tercero_id is not None
    assert Tercero.objects.filter(identificacion="901222333").exists()
