### Importador Para tabla específica.

Back:

- Asumiendo que tengo ya el modelo.
# Parte 1: Crear modelo
1. Si la tabla solo tiene campos de Codigo y Descripcion:
  - ir a importer.models.generic y agregar en `ImportChoicesCodeDescription` y `ImportarCodigoDescripcion._TABLE_MODEL_MAPPING` (Si no existe ahi). Seguir a parte 2. La parte 3 y 4 no son necesarias.
2. Crear modelo de importación. En importer.models.core. Basarse en uno existente.
    1. Debe heredar ImportModelInterface.
    2. Los campos son iguales al original, menos los FKs. Para foreign keys, usar {campo}_codigo
    3. Ajustar `__str__`: Usar nombre de la clase
    4. Ajustar `destination_model`: Retornar el modelo original
    5. Ajustar `obtener_campos_con_valor`.
        1. Si el campo es FK, usar `load_foreign_key`.
        2. Si no existe la opcion en `ForeignKeyTables`, agregarla
        3. Las llaves deben coincidir con los campos de la tabla original, en los valores debe usar los campos de la tabla de importación.
3. En el modelo original:
    1. Si el modelo original no hereda de `CodigoDescripcion` (importa directamente de `models.Model`) cambiar a `ModeloImportableExportable`
    2. Implementar `obtener_columnas_exportar`.
        1. Copiar de algun otro modelo.
        2. Importar referencias faltantes.
        3. Para cada campo Definir `ExportarColumnaProp`.
        4. Para foreign keys, usar `{campo}.codigo` como llave.
        5. Poner un titulo con primera letra en mayuscula y tildes.
        6. Si el campo es fecha, agregar parametro `es_fecha=True`.
        7. La suma de ancho_porcentaje debe ser 100. Dar mas espacio a descripciones.
    3. Implementar `obtener_campos_importar`.
        1. Copiar de algun otro modelo.
        2. Importar referencias faltantes.
        3. Para cada campo Definir `CampoDescripcionTipoImportar`.
        4. Usar mismos titulos y llaves, con excepcion de los campos de FK.
        5. Para foreign keys, usar `{campo}_codigo` como llave.
        6. Definir los tipos de acuerdo al modelo: `str`, `int`, `Decimal`, `date` o `bool`.

# Parte 2: Viewsets. 
1. Identificar viewset del modelo: Buscar `class {Modelo}ViewSet`. 
2. Asegurarse que herede de `CustomModelViewSet`.
3. Agregar:  `import_model = ImportarCore{Modelo}`
4. Si la tabla  tiene **SOLO** campos de Codigo y Descripcion:
  Agregar `import_table = ImportChoicesCodeDescription.{nombre_tabla}`
5. Copiar los siguientes metodos, reemplazando el permiso y el modelo.


```python
    # 1. Exportar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_{modelo}"], methods=["GET"])
        ],
    )
    def exportar(self, request):
        return exportar_desde_request(request, {Modelo})

    # 2. Campos importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_{modelo}"], methods=["GET"])
        ],
    )
    def obtener_campos_importar(self, request):
        return self._get_campos_importar(request)

    # 3. Excel con campos para importar.
    @action(
        detail=False,
        methods=["get"],
        permission_classes=[
            get_dynamic_permissions(["core.view_{modelo}"], methods=["GET"])
        ],
    )
    def obtener_excel_base_importar(self, request):
        return self._get_excel_base_importar(request)

    # 4. Importar.
    @action(
        detail=False,
        methods=["post"],
        permission_classes=[
            get_dynamic_permissions(["core.add_{modelo}"], methods=["POST"])
        ],
    )
    def importar(self, request):
        return self._importar(request)
```

6. Probar desde el api las opciones de exportar, obtener_campos_importar y obtener_excel_base_importar. Desde el boton de Extra Actions
    1. Probar exportar (pdf). Debe generar un pdf con los datos de la tabla.
    2. Probar exportar (excel), agregando `?tipo=excel` en el url. Debe descargar con todos los datos de la tabla.
    3. Probar obtener_campos_importar. Debe retornar un json con los campos a importar.
    4. Probar obtener_excel_base_importar. Debe descargar un archivo excel con los campos a importar.



## Parte 3
Correr migraciones.
```bash
docker-compose -f local.yml run django python manage.py makemigrations
docker-compose -f local.yml run django python manage.py migrate
```


# Parte 4: Pruebas
1. En `importer.tests.test_core` agregar clase de pruebas: `Test{NombreModelo}`. Basarse en una existente.
2. Ajustar nombre de la case y marca de pruebas por una unica:`@pytest.mark.importer{modelo}`
3. Prueba de obtener propiedades: `test_cuando_se_obtienen_las_propiedades_entonces_son_las_esperadas`.
    1. Crear instancia de modelo de importacion.
    2. Definir campos esperados.[]
    3. comparar con los campos obtenidos. 
4. Prueba excel: `cuando_se_importa_de_excel_entonces_se_crean_las_instancias_esperadas` (Crear excel para este, basado en el que general el API).
    1. Copiar excel en ewoa/importer/tests/test_files, agregar casos de prueba variados.
    2. Ajustar `import_model` por el modelo de importacion.
    3. Cambiar instancias esperadas por el Modelo original, ajustar los campos esperados, deben ser igual a los del excel.
    4. Comparar en el for cada uno de los campos esperados.
5. Quitar marca de pruebas de la clase de pruebas.
6. Correr pruebas: `docker-compose -f local.yml run django coverage run -m pytest -s -k {marca}`

# Parte 5. Commit
1. Agregar cambios al commit: `git add -u`
2. Agregar archivo de migraciones y de excel al commit: `git add ewoa/importer`
3. Hacer commit: `git commit -m "Se agrega importador y exportador para {modelo}".`

Front:

- Agregar nombre y ruta en las opciones de ImporterService. El nombre de tabla de coincidir con el de ImportChoicesCodeDescription
- Crear nuevo componente en importer, utilizando DynamicForm
