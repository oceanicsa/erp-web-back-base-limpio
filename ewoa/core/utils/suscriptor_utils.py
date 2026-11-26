from django.core.exceptions import ObjectDoesNotExist
from django.forms.models import model_to_dict

from ewoa.common.models.actividad_economica import ActividadEconomica
from ewoa.common.models.pais import Ciudad
from ewoa.common.models.regimen import Regimen

# El suscriptor y sus empresas viven en la BD default, pero el router manda estos
# catálogos a la BD de la empresa. full_clean buscaría el id en la base equivocada
# y rechazaría como inexistente un id que sí es válido en su origen.
CAMPOS_CATALOGO_OTRA_BD = ("ciudad", "regimen", "actividad_economica")


def obtener_datos_empresa(empresa, suscriptor_destino):
    # Asegurarnos que la empresa tenga los datos relacionados precargados
    if not hasattr(empresa, "_prefetched_objects_cache"):
        empresa = empresa.__class__.objects.select_related(
            "ciudad", "regimen", "actividad_economica"
        ).get(id=empresa.id)

    datos_empresa = model_to_dict(empresa)
    datos_empresa["suscriptor"] = suscriptor_destino
    datos_empresa.pop("id", None)
    datos_empresa.pop("bd_host", None)
    datos_empresa.pop("bd_schema", None)
    datos_empresa.pop("bd_port", None)
    datos_empresa.pop("es_empresa_principal", None)

    # Convertir IDs a objetos para campos relacionados con manejo de errores
    if "ciudad" in datos_empresa and datos_empresa["ciudad"]:
        try:
            datos_empresa["ciudad"] = Ciudad.objects.get(id=datos_empresa["ciudad"])
        except ObjectDoesNotExist:
            datos_empresa["ciudad"] = None

    if "regimen" in datos_empresa and datos_empresa["regimen"]:
        try:
            datos_empresa["regimen"] = Regimen.objects.get(id=datos_empresa["regimen"])
        except ObjectDoesNotExist:
            datos_empresa["regimen"] = None

    if "actividad_economica" in datos_empresa and datos_empresa["actividad_economica"]:
        try:
            datos_empresa["actividad_economica"] = ActividadEconomica.objects.get(
                id=datos_empresa["actividad_economica"]
            )
        except ObjectDoesNotExist:
            datos_empresa["actividad_economica"] = None

    return datos_empresa


def obtener_datos_suscriptor(empresa):
    # Se copian las llaves foráneas sin traer los objetos: los catálogos del ERP
    # (ttp_ciudad entre otros) no tienen las mismas columnas en la BD default.
    if not hasattr(empresa, "_prefetched_objects_cache"):
        empresa = empresa.__class__.objects.select_related("suscriptor").get(
            id=empresa.id
        )

    return {
        "identificacion": empresa.nit,
        "nombre": empresa.razon_social,
        "telefono": empresa.telefono,
        "email": empresa.email,
        "direccion": empresa.direccion,
        "ciudad_id": empresa.ciudad_id,
        "codigo_postal": empresa.suscriptor.codigo_postal,
        "regimen_id": empresa.regimen_id,
        "actividad_economica_id": empresa.actividad_economica_id,
    }


def debe_sincronizar_suscriptor_desde_empresa(
    empresa, *, nit_anterior: str | None = None
) -> bool:
    """Indica si los datos comerciales deben reflejarse en el Suscriptor padre."""
    if empresa.es_empresa_principal:
        return True

    nit_prev = (nit_anterior or empresa.nit or "").strip().upper()
    suscriptor = empresa.suscriptor
    if (suscriptor.identificacion or "").strip().upper() == nit_prev:
        return True

    return (
        not empresa.suscriptor.empresas.filter(activo=True)
        .exclude(pk=empresa.pk)
        .exists()
    )


def sincronizar_suscriptor_desde_empresa(empresa, *, nit_anterior: str | None = None):
    """Copia NIT, razón social y email de la empresa al Suscriptor cuando aplica."""
    if not debe_sincronizar_suscriptor_desde_empresa(
        empresa, nit_anterior=nit_anterior
    ):
        return None

    suscriptor = empresa.suscriptor
    datos = obtener_datos_suscriptor(empresa)
    for campo, valor in datos.items():
        setattr(suscriptor, campo, valor)
    suscriptor.full_clean(exclude=CAMPOS_CATALOGO_OTRA_BD)
    suscriptor.save()
    return suscriptor
