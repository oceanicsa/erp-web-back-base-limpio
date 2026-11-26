"""Tests de parseo de errores Faclatam/DIAN."""

import base64

from ewoa.inventory.utils.faclatam_parsing import (
    es_dian_regla_90_documento_ya_validado,
    es_dian_send_event_autorizado,
    es_error_plazo_aceptacion_tacita,
    extraer_error_desde_response_dian,
    extraer_resultado_send_bill_dian,
    extraer_resultado_send_event_dian,
    mensaje_usuario_plazo_aceptacion_tacita,
)


def test_extraer_error_status_description_cuando_status_message_es_nil():
    """
    DIAN StatusCode 89: ErrorMessage vacío, StatusMessage xsi:nil,
    StatusDescription con el rechazo real de autorización.
    """
    response = {
        "success": True,
        "message": "AttachedDocument #FE178 generada con éxito",
        "cufe": "abc123",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendBillSyncResponse": {
                        "SendBillSyncResult": {
                            "IsValid": "false",
                            "ErrorMessage": {},
                            "StatusCode": "89",
                            "StatusMessage": {"_attributes": {"nil": "true"}},
                            "StatusDescription": (
                                "NIT 9020682438 no autorizado a enviar documentos "
                                "para emisor con NIT 10121823."
                            ),
                            "XmlDocumentKey": {"_attributes": {"nil": "true"}},
                        }
                    }
                }
            }
        },
    }

    mensaje, lista = extraer_error_desde_response_dian(response)
    assert "no autorizado" in mensaje
    assert "10121823" in mensaje
    assert "{'_attributes'" not in mensaje
    assert len(lista) == 1


def test_extraer_error_con_error_message_lista():
    response = {
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendBillSyncResponse": {
                        "SendBillSyncResult": {
                            "IsValid": "false",
                            "ErrorMessage": {"string": ["Regla: RUT01, detalle"]},
                            "StatusDescription": "otro",
                        }
                    }
                }
            }
        }
    }
    mensaje, lista = extraer_error_desde_response_dian(response)
    assert mensaje == "Regla: RUT01, detalle"
    assert lista == ["Regla: RUT01, detalle"]


def test_extraer_error_send_test_set_async_success_false():
    response = {
        "success": True,
        "message": "AttachedDocument #SETP990000008 generada con éxito",
        "cufe": "abc",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendTestSetAsyncResponse": {
                        "SendTestSetAsyncResult": {
                            "ErrorMessageList": {
                                "XmlParamsResponseTrackId": {
                                    "Success": "false",
                                    "ProcessedMessage": (
                                        "Acción no disponible en producción"
                                    ),
                                    "XmlFileName": "SETP990000008.xml",
                                }
                            }
                        }
                    }
                }
            }
        },
    }
    mensaje, lista = extraer_error_desde_response_dian(response)
    assert "producción" in mensaje
    assert len(lista) == 1


def test_extraer_sin_error_si_is_valid_true():
    response = {
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendBillSyncResponse": {
                        "SendBillSyncResult": {
                            "IsValid": "true",
                            "StatusDescription": "Procesado Correctamente",
                        }
                    }
                }
            }
        }
    }
    assert extraer_error_desde_response_dian(response) == ("", [])


def test_send_event_autorizado_desde_message_undefined_offset():
    """Apidian success=false + Undefined offset con Envelope DIAN autorizado."""
    response = {
        "success": False,
        "message": (
            'Undefined offset: 0 {"Envelope":{"Body":{"SendEventUpdateStatusResponse":'
            '{"SendEventUpdateStatusResult":{"IsValid":"true","StatusCode":"00",'
            '"StatusDescription":"Procesado Correctamente.",'
            '"StatusMessage":"La Application response 800197268FE185034, ha sido autorizada.",'
            '"XmlDocumentKey":"d0556fd7878368c4d38c4a2dbd788b4684113b9e76d092b4f56ef2940608d5fa5a2d4cdcf3a7365b50776365e370571d"'
            "}}}}}"
        ),
    }
    assert es_dian_send_event_autorizado(response) is True
    meta = extraer_resultado_send_event_dian(response)
    assert meta is not None
    assert meta["autorizada"] is True
    assert meta["status_code"] == "00"
    assert "autorizada" in (meta["status_message"] or "").lower()
    assert meta["xml_document_key"].startswith("d0556fd7")


