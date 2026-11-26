"""QA Plan de Cuentas — gaps: inactivar, buscar/filtrar, exportar (PC-08/09/11)."""

from __future__ import annotations

import pytest

from ewoa.contabilidad.errors import PlanDeCuentasInactivaError
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.tests.factories import PlanDeCuentasFactory

URL = "/api/contabilidad/plan-de-cuentas/"


def _codigos_cuenta_desde_excel(content: bytes) -> set[str]:
    """Lee códigos PUC omitiendo encabezado y fila de fecha del export."""
    from io import BytesIO

    from openpyxl import load_workbook

    ws = load_workbook(BytesIO(content)).active
    data_start = 2
    for row_idx, row in enumerate(
        ws.iter_rows(min_row=1, max_col=1, values_only=True), start=1
    ):
        if row[0] == "Cuenta contable":
            data_start = row_idx + 1
            break
    return {
        str(row[0].value)
        for row in ws.iter_rows(min_row=data_start, max_col=1, values_only=False)
        if row[0].value not in (None, "")
    }


def _payload_for(cuenta, **overrides):
    data = {
        "cuenta_contable": cuenta.cuenta_contable,
        "descripcion": cuenta.descripcion,
        "tipo_cuenta": cuenta.tipo_cuenta,
        "naturaleza": cuenta.naturaleza,
        "requiere_nit": cuenta.requiere_nit,
        "requiere_centro_costo": cuenta.requiere_centro_costo,
        "cuenta_padre_id": cuenta.cuenta_padre_id,
        "activo": cuenta.activo,
    }
    data.update(overrides)
    return data


def _items_listado(response):
    body = response.data
    if isinstance(body, list):
        return body
    for key in ("results", "data"):
        val = body.get(key) if isinstance(body, dict) else None
        if isinstance(val, list):
            return val
        if isinstance(val, dict) and isinstance(val.get("results"), list):
            return val["results"]
    return []


@pytest.mark.django_db
def test_pc08_inactivar_cuenta_queda_inactiva_y_resolver_rechaza(api_client, admin):
    """PC-08: inactivar cuenta → sigue en BD pero no usable como detalle activa."""
    api_client.force_authenticate(user=admin)
    raiz = PlanDeCuentasFactory(cuenta_contable="1", cuenta_padre=None)
    grupo = PlanDeCuentasFactory(cuenta_contable="11", cuenta_padre=raiz)
    nivel = PlanDeCuentasFactory(cuenta_contable="1105", cuenta_padre=grupo)
    cuenta = PlanDeCuentasFactory(
        cuenta_contable="110505",
        cuenta_padre=nivel,
        tipo_cuenta=TipoCuentaChoices.DETALLE,
        activo=True,
    )

    response = api_client.put(
        f"{URL}{cuenta.id}/",
        _payload_for(cuenta, activo=False),
        format="json",
    )
    assert response.status_code == 200
    cuenta.refresh_from_db()
    assert cuenta.activo is False
    assert PlanDeCuentas.objects.filter(pk=cuenta.pk).exists()

    with pytest.raises(PlanDeCuentasInactivaError):
        PlanDeCuentasService.resolver_cuenta_detalle_activa(cuenta.id)


@pytest.mark.django_db
def test_pc09_buscar_por_codigo_y_descripcion(api_client, admin):
    """PC-09: search por código / nombre."""
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(
        cuenta_contable="11050501",
        descripcion="Caja general QA",
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    PlanDeCuentasFactory(
        cuenta_contable="22050501",
        descripcion="Otra cuenta",
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )

    por_codigo = api_client.get(URL, {"search": "11050501"})
    assert por_codigo.status_code == 200
    codigos = {r["cuenta_contable"] for r in _items_listado(por_codigo)}
    assert "11050501" in codigos
    assert "22050501" not in codigos

    por_nombre = api_client.get(URL, {"search": "Caja general QA"})
    assert por_nombre.status_code == 200
    assert any(
        r["descripcion"] == "Caja general QA" for r in _items_listado(por_nombre)
    )


@pytest.mark.django_db
def test_pc11_exportar_excel(api_client, admin):
    """PC-11: exportar plan de cuentas a Excel."""
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(
        cuenta_contable="1",
        descripcion="Activo",
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    response = api_client.get(f"{URL}exportar/")
    assert response.status_code == 200
    content_type = (response.get("Content-Type") or "").lower()
    assert (
        "spreadsheet" in content_type
        or "excel" in content_type
        or "octet-stream" in content_type
        or bool(response.get("Content-Disposition"))
    )
    assert len(response.content) > 0


@pytest.mark.django_db
def test_pc11_exportar_excel_filtra_subarbol(api_client, admin):
    """PC-11b: exportar con cuenta_raiz_id incluye solo el subárbol seleccionado."""
    api_client.force_authenticate(user=admin)
    activo = PlanDeCuentasFactory(
        cuenta_contable="1",
        descripcion="Activo",
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    PlanDeCuentasFactory(
        cuenta_contable="11",
        descripcion="Disponible",
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=activo,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    pasivo = PlanDeCuentasFactory(
        cuenta_contable="2",
        descripcion="Pasivo",
        naturaleza=NaturalezaChoices.CREDITO,
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    PlanDeCuentasFactory(
        cuenta_contable="21",
        descripcion="Obligaciones",
        naturaleza=NaturalezaChoices.CREDITO,
        cuenta_padre=pasivo,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )

    response = api_client.get(f"{URL}exportar/", {"cuenta_raiz_id": activo.id})
    assert response.status_code == 200

    codigos = _codigos_cuenta_desde_excel(response.content)
    assert codigos == {"1", "11"}
    assert "2" not in codigos
    assert "21" not in codigos


@pytest.mark.django_db
def test_imprimir_plan_cuentas_por_rango(api_client, admin):
    """Imprimir PDF con cuenta_inicial_id y cuenta_final_id."""
    api_client.force_authenticate(user=admin)
    activo = PlanDeCuentasFactory(
        cuenta_contable="1",
        descripcion="Activo",
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    disponible = PlanDeCuentasFactory(
        cuenta_contable="11",
        descripcion="Disponible",
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=activo,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    PlanDeCuentasFactory(
        cuenta_contable="2",
        descripcion="Pasivo",
        naturaleza=NaturalezaChoices.CREDITO,
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )

    response = api_client.get(
        f"{URL}imprimir/",
        {
            "cuenta_inicial_id": activo.id,
            "cuenta_final_id": disponible.id,
            "orientacion": "landscape",
        },
    )
    assert response.status_code == 200
    content_type = (response.get("Content-Type") or "").lower()
    assert "pdf" in content_type or bool(response.get("Content-Disposition"))
    pdf_bytes = b"".join(response.streaming_content)
    assert len(pdf_bytes) > 0


@pytest.mark.django_db
def test_imprimir_plan_cuentas_sin_rango_imprime_todo(api_client, admin):
    api_client.force_authenticate(user=admin)
    PlanDeCuentasFactory(
        cuenta_contable="1",
        descripcion="Activo",
        naturaleza=NaturalezaChoices.DEBITO,
        cuenta_padre=None,
        tipo_cuenta=TipoCuentaChoices.MAYOR,
    )
    response = api_client.get(f"{URL}imprimir/")
    assert response.status_code == 200
    content_type = (response.get("Content-Type") or "").lower()
    assert "pdf" in content_type or bool(response.get("Content-Disposition"))
