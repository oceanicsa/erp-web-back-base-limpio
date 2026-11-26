"""
DTO resultado envío nómina electrónica.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RespuestaNelEnviar:  # pylint: disable=too-many-instance-attributes
    enviado: bool = False
    en_espera_validacion: bool = False
    procesado_anteriormente: bool = False
    response_respuesta: str = ""
    response_fecha_hora: str = ""
    response_resultado: str = ""
    response_mensaje: str = ""
    trackid: str = ""
    cune: str = ""
    reglas_rechazo: str = ""
    reglas_notificacion: str = ""
    request: str = ""
    response: str = ""
    xml: str = ""
    errores_extra: list = field(default_factory=list)
