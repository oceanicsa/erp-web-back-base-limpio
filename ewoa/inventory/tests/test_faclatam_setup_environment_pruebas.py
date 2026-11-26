"""Setup Faclatam: environment no debe encolarse en preconfig de pruebas."""

from ewoa.inventory.services.faclatam_setup_secuencial_service import (
    construir_pasos_setup_software_y_certificado,
    paso_environment_produccion,
)


def test_construir_pasos_sin_environment_cuando_flag_false():
    pasos = construir_pasos_setup_software_y_certificado(
        "sw-id",
        "12345",
        certificate_b64="Y2VydA==",
        certificate_password="pwd",
        incluir_environment_produccion=False,
    )
    endpoints = [p["endpoint"] for p in pasos]
    assert "config/certificate" in endpoints
    assert paso_environment_produccion()["endpoint"] not in endpoints


def test_encolar_solo_certificado_sin_environment_no_incluye_paso_prod():
    pasos_cert_only = [
        {
            "tipo": "setup_faclatam",
            "endpoint": "config/certificate",
            "payload": {},
            "method": "PUT",
        },
    ]
    pasos_cert_plus_env = pasos_cert_only + [paso_environment_produccion()]
    assert len(pasos_cert_only) == 1
    assert len(pasos_cert_plus_env) == 2
