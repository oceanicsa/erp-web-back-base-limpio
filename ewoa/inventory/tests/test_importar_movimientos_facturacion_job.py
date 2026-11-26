"""Tests importación movimientos en background."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from ewoa.inventory.models.importar_movimientos_job import (
    EstadoImportarMovimientosJob,
    ImportarMovimientosFacturacionJob,
)
from ewoa.inventory.services.importar_movimientos_facturacion_job_service import (
    ejecutar_importacion_job,
)
from ewoa.inventory.tests.test_importar_movimientos_facturacion_service import (
    _excel_desde_filas,
    _fila_base,
    _setup_tipo_bodega_producto,
    _user_super,
)


@pytest.mark.django_db
def test_importar_async_crea_job_y_responde_202():
    user = _user_super()
    tipo, bodega, producto, forma_pago = _setup_tipo_bodega_producto()
    archivo = _excel_desde_filas(
        tipo,
        [_fila_base(bodega, producto, forma_pago, numero=77)],
    )
    client = APIClient()
    client.force_authenticate(user=user)

    with patch(
        "ewoa.inventory.views.importar_movimientos_facturacion."
        "ImportarMovimientosFacturacionViewSet.get_permissions",
        return_value=[],
    ), patch(
        "ewoa.inventory.services.importar_movimientos_facturacion_job_service."
        "_programar_ejecucion"
    ):
        response = client.post(
            "/api/inventario/importar-movimientos-facturacion/importar-async/",
            {
                "tipo_documento_id": tipo.id,
                "archivo": archivo,
            },
            format="multipart",
        )

    assert response.status_code == 202
    job_id = response.data["data"]["job_id"]
    job = ImportarMovimientosFacturacionJob.objects.get(pk=job_id)
    assert job.estado == EstadoImportarMovimientosJob.PENDIENTE
    assert job.usuario_id == user.id


@pytest.mark.django_db
def test_ejecutar_job_importa_documento():
    user = _user_super()
    tipo, bodega, producto, forma_pago = _setup_tipo_bodega_producto()
    archivo = _excel_desde_filas(
        tipo,
        [_fila_base(bodega, producto, forma_pago, numero=88)],
    )
    upload = SimpleUploadedFile(
        "test.xlsx",
        archivo.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    job = ImportarMovimientosFacturacionJob(
        usuario_id=user.id,
        tipo_documento_id=tipo.id,
        nombre_archivo_original="test.xlsx",
    )
    job.archivo.save("test.xlsx", upload, save=True)

    with patch(
        "ewoa.inventory.services.importar_movimientos_facturacion_job_service."
        "enviar_notificacion_usuario"
    ):
        ejecutar_importacion_job(str(job.id), "default", user.id)

    job.refresh_from_db()
    assert job.estado == EstadoImportarMovimientosJob.COMPLETADO
    assert job.resultado["cant_creados"] == 1
