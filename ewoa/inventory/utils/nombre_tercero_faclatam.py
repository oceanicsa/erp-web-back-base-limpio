"""Separación de nombres/apellidos en respuestas Faclatam (GetAcquirer)."""

from __future__ import annotations


def separar_nombres_apellidos_faclatam(nombre_completo: str) -> tuple:
    """Devuelve (nombre_1, nombre_2, apellido_1, apellido_2)."""
    if not nombre_completo:
        return "", "", "", ""

    # Limpiar espacios múltiples
    nombre_limpio = nombre_completo.strip()
    while "  " in nombre_limpio:
        nombre_limpio = nombre_limpio.replace("  ", " ")

    # Dividir por espacios
    partes = nombre_limpio.split()

    nombre_1 = ""
    nombre_2 = ""
    apellido_1 = ""
    apellido_2 = ""

    num_partes = len(partes)

    if num_partes == 1:
        # Solo una palabra → asignar a nombre_1 y apellido_1
        nombre_1 = partes[0]
        apellido_1 = partes[0]
    elif num_partes == 2:
        # Formato: Apellido1 Nombre1
        # Ejemplo: "osorio patricia"
        apellido_1 = partes[0]
        nombre_1 = partes[1]
    elif num_partes == 3:
        # Formato: Apellido1 Apellido2 Nombre1
        # Ejemplo: "ARIAS FRANCO EMMANUEL"
        apellido_1 = partes[0]
        apellido_2 = partes[1]
        nombre_1 = partes[2]
    elif num_partes == 4:
        # Formato: Apellido1 Apellido2 Nombre1 Nombre2
        # Ejemplo: "GALVIS IDARRAGA JAIME DE" (si DE JESUS fuera separado)
        apellido_1 = partes[0]
        apellido_2 = partes[1]
        nombre_1 = partes[2]
        nombre_2 = partes[3]
    else:
        # 5 o más partes: necesitamos detectar dónde terminan los apellidos
        # Estrategia: los nombres suelen ser las últimas 1-2 palabras
        # Los apellidos son las primeras palabras (pueden incluir preposiciones)

        # Palabras que suelen ser parte de apellidos compuestos
        preposiciones = {"DE", "DEL", "LA", "LOS", "LAS", "LE", "LES"}

        # Buscar el punto de corte entre apellidos y nombres
        # Los nombres son generalmente las últimas 1-2 palabras
        # Ejemplos:
        # "GALVIS IDARRAGA JAIME DE JESUS" (5) → Apellidos: GALVIS IDARRAGA, Nombres: JAIME DE JESUS
        # "HERRERA DE LA ROCHE LUZ MARINA" (6) → Apellidos: HERRERA DE LA ROCHE, Nombres: LUZ MARINA

        if num_partes == 5:
            # 5 partes: "GALVIS IDARRAGA JAIME DE JESUS"
            # Estrategia: primeros 2 son apellidos, últimos 3 son nombres
            # Si la parte 3 (índice 3) es "DE", agrupar con la parte 4 para formar "DE JESUS"
            apellido_1 = partes[0]
            apellido_2 = partes[1]
            nombre_1 = partes[2]
            nombre_2 = f"{partes[3]} {partes[4]}"
        elif num_partes == 6:
            # 6 partes: "HERRERA DE LA ROCHE LUZ MARINA" o "VELASQUEZ VDA DE TORO AMANDA MALVINA"
            # Buscar patrón "DE LA", "DE LOS", "DEL", "VDA DE" para detectar apellido compuesto

            # Abreviaciones comunes de estado civil: VDA (Viuda), VDA. (Viuda), V. (Viuda)
            abreviaciones_estado = {"VDA", "VDA.", "V.", "V", "VDA DE"}

            # Verificar si hay "VDA DE" o "VDA. DE" (Viuda de)
            if (
                partes[1].upper().replace(".", "") == "VDA"
                and partes[2].upper() == "DE"
            ):
                # Formato: Apellido1 VDA DE Apellido2 Nombre1 Nombre2
                # Ejemplo: "VELASQUEZ VDA DE TORO AMANDA MALVINA"
                apellido_1 = partes[0]
                apellido_2 = f"{partes[1]} {partes[2]} {partes[3]}"
                nombre_1 = partes[4]
                nombre_2 = partes[5]
            elif partes[1].upper() == "DE" and partes[2].upper() == "LA":
                # Formato: Apellido1 DE LA Apellido2 Nombre1 Nombre2
                apellido_1 = partes[0]
                apellido_2 = f"{partes[1]} {partes[2]} {partes[3]}"
                nombre_1 = partes[4]
                nombre_2 = partes[5]
            elif partes[1].upper() == "DEL":
                # Formato: Apellido1 DEL Apellido2 Nombre1 Nombre2
                apellido_1 = partes[0]
                apellido_2 = f"{partes[1]} {partes[2]}"
                nombre_1 = partes[3]
                nombre_2 = f"{partes[4]} {partes[5]}"
            elif partes[2].upper() == "DE" and partes[3].upper() == "LA":
                # Formato alterno posible
                apellido_1 = partes[0]
                apellido_2 = f"{partes[1]} {partes[2]} {partes[3]} {partes[4]}"
                nombre_1 = partes[5]
                nombre_2 = ""
            elif partes[2].upper() == "DEL":
                # Formato alterno con DEL
                apellido_1 = partes[0]
                apellido_2 = f"{partes[1]} {partes[2]} {partes[3]}"
                nombre_1 = partes[4]
                nombre_2 = partes[5]
            elif (
                partes[2].upper().replace(".", "") == "VDA"
                and partes[3].upper() == "DE"
            ):
                # Formato alterno con VDA DE en posición diferente
                apellido_1 = partes[0]
                apellido_2 = f"{partes[1]} {partes[2]} {partes[3]} {partes[4]}"
                nombre_1 = partes[5]
                nombre_2 = ""
            else:
                # Sin patrón claro: primeros 2 apellidos, últimos 4 nombres
                # O primeros 4 apellidos, últimos 2 nombres
                # Probemos con primeros 2 apellidos, últimos 4 nombres
                apellido_1 = partes[0]
                apellido_2 = partes[1]
                nombre_1 = partes[2]
                nombre_2 = f"{partes[3]} {partes[4]} {partes[5]}"
        else:
            # 7+ partes: usar heurística simple
            # Buscar preposiciones para agrupar apellidos compuestos
            # Generalmente: primeros N-2 son apellidos, últimos 2 son nombres

            # Buscar desde el inicio hasta encontrar una secuencia que termine con preposición
            # y luego agrupar los apellidos
            indice_corte = num_partes - 2

            # Verificar si hay preposiciones en las primeras partes
            # Si encontramos "DE LA", "DE LOS", "DEL", "VDA DE", agrupar hasta ahí
            encontrado_preposicion = False
            for i in range(min(4, num_partes - 2)):
                if i < num_partes - 2:
                    # Buscar "VDA DE" o "VDA. DE" (Viuda de)
                    if i + 1 < num_partes - 2:
                        if (
                            partes[i].upper().replace(".", "") == "VDA"
                            and partes[i + 1].upper() == "DE"
                        ):
                            # Encontramos apellido compuesto con "VDA DE"
                            indice_corte = (
                                i + 3
                            )  # Incluir la palabra después de "VDA DE"
                            encontrado_preposicion = True
                            break
                    # Buscar "DE LA", "DE LOS", "DE LAS"
                    if i + 1 < num_partes - 2:
                        if partes[i].upper() == "DE" and partes[i + 1].upper() in {
                            "LA",
                            "LOS",
                            "LAS",
                        }:
                            # Encontramos apellido compuesto con "DE LA/LOS/LAS"
                            indice_corte = (
                                i + 3
                            )  # Incluir la palabra después de "DE LA/LOS/LAS"
                            encontrado_preposicion = True
                            break
                    # Buscar "DEL"
                    if partes[i].upper() == "DEL" and i + 1 < num_partes - 2:
                        # Encontramos apellido compuesto con "DEL"
                        indice_corte = i + 2  # Incluir la palabra después de "DEL"
                        encontrado_preposicion = True
                        break

            # Agrupar apellidos
            apellidos_parts = partes[:indice_corte]
            apellido_1 = apellidos_parts[0] if apellidos_parts else ""
            if len(apellidos_parts) > 1:
                apellido_2 = " ".join(apellidos_parts[1:])
            else:
                apellido_2 = ""

            # Últimas 2 palabras son nombres
            nombre_1 = partes[-2] if num_partes > 1 else ""
            nombre_2 = partes[-1] if num_partes > 0 else ""

    return nombre_1, nombre_2, apellido_1, apellido_2
