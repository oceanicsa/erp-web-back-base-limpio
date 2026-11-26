"""Cuadre de caja POS: informe dedicado ↔ tirilla de cierre (mismo payload)."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import Permission
from django.http import QueryDict

from ewoa.pos.services.informe_cuadre_caja_service import InformeCuadreCajaService
from ewoa.pos.services.informe_tirilla_cierre_service import InformeTirillaCierreService
from ewoa.tests.informes_coherencia.assertions import assert_montos_equivalentes


def _req_cuadre(bodega, **params):
    q = QueryDict(mutable=True)
    q["bodega"] = str(bodega.id)
    for k, v in params.items():
        if v is not None:
            q[k] = str(v)
    return type("Req", (), {"query_params": q})()


@pytest.mark.django_db
@pytest.mark.unit
def test_cuadre_caja_informe_coincide_tirilla_cierre(escenario_pos_dia_cerrado):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    perm_cuadre = Permission.objects.get(
        codename="cuadre_caja_poscontroldiario",
        content_type__app_label="pos",
        content_type__model="poscontroldiario",
    )
    user.user_permissions.add(perm_cuadre)
    user.save()

    tipos = str(esc["tipo_fv"].id)
    req_c = _req_cuadre(
        esc["bodega"],
        fecha=esc["fecha"].isoformat(),
        tipos_doc=tipos,
    )
    cuadre = InformeCuadreCajaService.datos_desde_peticion(user, req_c)

    req_t = _req_cuadre(
        esc["bodega"],
        fecha_inicial=esc["fecha"].isoformat(),
        fecha_final=esc["fecha"].isoformat(),
        tipos_doc=tipos,
    )
    tirilla = InformeTirillaCierreService.datos_desde_peticion(user, req_t)
    cuadre_t = tirilla["tirillas"][0]["cuadre"]

    tc = cuadre["totales_cuadre"]
    tt = cuadre_t["totales_cuadre"]
    for campo in (
        "total_facturacion",
        "total_notas_credito",
        "total_propina",
        "base_final",
    ):
        assert_montos_equivalentes(
            tc[campo],
            tt[campo],
            etiqueta=f"cuadre {campo}",
        )


@pytest.mark.django_db
@pytest.mark.unit
def test_cuadre_caja_pdf_contexto_conserva_totales(escenario_pos_dia_cerrado):
    esc = escenario_pos_dia_cerrado
    user = esc["user"]
    perm_cuadre = Permission.objects.get(
        codename="cuadre_caja_poscontroldiario",
        content_type__app_label="pos",
        content_type__model="poscontroldiario",
    )
    user.user_permissions.add(perm_cuadre)
    user.save()

    req = _req_cuadre(
        esc["bodega"],
        fecha=esc["fecha"].isoformat(),
        tipos_doc=str(esc["tipo_fv"].id),
    )
    data = InformeCuadreCajaService.datos_desde_peticion(user, req)
    req.user = user
    pdf_resp = InformeCuadreCajaService.pdf_desde_peticion(user, req)
    assert pdf_resp["Content-Type"] == "application/pdf"
    assert_montos_equivalentes(
        data["totales_cuadre"]["total_facturacion"],
        esc["monto_neto"],
        etiqueta="facturación cuadre vs escenario",
    )