def test_send_event_no_autorizado_si_is_valid_false():
    response = {
        "success": False,
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendEventUpdateStatusResponse": {
                        "SendEventUpdateStatusResult": {
                            "IsValid": "false",
                            "StatusCode": "99",
                            "StatusMessage": "Rechazado",
                        }
                    }
                }
            }
        },
    }
    assert es_dian_send_event_autorizado(response) is False


def test_faclatam_success_true_pero_dian_rechaza_evento_dc24e():
    """
    Caso real aceptación tácita: Faclatam genera ApplicationResponse (success=true)
    pero DIAN rechaza por plazo DC24e (IsValid=false, StatusCode=99).
    """
    from ewoa.inventory.utils.faclatam_parsing import extraer_mensajes_error_send_event

    response = {
        "cude": "e2c4aeb7a5584dd99470c4678ac8156442ab1c8d9cbe773924efe5ac2f0ed4a4",
        "message": "ApplicationResponse #FEFE186 generada con éxito",
        "success": True,
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendEventUpdateStatusResponse": {
                        "SendEventUpdateStatusResult": {
                            "IsValid": "false",
                            "StatusCode": "99",
                            "ErrorMessage": {
                                "string": [
                                    "Regla: DC24e, Rechazo: No se puede generar el evento "
                                    "antes de los 3 días hábiles de la fecha de generación "
                                    "del evento Recibo del bien y prestación del servicio.",
                                    "Regla: AAF11, Notificación: EL contenido de este "
                                    "elemento no corresponde al Nombre y código válido.",
                                ]
                            },
                            "StatusMessage": "Validación contiene errores en campos mandatorios.",
                            "StatusDescription": "Documento con errores en campos mandatorios.",
                        }
                    }
                }
            }
        },
    }

    assert es_dian_send_event_autorizado(response) is False
    meta = extraer_resultado_send_event_dian(response)
    assert meta is not None
    assert meta["autorizada"] is False
    assert meta["is_valid"] is False
    assert meta["status_code"] == "99"

    mensaje, lista = extraer_mensajes_error_send_event(response)
    assert "DC24e" in mensaje
    assert "3 días hábiles" in mensaje
    assert len(lista) == 2

    assert (
        es_error_plazo_aceptacion_tacita(
            response.get("message"),
            response,
            meta,
            mensaje,
            *lista,
        )
        is True
    )
    assert "3 días hábiles" in mensaje_usuario_plazo_aceptacion_tacita()


def test_es_error_plazo_aceptacion_tacita_detecta_dc24e_codigo():
    assert es_error_plazo_aceptacion_tacita("Regla: DC24e, Rechazo: plazo") is True


def test_es_error_plazo_aceptacion_tacita_detecta_mensaje_dian():
    msg = (
        "No han transcurrido los 3 días hábiles desde el Recibo del bien "
        "para emitir la Aceptación Tácita"
    )
    assert es_error_plazo_aceptacion_tacita(msg) is True
    assert "3 días hábiles" in mensaje_usuario_plazo_aceptacion_tacita()


def test_es_error_plazo_aceptacion_tacita_no_confunde_otros_errores():
    assert es_error_plazo_aceptacion_tacita("Regla: RUT01, NIT inválido") is False
    assert (
        es_error_plazo_aceptacion_tacita("ApplicationResponse generada con éxito")
        is False
    )


def test_dias_habiles_desde_excluye_dia_del_recibo():
    from datetime import date

    from ewoa.inventory.validators.evento_secuencia_validator import dias_habiles_desde

    # Recibo viernes 21 ago 2026 → el martes 25 solo llevan lun+mar = 2
    assert dias_habiles_desde(date(2026, 8, 21), date(2026, 8, 25)) == 2
    # El miércoles 26 ya son 3 (lun+mar+mié) — aún NO basta para DIAN
    assert dias_habiles_desde(date(2026, 8, 21), date(2026, 8, 26)) == 3
    # El jueves 27 son 4 — primer día hábil en que DIAN acepta tácita
    assert dias_habiles_desde(date(2026, 8, 21), date(2026, 8, 27)) == 4


