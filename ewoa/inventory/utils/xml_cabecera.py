"""
Utilidades para extraer datos de cabecera desde archivos XML UBL (AttachedDocument).
Portado desde oceanicipc para parsear estructura AttachedDocument UBL.
"""
from django.utils.translation import gettext as _

import io
import re
import zipfile
from typing import Dict, Optional, Tuple
from xml.parsers.expat import ExpatError

import xmltodict
from django.core.files.uploadedfile import UploadedFile

_INICIO_TAG_XML = re.compile(r"<(?:\?xml|[A-Za-z_!/])")

# Límite de tamaño para XML/ZIP subido (bytes)
MAX_XML_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


def _truncar_xml_en_cierre_valido(xml_str: str) -> str:
    """
    Trunca el XML en el cierre del documento raíz para evitar contenido binario
    o corrupto posterior (ej. firmas embebidas mal formadas).
    """
    last_end = -1
    for tag in (
        "</Invoice>",
        "</AttachedDocument>",
        "</CreditNote>",
        "</DebitNote>",
        "</ApplicationResponse>",
    ):
        idx = xml_str.rfind(tag)
        if idx != -1:
            end = idx + len(tag)
            if end > last_end:
                last_end = end
    if last_end != -1:
        return xml_str[:last_end]
    return xml_str


def _decodificar_xml_bytes(contenido: bytes) -> str:
    """Decodifica bytes XML detectando BOM UTF-8 / UTF-16."""
    if not contenido:
        return ""
    if contenido.startswith(b"\xff\xfe"):
        return contenido.decode("utf-16-le", errors="replace")
    if contenido.startswith(b"\xfe\xff"):
        return contenido.decode("utf-16-be", errors="replace")
    if contenido.startswith(b"\xef\xbb\xbf"):
        return contenido[3:].decode("utf-8", errors="replace")
    try:
        return contenido.decode("utf-8")
    except UnicodeDecodeError:
        return contenido.decode("latin-1", errors="replace")


def _normalizar_xml_str(xml_str: str) -> str:
    """
    Limpia BOM, nulos y basura previa al primer tag XML real.
    Trunca tras el cierre del documento raíz UBL.
    """
    if not xml_str:
        return ""
    xml_str = xml_str.lstrip("\ufeff")
    xml_str = xml_str.replace("\x00", "")
    # Preferir declaración XML; si no, primer tag válido (<Invoice, <!, </…)
    match = _INICIO_TAG_XML.search(xml_str)
    if match:
        xml_str = xml_str[match.start() :]
    xml_str = _truncar_xml_en_cierre_valido(xml_str)
    return xml_str.strip()


def parsear_xml_a_dict(xml_str: str) -> dict:
    """
    Parsea XML a dict con xmltodict.

    Raises:
        ValueError: si el XML no está bien formado.
    """
    xml_limpio = _normalizar_xml_str(xml_str)
    if not xml_limpio:
        raise ValueError(_("El archivo XML está vacío o no contiene contenido válido."))
    try:
        return xmltodict.parse(xml_limpio)
    except ExpatError as exc:
        raise ValueError(
            f"El archivo XML no está bien formado: {exc}. "
            "Verifique que sea un XML UBL DIAN válido (no PDF ni archivo corrupto)."
        ) from exc


def _validar_tamano_archivo(contenido: bytes, nombre: str = "archivo") -> None:
    if len(contenido) > MAX_XML_UPLOAD_BYTES:
        mb = MAX_XML_UPLOAD_BYTES // (1024 * 1024)
        raise ValueError(f"El {nombre} supera el tamaño máximo permitido ({mb} MB).")


