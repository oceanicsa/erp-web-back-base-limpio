"""
Tests parser respuesta FacLatam NEL.
"""

import base64

from ewoa.nomina.services.faclatam.respuesta_parser import NominaFaclatamRespuestaParser


def test_parser_respuesta_autorizada_sync():
    respuesta = {
        "message": "generada con éxito",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendNominaSyncResponse": {
                        "SendNominaSyncResult": {
                            "IsValid": "true",
                            "StatusMessage": "OK",
                            "XmlBase64Bytes": base64.b64encode(
                                b"<?xml version='1.0'?>"
                                b"<cbc:UUID schemeName='CUNE-CODE'>"
                                b"cune-extract-sync"
                                b"</cbc:UUID>"
                            ).decode("ascii"),
                        }
                    }
                }
            }
        },
    }
    parsed = NominaFaclatamRespuestaParser().parse_envio("{}", respuesta)
    assert parsed.enviado is True
    assert parsed.en_espera_validacion is False
    assert parsed.cune == "cune-extract-sync"


def test_parser_error_faclatam_sin_exito():
    respuesta = {"message": "Validación fallida", "errors": {"consecutive": ["x"]}}
    parsed = NominaFaclatamRespuestaParser().parse_envio("{}", respuesta)
    assert parsed.enviado is False
    assert "Validación" in parsed.response_mensaje


def test_parser_consulta_status_zip_autorizado():
    respuesta = {
        "message": "generada con éxito",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "GetStatusZipResponse": {
                        "GetStatusZipResult": {
                            "DianResponse": {
                                "IsValid": "true",
                                "StatusDescription": "Procesado correctamente.",
                            }
                        }
                    }
                }
            }
        },
    }
    parsed = NominaFaclatamRespuestaParser().parse_callback(
        "{}", respuesta, endpoint="status/zip/abc-zip"
    )
    assert parsed.enviado is True


def test_parser_consulta_status_zip_batch_pendiente():
    respuesta = {
        "message": "generada con éxito",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "GetStatusZipResponse": {
                        "GetStatusZipResult": {
                            "DianResponse": {
                                "IsValid": "false",
                                "StatusDescription": "Batch en proceso de validación.",
                            }
                        }
                    }
                }
            }
        },
    }
    parsed = NominaFaclatamRespuestaParser().parse_callback(
        "{}", respuesta, endpoint="status/zip/abc-zip"
    )
    assert parsed.en_espera_validacion is True


def test_parser_consulta_status_document():
    respuesta = {
        "message": "generada con éxito",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "GetStatusResponse": {
                        "GetStatusResult": {
                            "IsValid": "true",
                            "CUFE": "abc-cune",
                        }
                    }
                }
            }
        },
    }
    parsed = NominaFaclatamRespuestaParser().parse_callback(
        "{}", respuesta, endpoint="status/document/abc-cune"
    )
    assert parsed.enviado is True
    assert parsed.cune == "abc-cune"


def test_parser_sync_procesado_anteriormente_extrae_cune():
    cune = (
        "d9e1a12b1da99c6efe53d89caee5a66ac52d5a9a9456f33071bb1f1131412409"
        "c5ceb40c2bc04c6faa1189bab51cf3e8"
    )
    respuesta = {
        "message": "AttachedDocument #NI547 generada con éxito",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendNominaSyncResponse": {
                        "SendNominaSyncResult": {
                            "IsValid": "false",
                            "StatusDescription": (
                                f"Documento NI547 procesado anteriormente. CUNE {cune}"
                            ),
                            "ErrorMessage": {
                                "string": (
                                    "Regla: 90, Rechazo: Documento procesado "
                                    "anteriormente."
                                )
                            },
                        }
                    }
                }
            }
        },
    }
    parsed = NominaFaclatamRespuestaParser().parse_envio("{}", respuesta)
    assert parsed.procesado_anteriormente is True
    assert parsed.cune == cune
    assert parsed.enviado is False


def test_parser_zipkey_pendiente():
    respuesta = {
        "message": "generada con éxito",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendTestSetAsyncResponse": {
                        "SendTestSetAsyncResult": {
                            "ZipKey": "abc-zip",
                        }
                    }
                }
            }
        },
    }
    parsed = NominaFaclatamRespuestaParser().parse_envio("{}", respuesta)
    assert parsed.en_espera_validacion is True
    assert parsed.trackid == "abc-zip"