def _application_response_validado_xml() -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<ApplicationResponse xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
        'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
        "<cac:DocumentResponse>"
        "<cac:Response>"
        "<cbc:ResponseCode>02</cbc:ResponseCode>"
        "<cbc:Description>Documento validado por la DIAN</cbc:Description>"
        "</cac:Response>"
        "<cac:DocumentReference>"
        "<cbc:ID>FVPO535</cbc:ID>"
        "</cac:DocumentReference>"
        "</cac:DocumentResponse>"
        "</ApplicationResponse>"
    )


def test_regla_90_documento_ya_validado_con_application_response_02():
    cufe = "abc123" * 4
    response = {
        "success": True,
        "message": "AttachedDocument #FVPO535 generada con éxito",
        "cufe": cufe,
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendBillSyncResponse": {
                        "SendBillSyncResult": {
                            "IsValid": "false",
                            "StatusCode": "99",
                            "StatusDescription": "Validación contiene errores en campos mandatorios.",
                            "ErrorMessage": {
                                "string": (
                                    "Regla: 90, Rechazo: Documento procesado anteriormente."
                                )
                            },
                            "XmlDocumentKey": cufe,
                            "XmlBase64Bytes": base64.b64encode(
                                _application_response_validado_xml().encode("utf-8")
                            ).decode("ascii"),
                        }
                    }
                }
            }
        },
    }

    meta = extraer_resultado_send_bill_dian(response)
    assert meta is not None
    assert meta["autorizada"] is False
    assert es_dian_regla_90_documento_ya_validado(response) is True


def test_regla_90_sin_application_response_validado_no_es_idempotente():
    response = {
        "cufe": "abc123",
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendBillSyncResponse": {
                        "SendBillSyncResult": {
                            "IsValid": "false",
                            "StatusCode": "99",
                            "ErrorMessage": {
                                "string": (
                                    "Regla: 90, Rechazo: Documento procesado anteriormente."
                                )
                            },
                            "XmlDocumentKey": {"_attributes": {"nil": "true"}},
                        }
                    }
                }
            }
        },
    }
    assert es_dian_regla_90_documento_ya_validado(response) is False


def test_regla_90_idempotente_por_cufe_coincidente_sin_xml_embebido():
    cufe = "deadbeef" * 8
    response = {
        "cufe": cufe,
        "ResponseDian": {
            "Envelope": {
                "Body": {
                    "SendBillSyncResponse": {
                        "SendBillSyncResult": {
                            "IsValid": "false",
                            "StatusCode": "99",
                            "ErrorMessage": {
                                "string": (
                                    "Regla: 90, Rechazo: Documento procesado anteriormente."
                                )
                            },
                            "XmlDocumentKey": cufe,
                        }
                    }
                }
            }
        },
    }
    assert es_dian_regla_90_documento_ya_validado(response) is True


def test_payload_empresa_faclatam_type_document_juridica():
    from ewoa.inventory.services.faclatam_service import FaclatamService

    payload = FaclatamService._payload_empresa_desde_row(
        {
            "razon_social": "EZG INVERSIONES S.A.S.",
            "email": "a@b.co",
            "tipo_persona": "juridica",
        }
    )
    assert payload["type_document_identification_id"] == 6
    assert payload["type_organization_id"] == 1


def test_payload_empresa_faclatam_type_document_natural():
    from ewoa.inventory.services.faclatam_service import FaclatamService

    payload = FaclatamService._payload_empresa_desde_row(
        {
            "razon_social": "Juan Pérez",
            "email": "a@b.co",
            "tipo_persona": "natural",
        }
    )
    assert payload["type_document_identification_id"] == 3
    assert payload["type_organization_id"] == 2