def extraer_xml_desde_archivo(archivo: UploadedFile) -> Tuple[str, str]:
    """
    Extrae el contenido XML desde un archivo .xml o .zip.
    Si es .zip, extrae el primer archivo .xml encontrado.
    Trunca en el cierre del documento raíz para evitar contenido binario posterior.

    Args:
        archivo: Archivo subido (UploadedFile) con extensión .xml o .zip

    Returns:
        Tupla (contenido_xml_str, nombre_archivo_xml)

    Raises:
        ValueError: Si no se encuentra XML válido
    """
    nombre = archivo.name or "archivo"
    extension = nombre.rsplit(".", 1)[-1].lower() if "." in nombre else ""

    if extension == "zip":
        contenido = archivo.read()
        archivo.seek(0)
        _validar_tamano_archivo(contenido, "ZIP")
        with zipfile.ZipFile(io.BytesIO(contenido), "r") as zf:
            for nombre_miembro in zf.namelist():
                if nombre_miembro.lower().endswith(".xml"):
                    with zf.open(nombre_miembro) as f:
                        xml_bytes = f.read()
                    xml_str = _normalizar_xml_str(_decodificar_xml_bytes(xml_bytes))
                    return xml_str, nombre_miembro.split("/")[-1]
        raise ValueError(_("No se encontró ningún archivo .xml dentro del ZIP"))

    contenido = archivo.read()
    archivo.seek(0)
    _validar_tamano_archivo(contenido, "archivo")
    # Algunos clientes envían ZIP con extensión .xml o sin extensión correcta
    if contenido[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(contenido), "r") as zf:
            for nombre_miembro in zf.namelist():
                if nombre_miembro.lower().endswith(".xml"):
                    with zf.open(nombre_miembro) as f:
                        xml_bytes = f.read()
                    xml_str = _normalizar_xml_str(_decodificar_xml_bytes(xml_bytes))
                    return xml_str, nombre_miembro.split("/")[-1]
        raise ValueError(_("No se encontró ningún archivo .xml dentro del ZIP"))

    xml_str = _normalizar_xml_str(_decodificar_xml_bytes(contenido))
    return xml_str, nombre


def obtener_datos_cabecera_xml(data_dict: dict) -> Dict[str, str]:
    """
    Extrae datos de cabecera y del tercero emisor desde un XML UBL parseado.
    Soporta AttachedDocument (con Invoice embebido en CDATA) e Invoice suelto.
    """
    dato_cabecera = {
        "nit": "",
        "nit_adquiriente": "",
        "fecha_factura": "1999-01-01",
        "numero_factura": "",
        "cufe": "",
        "nombre_tercero": "",
        "tipo_identificacion_codigo": "",
        "digito_verificacion": "",
        "direccion": "",
        "ciudad_codigo": "",
        "ciudad_nombre": "",
        "email": "",
        "telefono": "",
        "actividad_economica": "",
    }

    data = _buscar_attached_document(data_dict)
    if data:
        _extraer_desde_attached_document(data, dato_cabecera)
        invoice_embebido = _extraer_invoice_desde_attached(data)
        if invoice_embebido:
            _extraer_desde_invoice(invoice_embebido, dato_cabecera)
            _extraer_adquiriente_desde_invoice(invoice_embebido, dato_cabecera)

    if not dato_cabecera["nit"] or not dato_cabecera["numero_factura"]:
        invoice_data = _buscar_invoice(data_dict)
        if invoice_data:
            _extraer_desde_invoice(invoice_data, dato_cabecera)
            _extraer_adquiriente_desde_invoice(invoice_data, dato_cabecera)
    else:
        # AttachedDocument ya tiene nit/número; enriquecer desde Invoice raíz si existe
        invoice_data = _buscar_invoice(data_dict)
        if invoice_data:
            if not dato_cabecera.get("direccion") and not dato_cabecera.get("email"):
                _extraer_desde_invoice(invoice_data, dato_cabecera)
            if not dato_cabecera.get("nit_adquiriente"):
                _extraer_adquiriente_desde_invoice(invoice_data, dato_cabecera)

    return dato_cabecera


def _limpiar_texto_xml_embebido(texto: str) -> str:
    """Igual que legacy ``obtener_datos_items``: quita tab/saltos antes de parsear."""
    return (texto or "").replace("\t", "").replace("\n", "")


