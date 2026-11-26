import random
import re
import unicodedata

import requests

from ewoa.common.models.pais import Ciudad, Pais, Region
from ewoa.core.models.configuracion_general import ConfiguracionGeneral

COUNTRY_API_KEY = "M2d5UUtlMzloVmxQZkh0ZGw2NEwzYmVnc0ZwSEZldVBINHBZS3ZyVA=="

existe_Regions = set()
existe_ciudades = set()


def generate_code(name, tipo):
    """
    Genera un código tomando letras aleatorias del nombre
    """
    # Convertir a mayúsculas
    name = name.upper()
    # Tomar solo letras
    letters = [c for c in name if c.isalpha()]
    while len(letters) < 7:
        letters.extend(letters)
    # Tomar 7 letras aleatorias
    code = "".join(random.sample(letters, 7))
    # Si el código ya existe, generar otro
    if code in existe_Regions and tipo == "region":
        print(f"Código {code} ya existe, generando otro...")
        return generate_code(name, tipo)
    if code in existe_ciudades and tipo == "ciudad":
        print(f"Código {code} ya existe, generando otro...")
        return generate_code(name, tipo)
    existe_Regions.add(code) if tipo == "region" else existe_ciudades.add(code)
    return code


def create_countries():
    """
    Obtiene la lista de países desde la API
    """
    url = "https://api.countrystatecity.in/v1/countries"
    headers = {"X-CSCAPI-KEY": COUNTRY_API_KEY}

    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        for country in response.json():
            url_details = (
                f"https://api.countrystatecity.in/v1/countries/{country['iso2']}"
            )
            response_details = requests.get(url_details, headers=headers)
            response_details.raise_for_status()
            country_details = response_details.json()
            if (
                country_details["region"] == "Americas"
                and country_details["subregion"] == "South America"
            ):
                print(f"Procesando país: {country_details['name']}")
                pais = Pais.objects.create(
                    codigo_iso=country["iso3"],
                    descripcion=country["name"],
                )
                print(f"País creado: {pais.descripcion}")
                create_states(pais, country["iso2"])

        return True
    except requests.RequestException as e:
        print(f"Error en la respuesta de la API: {str(e)}")
        if hasattr(e, "response"):
            print(f"Status code: {e.response.status_code}")
            print(f"Response text: {e.response.text}")
        raise Exception(f"Error al obtener países: {str(e)}")


def create_states(pais, country_code):
    """
    Obtiene los estados de un país específico
    """
    url = f"https://api.countrystatecity.in/v1/countries/{country_code}/states"
    headers = {"X-CSCAPI-KEY": COUNTRY_API_KEY}

    try:
        print(f"Obteniendo estados para {country_code}...")
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        states = response.json()
        print(f"Estados encontrados para {country_code}: {len(states)}")

        for state in states:
            try:
                if state["name"] in existe_Regions:
                    continue
                existe_Regions.add(state["name"])
                Region.objects.create(
                    descripcion=state["name"],
                    pais=pais,
                )
                print(f"Region creada: {Region.descripcion}")
                create_cities(Region, country_code, state["iso2"])
            except Exception as e:
                print(f"Error al procesar estado {state['name']}: {str(e)}")
                continue
        return True
    except requests.RequestException as e:
        print(f"Error al obtener estados para {country_code}: {str(e)}")
        return False


def normalize_text(text):
    text = unicodedata.normalize("NFKD", text)
    text = "".join([c for c in text if not unicodedata.combining(c)])
    text = re.sub(r"[^\w\s]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def create_cities(Region, country_code, state_code):
    url = f"https://api.countrystatecity.in/v1/countries/{country_code}/states/{state_code}/cities"
    headers = {"X-CSCAPI-KEY": COUNTRY_API_KEY}

    try:
        print(f"Obteniendo ciudades para {country_code}/{state_code}...")
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        cities = response.json()
        print(f"Ciudades encontradas para {country_code}/{state_code}: {len(cities)}")

        for city in cities:
            try:
                normalized_name = normalize_text(city["name"])
                if normalized_name in existe_ciudades:
                    continue
                existe_ciudades.add(normalized_name)
                Ciudad.objects.create(
                    codigo_dane=generate_code(normalized_name, "ciudad"),
                    descripcion=normalized_name,
                    region=Region,
                )
                print(f"Ciudad creada: {normalized_name}")
            except Exception as e:
                print(f"Error al procesar ciudad {city['name']}: {str(e)}")
                continue
        return True
    except requests.RequestException as e:
        print(f"Error al obtener ciudades para {country_code}/{state_code}: {str(e)}")
        return False


def create_configuracion_general():
    config_port = ConfiguracionGeneral.objects.create(
        configuracion="bd_port_suscriptores",
        valor_texto="5432",
    )
    print(f"Configuración general creada port: {config_port.valor_texto}")

    config_host = ConfiguracionGeneral.objects.create(
        configuracion="bd_host_suscriptores",
        valor_texto="localhost",
    )
    print(f"Configuración general creada host: {config_host.valor_texto}")

    return True
