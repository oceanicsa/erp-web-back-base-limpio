import re
import time

from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

from ewoa.users.models import AppLabelEspanol, ModeloEspanol, PermissionEspanol
from ewoa.utils.extensions import traducir_con_google

# Mapeo de acciones de permisos en inglés a español (constante global)
PERMISSION_ACTIONS = {
    "add": "Crear",
    "view": "Ver",
    "change": "Actualizar",
    "delete": "Eliminar",
    "update": "Actualizar",
    "create": "Crear",
    "read": "Leer",
    "write": "Escribir",
}


class Command(BaseCommand):
    help = "Traduce todos los permisos existentes, app labels y modelos a español y los guarda en la base de datos"

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Forzar retraducción de permisos existentes, app labels y modelos",
        )

    def _separar_palabras_modelo(self, nombre_modelo):
        """
        Separa las palabras de un nombre de modelo técnico.
        Ejemplo: 'centrodecosto' -> 'centro de costo'
        """
        # Intentar separar por mayúsculas primero (camelCase)
        palabras = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)", nombre_modelo)

        if len(palabras) > 1:
            return " ".join(palabras).lower()

        # Si no hay mayúsculas, intentar separar por palabras comunes
        nombre_lower = nombre_modelo.lower()

        # Palabras comunes que aparecen en nombres de modelos
        palabras_separadoras = ["de", "tipo", "responsabilidad", "impuesto"]

        # Intentar separar por palabras separadoras
        for palabra in palabras_separadoras:
            if palabra in nombre_lower:
                # Dividir por la palabra separadora
                partes = nombre_lower.split(palabra, 1)
                if len(partes) == 2:
                    antes = partes[0].strip()
                    despues = partes[1].strip()
                    if antes and despues:
                        # Intentar separar también las partes antes y después si tienen más de 5 caracteres
                        if len(antes) > 5:
                            # Buscar punto de separación natural (transición consonante-vocal)
                            match = re.search(r"([a-z]{4,})([aeiou][a-z]+)$", antes)
                            if match:
                                antes = f"{match.group(1)} {match.group(2)}"
                        if len(despues) > 5:
                            match = re.search(r"^([aeiou][a-z]+)([a-z]{4,})", despues)
                            if match:
                                despues = f"{match.group(1)} {match.group(2)}"
                        resultado = f"{antes} {palabra} {despues}".strip()
                        return resultado

        # Patrones regex más específicos (deben ir después de la separación por palabras)
        patrones = [
            (
                r"^([a-z]{4,})de([a-z]{4,})$",
                r"\1 de \2",
            ),  # centrodecosto -> centro de costo
            (
                r"^([a-z]{3,})tipo([a-z]{4,})$",
                r"\1 tipo \2",
            ),  # diantipoimpuesto -> dian tipo impuesto
            (
                r"^([a-z]{3,})tipo([a-z]{2,})de([a-z]{4,})$",
                r"\1 tipo \2 de \3",
            ),  # diantipodeimpuesto -> dian tipo de impuesto
            (
                r"^([a-z]{3,})responsabilidad([a-z]{2,})$",
                r"\1 responsabilidad \2",
            ),  # dianresponsabilidad -> dian responsabilidad
        ]

        for patron, reemplazo in patrones:
            resultado = re.sub(patron, reemplazo, nombre_lower)
            if resultado != nombre_lower:
                return resultado

        # Si no se puede separar con patrones, usar algoritmo genérico
        resultado = self._separar_palabras_simple(nombre_lower)
        if resultado != nombre_lower:
            return resultado

        # Si no se puede separar, devolver tal cual
        return nombre_modelo

    def _separar_palabras_simple(self, texto):
        """
        Algoritmo completamente genérico para separar palabras.
        NO usa diccionarios ni palabras hardcodeadas, solo patrones lingüísticos.
        """
        if len(texto) <= 4:
            return texto

        texto_lower = texto.lower()

        # Si la palabra es corta (menos de 8 caracteres), NO separarla
        # Las palabras cortas en español raramente son compuestas
        if len(texto_lower) < 8:
            return texto

        palabras = []
        i = 0

        while i < len(texto_lower):
            resto = texto_lower[i:]

            # Si lo que queda es corto, tomarlo completo
            if len(resto) <= 7:
                palabras.append(resto)
                break

            # Algoritmo de separación solo para palabras largas (8+ caracteres)
            mejor_punto = None
            mejor_score = 0

            # Buscar desde 4 caracteres (mínimo razonable) hasta 8 (longitud típica máxima)
            for j in range(i + 4, min(i + 9, len(texto_lower) + 1)):
                palabra_actual = texto_lower[i:j]
                siguiente_char = texto_lower[j] if j < len(texto_lower) else None

                score = 0

                # Heurística 1: Longitud típica de palabra en español (4-7 caracteres)
                if 4 <= len(palabra_actual) <= 7:
                    score += 3

                # Heurística 2: Patrón CVC (consonante-vocal-consonante) al final
                # es muy común al final de palabras en español
                if len(palabra_actual) >= 3:
                    ultimos_3 = palabra_actual[-3:]
                    if (
                        ultimos_3[0] not in "aeiou"
                        and ultimos_3[1] in "aeiou"
                        and ultimos_3[2] not in "aeiou"
                    ):
                        score += 4

                # Heurística 3: Transición consonante-vocal fuerte sugiere inicio de nueva palabra
                if siguiente_char and siguiente_char in "aeiou":
                    if palabra_actual[-1] not in "aeiou":
                        score += 3

                # Heurística 4: Doble consonante al final es raro, sugiere fin de palabra
                if len(palabra_actual) >= 2:
                    if (
                        palabra_actual[-2] not in "aeiou"
                        and palabra_actual[-1] not in "aeiou"
                    ):
                        score += 1

                if score > mejor_score:
                    mejor_score = score
                    mejor_punto = j

            # Solo separar si el score es muy alto (>= 7) para evitar separaciones incorrectas
            # Esto asegura que solo separe cuando hay evidencia fuerte de que hay dos palabras
            if mejor_punto and mejor_score >= 7:
                palabras.append(texto_lower[i:mejor_punto])
                i = mejor_punto
            else:
                # Si no hay evidencia fuerte de separación, tomar la palabra completa
                palabras.append(resto)
                break

        resultado = " ".join(palabras)
        # Limpiar espacios múltiples
        resultado = re.sub(r"\s+", " ", resultado).strip()

        # Solo devolver si tenemos más de una palabra y es diferente
        if len(resultado.split()) > 1 and resultado != texto_lower:
            return resultado

        return texto

    def _obtener_nombre_modelo_legible(self, app_label, modelo):
        """
        Intenta obtener un nombre legible del modelo desde varias fuentes.
        """
        # 1. Intentar obtener el verbose_name del modelo Django
        try:
            content_type = ContentType.objects.get(app_label=app_label, model=modelo)
            modelo_class = content_type.model_class()
            if modelo_class and hasattr(modelo_class, "_meta"):
                verbose_name = modelo_class._meta.verbose_name
                if verbose_name and verbose_name != modelo:
                    return str(verbose_name)
        except Exception:
            pass

        # 2. Separar palabras del nombre técnico
        nombre_separado = self._separar_palabras_modelo(modelo)

        return nombre_separado

    def _combinar_accion_con_modelo(self, nombre_permiso, nombre_modelo_espanol):
        """
        Combina la acción del permiso con el nombre en español del modelo
        Ejemplo: "Can add log entry" + "Log de auditoría" → "Puede Crear Log de auditoría"
        """
        # Usar la constante global de acciones
        acciones = PERMISSION_ACTIONS

        # Verificar si el permiso tiene el formato "Can [acción] [modelo]"
        if nombre_permiso.startswith("Can "):
            resto = nombre_permiso[4:]  # Quitar "Can "
            partes = resto.split(" ", 1)  # Separar acción y resto

            if len(partes) == 2:
                accion = partes[0].lower()
                # Obtener la acción en español
                accion_espanol = acciones.get(accion, accion.title())

                # Combinar: "Puede [Acción] [Nombre del modelo]"
                return f"Puede {accion_espanol} {nombre_modelo_espanol}"

        # Si no tiene el formato esperado, devolver solo el nombre del modelo
        return nombre_modelo_espanol

    def _obtener_nombre_espanol_del_modelo(
        self, modelo_real, permiso, i, total_permisos
    ):
        """
        Toma el nombre en español del modelo si está definido, de lo contrario,
        traduce el permiso automáticamente.
        """
        try:
            # Obtener el descriptor de la propiedad
            nombre_espanol_descriptor = getattr(modelo_real, "nombre_espanol")

            # Si es una property, intentar crear una instancia temporal para acceder a su valor
            if hasattr(nombre_espanol_descriptor, "__get__"):
                try:
                    # Crear una instancia temporal del modelo para acceder a la property
                    instancia_temporal = modelo_real()
                    nombre_espanol_valor = getattr(instancia_temporal, "nombre_espanol")

                    nombre_traducido = self._combinar_accion_con_modelo(
                        permiso.name, nombre_espanol_valor
                    )

                    self.stdout.write(
                        f"✅ [{i}/{total_permisos}] Usando nombre_espanol del modelo: {nombre_traducido}"
                    )
                    return nombre_traducido
                except Exception as e:
                    self.stdout.write(
                        f"⚠️  [{i}/{total_permisos}] No se pudo crear instancia temporal: {e}, traduciendo automáticamente"
                    )
                    nombre_traducido = self.traducir_permiso(permiso)
                    self.stdout.write(
                        f"✅ [{i}/{total_permisos}] Traducido: {permiso.name} → {nombre_traducido}"
                    )
                    return nombre_traducido
            else:
                # No es una property, usar directamente
                nombre_espanol_valor = nombre_espanol_descriptor

                nombre_traducido = self._combinar_accion_con_modelo(
                    permiso.name, nombre_espanol_valor
                )

                self.stdout.write(
                    f"✅ [{i}/{total_permisos}] Usando nombre_espanol del modelo: {nombre_traducido}"
                )
                return nombre_traducido
        except Exception as e:
            self.stdout.write(
                f"⚠️  [{i}/{total_permisos}] Error obteniendo nombre_espanol: {e}"
            )
            # Fallback: traducir automáticamente
            nombre_traducido = self.traducir_permiso(permiso)
            self.stdout.write(
                f"✅ [{i}/{total_permisos}] Traducido (fallback): {permiso.name} → {nombre_traducido}"
            )
            return nombre_traducido

    def _traducir_app_labels(self, options):
        """Traduce todos los app labels únicos de los permisos"""
        self.stdout.write("\n📦 Iniciando traducción de app labels...")

        # Obtener todos los app labels únicos de los permisos
        app_labels_raw = list(
            Permission.objects.filter(content_type__isnull=False).values_list(
                "content_type__app_label", flat=True
            )
        )
        app_labels_set = set(app_labels_raw)
        app_labels_list = sorted(list(app_labels_set))

        total_apps = len(app_labels_list)
        self.stdout.write(f"📊 Total de app labels a procesar: {total_apps}")

        for i, app_label in enumerate(app_labels_list, 1):
            try:
                # Verificar si ya existe traducción
                traduccion_existente = AppLabelEspanol.objects.filter(
                    app_label=app_label
                ).first()

                if traduccion_existente and not options["force"]:
                    self.stdout.write(
                        f"⏭️  [{i}/{total_apps}] Saltando app label '{app_label}' (ya traducido)"
                    )
                    continue

                # Traducir el app label (common siempre es "Tablas")
                if app_label.lower() == "common":
                    nombre_traducido = "Tablas"
                else:
                    nombre_traducido = traducir_con_google(app_label)
                    # Capitalizar primera letra
                    nombre_traducido = nombre_traducido.capitalize()
                self.stdout.write(
                    f"✅ [{i}/{total_apps}] App label traducido: {app_label} → {nombre_traducido}"
                )

                # Crear o actualizar traducción
                AppLabelEspanol.objects.update_or_create(
                    app_label=app_label, defaults={"nombre_espanol": nombre_traducido}
                )

                time.sleep(0.1)

            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(
                        f"❌ [{i}/{total_apps}] Error con app label '{app_label}': {e}"
                    )
                )

        self.stdout.write(
            self.style.SUCCESS("✅ ¡Traducción de app labels completada!")
        )

    def _traducir_modelos(self, options):
        """Traduce todos los modelos únicos de los permisos"""
        self.stdout.write("\n📋 Iniciando traducción de modelos...")

        # Obtener todos los modelos únicos (app_label + model)
        modelos_raw = list(
            Permission.objects.filter(content_type__isnull=False).values_list(
                "content_type__app_label", "content_type__model"
            )
        )
        modelos_set = set(modelos_raw)
        modelos_list = sorted(list(modelos_set))

        total_modelos = len(modelos_list)
        self.stdout.write(f"📊 Total de modelos a procesar: {total_modelos}")

        for i, (app_label, modelo) in enumerate(modelos_list, 1):
            try:
                # Verificar si ya existe traducción
                traduccion_existente = ModeloEspanol.objects.filter(
                    app_label=app_label, modelo=modelo
                ).first()

                if traduccion_existente and not options["force"]:
                    self.stdout.write(
                        f"⏭️  [{i}/{total_modelos}] Saltando modelo '{app_label}.{modelo}' (ya traducido)"
                    )
                    continue

                # Intentar obtener nombre del modelo desde un permiso traducido
                permiso_ejemplo = Permission.objects.filter(
                    content_type__app_label=app_label, content_type__model=modelo
                ).first()

                nombre_traducido = None

                if permiso_ejemplo and hasattr(permiso_ejemplo, "traduccion_espanol"):
                    # Extraer el nombre del modelo del permiso traducido
                    nombre_completo = permiso_ejemplo.traduccion_espanol.nombre_espanol
                    # Remover las acciones comunes al inicio
                    acciones_prefijos = (
                        "Puede Crear ",
                        "Puede Ver ",
                        "Puede Actualizar ",
                        "Puede Eliminar ",
                        "Puede Leer ",
                        "Puede Escribir ",
                    )
                    for prefijo in acciones_prefijos:
                        if nombre_completo.startswith(prefijo):
                            nombre_traducido = nombre_completo[len(prefijo) :]
                            break

                # Si no se pudo extraer, intentar obtener verbose_name del modelo Django
                if not nombre_traducido:
                    try:
                        from django.contrib.contenttypes.models import ContentType

                        content_type = ContentType.objects.get(
                            app_label=app_label, model=modelo
                        )
                        modelo_class = content_type.model_class()
                        if modelo_class and hasattr(modelo_class, "_meta"):
                            verbose_name = modelo_class._meta.verbose_name
                            if verbose_name:
                                nombre_traducido = str(verbose_name)
                                # Capitalizar primera letra de cada palabra
                                palabras = nombre_traducido.split()
                                palabras_capitalizadas = [
                                    palabra.capitalize() for palabra in palabras
                                ]
                                nombre_traducido = " ".join(palabras_capitalizadas)
                    except Exception:
                        pass

                # Si aún no hay traducción, obtener nombre legible y traducir
                if not nombre_traducido:
                    nombre_legible = self._obtener_nombre_modelo_legible(
                        app_label, modelo
                    )
                    nombre_traducido = traducir_con_google(nombre_legible)
                    # Capitalizar primera letra de cada palabra
                    palabras = nombre_traducido.split()
                    palabras_capitalizadas = [
                        palabra.capitalize() for palabra in palabras
                    ]
                    nombre_traducido = " ".join(palabras_capitalizadas)

                self.stdout.write(
                    f"✅ [{i}/{total_modelos}] Traducido: {app_label}.{modelo} → {nombre_traducido}"
                )

                # Crear o actualizar traducción
                ModeloEspanol.objects.update_or_create(
                    app_label=app_label,
                    modelo=modelo,
                    defaults={"nombre_espanol": nombre_traducido},
                )

                time.sleep(0.1)

            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(
                        f"❌ [{i}/{total_modelos}] Error con modelo '{app_label}.{modelo}': {e}"
                    )
                )

        self.stdout.write(self.style.SUCCESS("✅ ¡Traducción de modelos completada!"))

    def handle(self, *args, **options):
        self.stdout.write("🚀 Iniciando traducción completa...")

        # 1. Traducir app labels primero
        self._traducir_app_labels(options)

        # 2. Traducir modelos
        self._traducir_modelos(options)

        # 3. Traducir permisos
        self.stdout.write("\n🔐 Iniciando traducción de permisos existentes...")

        permisos = Permission.objects.all()
        total_permisos = permisos.count()

        self.stdout.write(f"📊 Total de permisos a procesar: {total_permisos}")

        for i, permiso in enumerate(permisos, 1):
            try:
                # Verificar si ya existe traducción
                traduccion_existente = PermissionEspanol.objects.filter(
                    permission=permiso
                ).first()

                if traduccion_existente and not options["force"]:
                    self.stdout.write(
                        f"⏭️  [{i}/{total_permisos}] Saltando {permiso.name} (ya traducido)"
                    )
                    continue

                content_type = permiso.content_type
                nombre_traducido = None

                if content_type:
                    # Obtener el modelo real
                    modelo_real = content_type.model_class()

                    if modelo_real and hasattr(modelo_real, "nombre_espanol"):
                        # Si el modelo tiene nombre_espanol, intentar usarlo
                        nombre_traducido = self._obtener_nombre_espanol_del_modelo(
                            modelo_real, permiso, i, total_permisos
                        )
                    else:
                        # Intentar usar la traducción del modelo persistida
                        modelo_traducido = ModeloEspanol.objects.filter(
                            app_label=content_type.app_label, modelo=content_type.model
                        ).first()

                        if modelo_traducido and modelo_traducido.nombre_espanol:
                            # Usar el nombre del modelo traducido y combinar con la acción
                            nombre_traducido = self._combinar_accion_con_modelo(
                                permiso.name, modelo_traducido.nombre_espanol
                            )
                            self.stdout.write(
                                f"✅ [{i}/{total_permisos}] Usando modelo traducido: {nombre_traducido}"
                            )
                        else:
                            # Traducir automáticamente
                            nombre_traducido = self.traducir_permiso(permiso)
                            self.stdout.write(
                                f"✅ [{i}/{total_permisos}] Traducido: {permiso.name} → {nombre_traducido}"
                            )
                else:
                    # Fallback: traducir automáticamente
                    nombre_traducido = self.traducir_permiso(permiso)
                    self.stdout.write(
                        f"✅ [{i}/{total_permisos}] Traducido (fallback): {permiso.name} → {nombre_traducido}"
                    )

                # Crear o actualizar traducción
                PermissionEspanol.objects.update_or_create(
                    permission=permiso, defaults={"nombre_espanol": nombre_traducido}
                )

                time.sleep(0.1)

            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(
                        f"❌ [{i}/{total_permisos}] Error con {permiso.name}: {e}"
                    )
                )

        self.stdout.write(
            self.style.SUCCESS(
                "🎉 ¡Traducción completa de permisos, app labels y modelos completada!"
            )
        )

    def traducir_permiso(self, permiso):
        """Traduce el nombre del permiso a español usando lógica inteligente"""
        # Si es un objeto Permission, obtener el nombre
        if hasattr(permiso, "name"):
            nombre_permiso = permiso.name
        else:
            nombre_permiso = str(permiso)

        # Usar la constante global de acciones
        acciones = PERMISSION_ACTIONS

        # Si empieza con "Can ", extraer las partes
        if nombre_permiso.startswith("Can "):
            resto = nombre_permiso[4:]  # Quita "Can "
            partes = resto.split(" ", 1)  # Divide en 2: [accion, resto]

            if len(partes) == 2:
                accion = partes[0]  # "view", "add", etc.
                resto_texto = partes[1]  # "log entry", "user", etc.

                # Traducir solo la acción usando el mapeo
                accion_traducida = acciones.get(accion.lower(), accion.title())

                # Traducir solo el resto del texto con Google
                resto_traducido = traducir_con_google(resto_texto)

                # Reconstruir: "Can" + acción_traducida + resto_traducido
                return f"Puede {accion_traducida} {resto_traducido}"

        # Si no empieza con "Can", traducir todo con Google
        return traducir_con_google(nombre_permiso)