def _extraer_invoice_desde_attached(attached: dict) -> Optional[dict]:
    """
    En AttachedDocument el Invoice suele venir como texto CDATA en
    Attachment/ExternalReference/Description.
    """
    if not isinstance(attached, dict):
        return None

    candidatos: list = []

    def _recolectar(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if _nombre_local(k) == "Description" and isinstance(v, str):
                    candidatos.append(v)
                else:
                    _recolectar(v)
        elif isinstance(obj, list):
            for item in obj:
                _recolectar(item)

    attachment = _buscar_subdict_por_clave(attached, ("cac:Attachment",), "Attachment")
    if attachment:
        _recolectar(attachment)
    else:
        _recolectar(attached)

    for texto in candidatos:
        if not texto or "<Invoice" not in texto:
            continue
        try:
            nested = parsear_xml_a_dict(_limpiar_texto_xml_embebido(texto))
        except ValueError:
            continue
        invoice = _buscar_invoice(nested)
        if invoice:
            return invoice
    return None


def _obtener_atributo(valor, *nombres_attr: str) -> str:
    """Lee atributo xmltodict (@schemeName, schemeName, etc.)."""
    if not isinstance(valor, dict):
        return ""
    for nombre in nombres_attr:
        for key in (f"@{nombre}", nombre):
            if key in valor and valor[key] not in (None, ""):
                return str(valor[key]).strip()
    return ""


def _extraer_company_id_datos(company_id) -> Dict[str, str]:
    """Extrae nit, schemeName (tipo ID DIAN) y schemeID (dígito verificación) de CompanyID."""
    out = {"nit": "", "tipo_identificacion_codigo": "", "digito_verificacion": ""}
    if company_id is None:
        return out
    if isinstance(company_id, dict):
        out["nit"] = _obtener_valor_texto(company_id).strip()
        out["tipo_identificacion_codigo"] = _obtener_atributo(company_id, "schemeName")
        dv = _obtener_atributo(company_id, "schemeID")
        # DV DIAN es un solo dígito; schemeID vacío o no numérico se ignora
        if len(dv) == 1 and dv.isdigit():
            out["digito_verificacion"] = dv
    else:
        out["nit"] = str(company_id).strip()
    return out


def _extraer_desde_attached_document(data: dict, dato_cabecera: Dict[str, str]) -> None:
    """Extrae datos desde estructura AttachedDocument."""
    if "cbc:ParentDocumentID" in data:
        valor = data["cbc:ParentDocumentID"]
        dato_cabecera["numero_factura"] = (
            valor.get("#text", valor) if isinstance(valor, dict) else str(valor)
        )

    if "cbc:IssueDate" in data:
        valor = data["cbc:IssueDate"]
        fecha_str = valor.get("#text", valor) if isinstance(valor, dict) else str(valor)
        dato_cabecera["fecha_factura"] = fecha_str[:10] if fecha_str else "1999-01-01"

    if "cac:SenderParty" in data:
        aux_data = data["cac:SenderParty"]
        party_dict = aux_data if isinstance(aux_data, dict) else {}

        if "cac:PartyTaxScheme" in party_dict:
            nit_tax = _extraer_nit_desde_party_tax_schemes(party_dict)
            if nit_tax:
                dato_cabecera["nit"] = nit_tax
            tax_scheme = _buscar_subdict_por_clave(
                party_dict, ("cac:PartyTaxScheme",), "PartyTaxScheme"
            )
            if tax_scheme and "cbc:CompanyID" in tax_scheme:
                cid = _extraer_company_id_datos(tax_scheme["cbc:CompanyID"])
                if cid["nit"] and not dato_cabecera.get("nit"):
                    dato_cabecera["nit"] = cid["nit"]
                if cid["tipo_identificacion_codigo"]:
                    dato_cabecera["tipo_identificacion_codigo"] = cid[
                        "tipo_identificacion_codigo"
                    ]
                if cid["digito_verificacion"]:
                    dato_cabecera["digito_verificacion"] = cid["digito_verificacion"]

            if not dato_cabecera.get("nombre_tercero"):
                nombre_tax = _extraer_nombre_desde_party_tax_schemes(party_dict)
                if nombre_tax:
                    dato_cabecera["nombre_tercero"] = nombre_tax

            tax_scheme = _buscar_subdict_por_clave(
                party_dict, ("cac:PartyTaxScheme",), "PartyTaxScheme"
            )
            if (
                tax_scheme
                and not dato_cabecera.get("nombre_tercero")
                and "cbc:RegistrationName" in tax_scheme
            ):
                reg_name = tax_scheme["cbc:RegistrationName"]
                nombre = (
                    reg_name.get("#text", reg_name)
                    if isinstance(reg_name, dict)
                    else str(reg_name)
                )
                if nombre:
                    dato_cabecera["nombre_tercero"] = str(nombre).strip()

        if not dato_cabecera.get("nombre_tercero"):
            if "cac:PartyLegalEntity" in party_dict:
                legal_entity = party_dict["cac:PartyLegalEntity"]
                if (
                    isinstance(legal_entity, dict)
                    and "cbc:RegistrationName" in legal_entity
                ):
                    reg_name = legal_entity["cbc:RegistrationName"]
                    nombre = (
                        reg_name.get("#text", reg_name)
                        if isinstance(reg_name, dict)
                        else str(reg_name)
                    )
                    if nombre:
                        dato_cabecera["nombre_tercero"] = str(nombre).strip()

            if (
                not dato_cabecera.get("nombre_tercero")
                and "cac:PartyName" in party_dict
            ):
                party_name = party_dict["cac:PartyName"]
                if isinstance(party_name, dict) and "cbc:Name" in party_name:
                    name_val = party_name["cbc:Name"]
                    nombre = (
                        name_val.get("#text", name_val)
                        if isinstance(name_val, dict)
                        else str(name_val)
                    )
                    if nombre:
                        dato_cabecera["nombre_tercero"] = str(nombre).strip()

    if "cac:ParentDocumentLineReference" in data:
        aux_data = data["cac:ParentDocumentLineReference"]
        if isinstance(aux_data, dict) and "cac:DocumentReference" in aux_data:
            aux_data = aux_data["cac:DocumentReference"]
            if isinstance(aux_data, dict) and "cbc:UUID" in aux_data:
                uuid_val = aux_data["cbc:UUID"]
                if isinstance(uuid_val, dict) and "#text" in uuid_val:
                    dato_cabecera["cufe"] = str(uuid_val["#text"])
                else:
                    dato_cabecera["cufe"] = str(uuid_val)


def _nombre_local(clave: str) -> str:
    """Obtiene el nombre local de una clave XML (soporta prefix:name y {uri}name)."""
    if not isinstance(clave, str):
        return clave
    return clave.split("}")[-1].split(":")[-1]


def _obtener_valor_texto(valor) -> str:
    """Extrae el texto de un valor xmltodict (string o dict con #text)."""
    if valor is None:
        return ""
    if isinstance(valor, dict):
        if "#text" in valor:
            return str(valor["#text"])
        return ""
    return str(valor)


def _buscar_valor_por_clave(
    d: dict, claves_prefijas: tuple, clave_local: str
) -> Optional[str]:
    """
    Busca un valor en d probando claves prefijadas (ej. cbc:ID) y luego por nombre local.
    """
    if not isinstance(d, dict):
        return None
    for k in claves_prefijas:
        if k in d:
            v = _obtener_valor_texto(d[k])
            if v and v.strip():
                return v.strip()
    for k, v in d.items():
        if _nombre_local(k) == clave_local:
            val = _obtener_valor_texto(v)
            if val and val.strip():
                return val.strip()
    return None


def _a_lista(nodo) -> list:
    if nodo is None:
        return []
    if isinstance(nodo, list):
        return nodo
    return [nodo]


def _extraer_nit_desde_party_tax_schemes(party: dict) -> str:
    """Toma el primer PartyTaxScheme que traiga CompanyID (UBL repite el nodo)."""
    if not isinstance(party, dict):
        return ""
    tax_node = _buscar_nodo_por_clave(party, ("cac:PartyTaxScheme",), "PartyTaxScheme")
    for scheme in _a_lista(tax_node):
        if not isinstance(scheme, dict):
            continue
        company_node = _buscar_nodo_por_clave(scheme, ("cbc:CompanyID",), "CompanyID")
        if company_node is None:
            continue
        nit = _extraer_company_id_datos(company_node).get("nit", "")
        if nit:
            return nit
    return ""


def _extraer_nombre_desde_party_tax_schemes(party: dict) -> str:
    if not isinstance(party, dict):
        return ""
    tax_node = _buscar_nodo_por_clave(party, ("cac:PartyTaxScheme",), "PartyTaxScheme")
    for scheme in _a_lista(tax_node):
        if not isinstance(scheme, dict):
            continue
        reg_name = _buscar_nodo_por_clave(
            scheme, ("cbc:RegistrationName",), "RegistrationName"
        )
        if reg_name is None:
            continue
        nombre = _obtener_valor_texto(reg_name)
        if nombre:
            return nombre.strip()
    return ""


def _normalizar_nodo_dict(nodo) -> Optional[dict]:
    """UBL DIAN repite nodos (ej. PartyTaxScheme); xmltodict los devuelve como lista."""
    if isinstance(nodo, dict):
        return nodo
    if isinstance(nodo, list):
        for item in nodo:
            if isinstance(item, dict):
                return item
    return None


def _buscar_subdict_por_clave(
    d: dict, claves_prefijas: tuple, clave_local: str
) -> Optional[dict]:
    """Busca un subdict en d por claves prefijadas o nombre local."""
    if not isinstance(d, dict):
        return None
    for k in claves_prefijas:
        if k in d:
            normalizado = _normalizar_nodo_dict(d[k])
            if normalizado:
                return normalizado
    for k, v in d.items():
        if _nombre_local(k) == clave_local:
            normalizado = _normalizar_nodo_dict(v)
            if normalizado:
                return normalizado
    return None


def _buscar_nodo_por_clave(d: dict, claves_prefijas: tuple, clave_local: str):
    """Busca un nodo (dict o valor) por claves prefijadas o nombre local."""
    if not isinstance(d, dict):
        return None
    for k in claves_prefijas:
        if k in d:
            return d[k]
    for k, v in d.items():
        if _nombre_local(k) == clave_local:
            return v
    return None


def _extraer_direccion_desde_address(
    address: dict, dato_cabecera: Dict[str, str]
) -> None:
    if not isinstance(address, dict):
        return
    if not dato_cabecera.get("ciudad_codigo"):
        codigo = _buscar_valor_por_clave(address, ("cbc:ID",), "ID")
        if codigo:
            dato_cabecera["ciudad_codigo"] = codigo
    if not dato_cabecera.get("ciudad_nombre"):
        ciudad = _buscar_valor_por_clave(address, ("cbc:CityName",), "CityName")
        if ciudad:
            dato_cabecera["ciudad_nombre"] = ciudad
    if not dato_cabecera.get("direccion"):
        line = _buscar_subdict_por_clave(address, ("cac:AddressLine",), "AddressLine")
        if line:
            direccion = _buscar_valor_por_clave(line, ("cbc:Line",), "Line")
            if direccion:
                dato_cabecera["direccion"] = direccion


def _extraer_nit_desde_party(party: dict) -> str:
    """Extrae CompanyID/ID desde un Party UBL (supplier o customer)."""
    if not isinstance(party, dict):
        return ""

    nit = _extraer_nit_desde_party_tax_schemes(party)
    if nit:
        return nit

    tax_data = _buscar_subdict_por_clave(
        party, ("cac:PartyTaxScheme",), "PartyTaxScheme"
    )
    company_node = None
    if tax_data:
        company_node = _buscar_nodo_por_clave(tax_data, ("cbc:CompanyID",), "CompanyID")
    if company_node is None:
        legal_entity = _buscar_subdict_por_clave(
            party, ("cac:PartyLegalEntity",), "PartyLegalEntity"
        )
        if legal_entity:
            company_node = _buscar_nodo_por_clave(
                legal_entity, ("cbc:CompanyID",), "CompanyID"
            )
    if company_node is None:
        pid = _buscar_subdict_por_clave(
            party, ("cac:PartyIdentification",), "PartyIdentification"
        )
        if pid:
            company_node = _buscar_nodo_por_clave(pid, ("cbc:ID",), "ID")

    if company_node is None:
        return ""
    return _extraer_company_id_datos(company_node).get("nit", "") or ""


def _extraer_adquiriente_desde_invoice(
    data: dict, dato_cabecera: Dict[str, str]
) -> None:
    """NIT del adquiriente: AccountingCustomerParty -> Party."""
    if dato_cabecera.get("nit_adquiriente"):
        return
    acp = _buscar_subdict_por_clave(
        data, ("cac:AccountingCustomerParty",), "AccountingCustomerParty"
    )
    if not acp:
        return
    party = _buscar_subdict_por_clave(acp, ("cac:Party",), "Party")
    nit = _extraer_nit_desde_party(party) if party else ""
    if nit:
        dato_cabecera["nit_adquiriente"] = nit


def _extraer_desde_invoice(data: dict, dato_cabecera: Dict[str, str]) -> None:
    """
    Extrae datos desde estructura Invoice UBL (factura electrónica DIAN).
    NIT y datos del emisor: AccountingSupplierParty -> Party.
    """
    numero = _buscar_valor_por_clave(data, ("cbc:ID",), "ID")
    if numero and not dato_cabecera["numero_factura"]:
        dato_cabecera["numero_factura"] = numero

    fecha_str = _buscar_valor_por_clave(data, ("cbc:IssueDate",), "IssueDate")
    if fecha_str:
        dato_cabecera["fecha_factura"] = str(fecha_str)[:10]

    cufe_val = _buscar_valor_por_clave(data, ("cbc:UUID",), "UUID")
    if cufe_val and not dato_cabecera["cufe"]:
        dato_cabecera["cufe"] = cufe_val

    asp = _buscar_subdict_por_clave(
        data, ("cac:AccountingSupplierParty",), "AccountingSupplierParty"
    )
    if not asp:
        return

    party = _buscar_subdict_por_clave(asp, ("cac:Party",), "Party")
    if not isinstance(party, dict):
        return

    if not dato_cabecera.get("actividad_economica"):
        act = _buscar_valor_por_clave(
            party, ("cbc:IndustryClassificationCode",), "IndustryClassificationCode"
        )
        if act:
            dato_cabecera["actividad_economica"] = act

    nit_tax = _extraer_nit_desde_party_tax_schemes(party)
    if nit_tax and not dato_cabecera.get("nit"):
        dato_cabecera["nit"] = nit_tax

    tax_node = _buscar_nodo_por_clave(party, ("cac:PartyTaxScheme",), "PartyTaxScheme")
    for tax_data in _a_lista(tax_node):
        if not isinstance(tax_data, dict):
            continue
        company_node = _buscar_nodo_por_clave(tax_data, ("cbc:CompanyID",), "CompanyID")
        if company_node is None:
            continue
        cid = _extraer_company_id_datos(company_node)
        if cid["nit"] and not dato_cabecera.get("nit"):
            dato_cabecera["nit"] = cid["nit"]
        if cid["tipo_identificacion_codigo"] and not dato_cabecera.get(
            "tipo_identificacion_codigo"
        ):
            dato_cabecera["tipo_identificacion_codigo"] = cid[
                "tipo_identificacion_codigo"
            ]
        if cid["digito_verificacion"] and not dato_cabecera.get("digito_verificacion"):
            dato_cabecera["digito_verificacion"] = cid["digito_verificacion"]
        break

    if not dato_cabecera.get("nombre_tercero"):
        nombre_tax = _extraer_nombre_desde_party_tax_schemes(party)
        if nombre_tax:
            dato_cabecera["nombre_tercero"] = nombre_tax

    tax_data = _buscar_subdict_por_clave(
        party, ("cac:PartyTaxScheme",), "PartyTaxScheme"
    )
    company_node = None
    if tax_data:
        company_node = _buscar_nodo_por_clave(tax_data, ("cbc:CompanyID",), "CompanyID")
    if company_node is None:
        legal_entity = _buscar_subdict_por_clave(
            party, ("cac:PartyLegalEntity",), "PartyLegalEntity"
        )
        if legal_entity:
            company_node = _buscar_nodo_por_clave(
                legal_entity, ("cbc:CompanyID",), "CompanyID"
            )
    if company_node is None:
        pid = _buscar_subdict_por_clave(
            party, ("cac:PartyIdentification",), "PartyIdentification"
        )
        if pid:
            company_node = _buscar_nodo_por_clave(pid, ("cbc:ID",), "ID")

    if company_node is not None:
        cid = _extraer_company_id_datos(company_node)
        if cid["nit"]:
            dato_cabecera["nit"] = cid["nit"]
        if cid["tipo_identificacion_codigo"] and not dato_cabecera.get(
            "tipo_identificacion_codigo"
        ):
            dato_cabecera["tipo_identificacion_codigo"] = cid[
                "tipo_identificacion_codigo"
            ]
        if cid["digito_verificacion"] and not dato_cabecera.get("digito_verificacion"):
            dato_cabecera["digito_verificacion"] = cid["digito_verificacion"]

    if not dato_cabecera.get("nombre_tercero"):
        legal_entity = _buscar_subdict_por_clave(
            party, ("cac:PartyLegalEntity",), "PartyLegalEntity"
        )
        if legal_entity:
            nombre = _buscar_valor_por_clave(
                legal_entity, ("cbc:RegistrationName",), "RegistrationName"
            )
            if nombre:
                dato_cabecera["nombre_tercero"] = nombre
        if not dato_cabecera.get("nombre_tercero"):
            if tax_data:
                nombre = _buscar_valor_por_clave(
                    tax_data, ("cbc:RegistrationName",), "RegistrationName"
                )
                if nombre:
                    dato_cabecera["nombre_tercero"] = nombre
        if not dato_cabecera.get("nombre_tercero"):
            party_name = _buscar_subdict_por_clave(
                party, ("cac:PartyName",), "PartyName"
            )
            if party_name:
                nombre = _buscar_valor_por_clave(party_name, ("cbc:Name",), "Name")
                if nombre:
                    dato_cabecera["nombre_tercero"] = nombre

    physical = _buscar_subdict_por_clave(
        party, ("cac:PhysicalLocation",), "PhysicalLocation"
    )
    if physical:
        address = _buscar_subdict_por_clave(physical, ("cac:Address",), "Address")
        _extraer_direccion_desde_address(address, dato_cabecera)

    if tax_data and not dato_cabecera.get("direccion"):
        reg_addr = _buscar_subdict_por_clave(
            tax_data, ("cac:RegistrationAddress",), "RegistrationAddress"
        )
        _extraer_direccion_desde_address(reg_addr, dato_cabecera)

    contact = _buscar_subdict_por_clave(party, ("cac:Contact",), "Contact")
    if contact:
        if not dato_cabecera.get("email"):
            email = _buscar_valor_por_clave(
                contact, ("cbc:ElectronicMail",), "ElectronicMail"
            )
            if email:
                dato_cabecera["email"] = email
        if not dato_cabecera.get("telefono"):
            telefono = _buscar_valor_por_clave(contact, ("cbc:Telephone",), "Telephone")
            if telefono:
                dato_cabecera["telefono"] = telefono


def _buscar_invoice(data_dict: dict) -> Optional[dict]:
    """Busca el nodo Invoice en el árbol (soporta prefijos de namespace)."""
    if not data_dict or not isinstance(data_dict, dict):
        return None

    for key, value in data_dict.items():
        if key == "Invoice" or (isinstance(key, str) and key.endswith("Invoice")):
            return value if isinstance(value, dict) else None
        if isinstance(value, dict):
            encontrado = _buscar_invoice(value)
            if encontrado:
                return encontrado
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    encontrado = _buscar_invoice(item)
                    if encontrado:
                        return encontrado
    return None


def _buscar_attached_document(data_dict: dict) -> Optional[dict]:
    """
    Busca el nodo AttachedDocument en el árbol parseado.
    Puede estar en la raíz o anidado (ej. dentro de Invoice).
    """
    if not data_dict or not isinstance(data_dict, dict):
        return None

    for key, value in data_dict.items():
        if key == "AttachedDocument" or (
            isinstance(key, str) and key.endswith("AttachedDocument")
        ):
            return _normalizar_nodo_dict(value)

    for key, value in data_dict.items():
        if isinstance(value, dict):
            encontrado = _buscar_attached_document(value)
            if encontrado:
                return encontrado
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    encontrado = _buscar_attached_document(item)
                    if encontrado:
                        return encontrado
    return None


def parsear_numero_factura(numero_factura: str) -> Tuple[str, int]:
    """
    Parsea numero_factura para extraer prefijo y número.
    Ejemplos: "FE-123" -> ("FE", 123), "FE123" -> ("FE", 123)

    Args:
        numero_factura: String como "FE-123" o "FE123"

    Returns:
        Tupla (prefijo, numero)

    Raises:
        ValueError: Si no se puede parsear
    """
    if not numero_factura or not numero_factura.strip():
        raise ValueError(_("Número de factura vacío"))

    numero_factura = numero_factura.strip()

    if "-" in numero_factura:
        partes = numero_factura.split("-", 1)
        prefijo = partes[0].strip()
        try:
            numero = int(partes[1].strip())
        except (ValueError, IndexError):
            raise ValueError(
                f"No se pudo parsear el número de factura: {numero_factura}"
            )
    else:
        prefijo = ""
        numero_str = ""
        for c in numero_factura:
            if c.isdigit():
                numero_str += c
            else:
                prefijo += c
        if not numero_str:
            raise ValueError(f"No se encontró número en: {numero_factura}")
        numero = int(numero_str)
        if not prefijo:
            prefijo = "FE"

    return prefijo, numero
