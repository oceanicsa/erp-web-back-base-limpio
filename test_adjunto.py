#!/usr/bin/env python3
"""
Script de prueba para adjuntar archivos a documentos

Uso:
    python test_adjunto.py [BASE_URL] [DOCUMENTO_ID] [ARCHIVO]

Ejemplo:
    python test_adjunto.py http://localhost:8085 123
"""

import sys
from pathlib import Path

import requests


def login(base_url, username, password):
    """Hacer login y obtener la sesión"""
    url = f"{base_url}/api/auth/login/"

    data = {"username": username, "password": password}

    print(f"🔐 Iniciando sesión como {username}...")

    session = requests.Session()

    try:
        response = session.post(url, json=data)

        if response.status_code == 200:
            user_data = response.json()
            print("✅ Login exitoso!")
            print(f"   Usuario: {user_data.get('username', 'N/A')}")
            return session
        else:
            print(f"❌ Error en login: {response.status_code}")
            print(f"   Respuesta: {response.text}")
            return None
    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return None


def test_adjuntar_archivo(base_url, session, documento_id, archivo_path):
    """Probar adjuntar un archivo a un documento"""

    url = f"{base_url}/api/inventario/documentos-inv/adjunto/"

    # Verificar que el archivo existe
    if not Path(archivo_path).exists():
        print(f"❌ Error: El archivo {archivo_path} no existe")
        return False

    data = {
        "documento": documento_id,
        "observaciones": "Archivo de prueba desde script",
    }

    print(f"📤 Enviando archivo a: {url}")
    print(f"   Documento ID: {documento_id}")
    print(f"   Archivo: {archivo_path}")
    print()

    # Usar gestor de contexto para garantizar el cierre del archivo
    try:
        with open(archivo_path, "rb") as archivo:
            files = {"archivo": archivo}
            response = session.post(url, files=files, data=data)

            print(f"📥 Respuesta: {response.status_code}")
            print()

            if response.status_code == 201:
                print("✅ Archivo adjuntado exitosamente!")
                result = response.json()
                print(f"   Documento: {result.get('data', {}).get('documento', 'N/A')}")
                adjuntos = result.get("data", {}).get("adjuntos", [])
                print(f"   Adjuntos creados: {len(adjuntos)}")
                for adj in adjuntos:
                    print(f"     - ID: {adj.get('id')}, Título: {adj.get('titulo')}")
                return True
            else:
                print("❌ Error al adjuntar archivo")
                try:
                    error_data = response.json()
                    print(f"   Error: {error_data}")
                except:
                    print(f"   Respuesta: {response.text}")
                return False

    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return False


def test_obtener_adjuntos(base_url, session, documento_id):
    """Probar obtener adjuntos de un documento"""

    url = f"{base_url}/api/inventario/documentos-inv/adjunto/"

    params = {"documento": documento_id}

    print(f"📥 Obteniendo adjuntos de documento {documento_id}...")
    print()

    try:
        response = session.get(url, params=params)

        print(f"📥 Respuesta: {response.status_code}")

        if response.status_code == 200:
            print("✅ Adjuntos obtenidos exitosamente!")
            result = response.json()
            adjuntos = result.get("data", {}).get("adjuntos", [])
            print(f"   Total adjuntos: {len(adjuntos)}")
            for adj in adjuntos:
                print(
                    f"     - ID: {adj.get('id')}, Título: {adj.get('titulo')}, Ext: {adj.get('extension')}"
                )
            return True
        else:
            print("❌ Error al obtener adjuntos")
            try:
                error_data = response.json()
                print(f"   Error: {error_data}")
            except (ValueError, KeyError):
                print(f"   Respuesta: {response.text}")
            return False

    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return False


if __name__ == "__main__":
    # Valores por defecto
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8085"
    documento_id = sys.argv[2] if len(sys.argv) > 2 else None
    archivo_path = (
        sys.argv[3]
        if len(sys.argv) > 3
        else "/home/braulio07/Descargas/FICHA_TÉCNICA_AKT 250 R_.pdf"
    )

    # Credenciales
    username = "admin"
    password = "ocsxxi"

    if not documento_id:
        print("❌ Error: Debes proporcionar el ID del documento")
        print()
        print("Uso: python test_adjunto.py [BASE_URL] <DOCUMENTO_ID> [ARCHIVO]")
        print()
        print("Ejemplo:")
        print("  python test_adjunto.py http://localhost:8085 123")
        sys.exit(1)

    # Hacer login
    session = login(base_url, username, password)
    if not session:
        print("❌ No se pudo hacer login. Abortando.")
        sys.exit(1)

    print()

    if archivo_path and Path(archivo_path).exists():
        # Probar adjuntar archivo
        success = test_adjuntar_archivo(base_url, session, documento_id, archivo_path)
        if success:
            print()
            # Si fue exitoso, obtener los adjuntos
            test_obtener_adjuntos(base_url, session, documento_id)
    else:
        if archivo_path:
            print(f"⚠️  Archivo no encontrado: {archivo_path}")
            print()
        # Solo obtener adjuntos
        test_obtener_adjuntos(base_url, session, documento_id)
