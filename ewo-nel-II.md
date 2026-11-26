EWO NEL II

El envío que ya opera en este proyecto llega a la DIAN solo por FacLatam. La rama de TFHKA (The Factory) queda fuera. Abajo está el prompt para pegarlo en el proyecto EWO, con la carpeta `oceanicipc` cargada como contexto.

## Cómo usarlo

1. En el proyecto EWO, añade `oceanicipc` como carpeta de contexto (o ábrelo en el mismo workspace).
2. Pega el prompt. No hace falta copiar código: el prompt señala los archivos de referencia y qué debe adaptarse a las tablas de nómina de EWO.

```text
Implementa en este proyecto (EWO) el envío de nómina electrónica a la DIAN
usando únicamente el operador FacLatam. La referencia que ya opera está en
el proyecto oceanicipc. Léela y reutiliza el contrato y el flujo de FacLatam.
No implementes envío por TFHKA / The Factory.

## Qué copiar como comportamiento y qué no copiar

La capa de tablas de nómina de EWO es distinta. No copies modelos, consultas
ni nombres de columnas de oceanicipc. Primero inventaría las tablas, modelos
y servicios de nómina que ya existan en EWO y mapea cada dato al JSON de
FacLatam.

No portes nada de:
- ocprocesos/fact_electronica/utils/nomina/api_tfhka_nomina/
- la rama `if self.operador.es_tfhka` de nel_enviar.py
- los campos tokenEnterprise, tokenPassword e idSoftware de NominaData
  (son del request de TFHKA)

En oceanicipc, nomina_info.py arma un diccionario intermedio pensado para
TFHKA (`objNomina`, claves en español). INFO_NOMINA_FACLATAM lo traduce al
JSON de FacLatam. En EWO no hace falta ese diccionario intermedio: lee las
tablas de EWO y construye directo el JSON que produce
INFO_NOMINA_FACLATAM.obtener_estructura_faclatam. Ese JSON es el contrato.

## Archivos de referencia (solo lectura, en oceanicipc)

Orquestación:
- ocprocesos/fact_electronica/utils/nomina/nel_enviar.py
  Clase NominaEnviarDocumentos. Flujo: validar operador, cargar documentos
  del proceso, validar cada uno, armar datos, enviar, persistir respuesta
  o error.

Contrato JSON FacLatam (fuente de verdad de campos, catálogos y reglas):
- ocprocesos/fact_electronica/utils/nomina/api_FacLatam_nomina/nomina_info_faclatam.py
  Clase INFO_NOMINA_FACLATAM.

De dónde salen hoy los datos (solo para entender el significado de cada
campo; el origen en EWO será otro):
- ocprocesos/fact_electronica/utils/nomina/nomina_info.py
  Clase NominaData. Ignora _set_info_operador.

Cliente HTTP, reintentos y consulta:
- ocprocesos/fact_electronica/utils/nomina/api_FacLatam_nomina/enviar_nomina.py
  Clase API_FACLATAM_NOMINA.
- ocprocesos/fact_electronica/utils/nomina/api_FacLatam_nomina/api_faclatam_nomina.py
  Clase FaclatamRequestNomina.
- ocprocesos/fact_electronica/utils/nomina/api_FacLatam_nomina/extraer_respuesta.py
  Clase FaclatamExtractorRespuesta.
- ocprocesos/fact_electronica/utils/nomina/api_FacLatam_nomina/consultar_documento.py
  Clase FaclatamConsultarDocumento.

Resultado y estados:
- ocprocesos/fact_electronica/utils/nomina/nomina_doc_datos.py
  Clase RespuestaEnviar.
- ocprocesos/fact_electronica/utils/nomina/nomina_doc_estado.py
  Clase NominaDocumentoEstado.
- ocprocesos/fact_electronica/utils/nomina/nomina_constantes.py

También revisa, si EWO ya tiene equivalente, el operador tecnológico de
nómina (URL, token Bearer, flag FacLatam), la empresa emisora, el id de
municipio de FacLatam (Ciudad.faclatamid), el ambiente
producción/habilitación, el set de pruebas y el control de folios.

## Flujo a implementar

1. Verificar que haya operador de nómina FacLatam con URL y token.
   Validar el token antes de enviar (en oceanicipc:
   validar_token_operador_faclatam(..., es_nomina=True)).
2. Cargar los documentos del proceso que estén sin enviar.
3. Por cada documento:
   - Si el estado no es "sin enviar", registrar log y no enviarlo.
   - Si no es nota de eliminación y no tiene detalles, registrar log y
     no enviarlo. La nota de eliminación sí se envía sin detalles.
   - Armar el JSON FacLatam desde las tablas de EWO.
   - Si el armado falla, persistir estado error (código de respuesta "9")
     y el mensaje, y seguir con el siguiente documento.
   - Enviar y persistir la respuesta.
4. Devolver cuántos se procesaron y cuántos no.

## Contrato del JSON FacLatam

Documento soporte (nómina individual):
- type_document_id = 9
- prefix, consecutive (el número, no el consecutivo interno del documento)
- payroll_period_id: 1 semanal, 2 decenal, 3 catorcenal, 4 quincenal,
  5 mensual
- establecimiento: establishment_name, establishment_address,
  establishment_phone, establishment_municipality (id FacLatam de la
  ciudad, no el código DANE), establishment_email
- period: admision_date, settlement_start_date, settlement_end_date,
  worked_time, issue_date y, si aplica, retirement_date
- worker_code
- worker: type_worker_id, sub_type_worker_id,
  payroll_type_document_identification_id, municipality_id,
  type_contract_id, high_risk_pension, identification_number, surname,
  second_surname, first_name, address, integral_salarary (conservar ese
  nombre de campo, aunque esté mal escrito), salary
- payment: payment_method_id, bank_name, account_type, account_number
- payment_dates
- accrued y deductions, con los mismos nombres y reglas de
  nomina_info_faclatam.py (devengados, horas extra, EPS, pensión, fondo
  de solidaridad, sindicatos, sanciones, libranzas y el resto de conceptos
  que ya mapea esa clase)

Nota de ajuste:
- type_document_id = 10
- type_note = "1" reemplazo, "2" eliminación
- predecessor: documento referenciado (prefijo, consecutivo, CUNE, fecha)
- Reemplazo: predecessor más el cuerpo completo (period, worker, payment,
  accrued, deductions) del documento nuevo.
- Eliminación: solo type_note, predecessor y period tomado del documento
  referenciado. No enviar worker, payment, accrued ni deductions.
- Si la nota no tiene documento referenciado, fallar el armado y registrar
  error. No enviar.

Catálogos de tipo de trabajador, subtipo, tipo de documento, tipo de
contrato, medio de pago, horas extra y conceptos de devengo/deducción:
usar los mismos códigos que traducen los métodos _set_* de
nomina_info_faclatam.py. Si un código de EWO no tiene equivalencia,
fallar ese documento con un mensaje explícito. No inventar códigos.

Importes con dos decimales, como formatear_numero_2dec.

## HTTP

Base: {url_nomina}/api/ubl2.1/
Header: Content-Type y Accept application/json, Authorization Bearer {token}.

- Nómina individual: POST payroll
  En habilitación: POST payroll/{set_de_pruebas}
- Nota de ajuste: POST payroll-adjust-note
  En habilitación: POST payroll-adjust-note/{set_de_pruebas}
- Consulta por zipkey: POST status/zip/{zipkey}
  body: {"sendmail": false, "sendmailtome": false, "is_payroll": true}
- Consulta por CUNE: POST status/document/{cune}
  body: {"sendmail": false, "atacheddocument_name_prefix": "", "is_payroll": true}

Antes de enviar:
- Si no hay ambiente de nómina configurado, abortar.
- En habilitación exigir set de pruebas.
- En producción exigir folios disponibles. No consumir folio en
  habilitación. Al persistir un envío FacLatam en producción, asignar el
  folio igual que NominaDocumentoEstado._establecer_id_folio_asignado.

La respuesta a veces no es JSON puro: si el cuerpo trae texto antes del
primer "{", recortar desde ahí. Si FacLatam devuelve solo el ResponseDian,
envolverlo como
{"message": "generada con éxito", "ResponseDian": <json>}.
Esa envoltura es la que usa el extractor.

## Interpretación de la respuesta

Clase de resultado equivalente a RespuestaEnviar:
enviado, en_espera_validacion, procesado_anteriormente,
response_respuesta, response_fecha_hora, response_resultado,
response_mensaje, trackid (zipkey), cune, reglas_rechazo,
reglas_notificacion, request, response, xml.

Detectar el tipo de sobre DIAN y leer las mismas rutas que
FaclatamExtractorRespuesta:
- GetStatusZipResponse: consulta por zipkey
- SendNominaSyncResponse: envío síncrono
- SendTestSetAsyncResponse: envío asíncrono (zipkey + cune)
- GetStatusResponse: consulta por CUNE (XML en XmlBase64Bytes, CUNE en
  cufecude)

IsValid == "true" significa autorizado. Guardar el XML decodificando el
base64. Si el mensaje es "Batch en proceso de validación." o llega zipkey
sin IsValid, marcar en espera de validación.

Si el message no contiene "generada con éxito", es error de FacLatam.
Adjuntar errors.type_document_id y errors.consecutive.
Si message es "Server Error", agregar que se revise el JSON o que el
software esté registrado para nómina (pin, identificador).
Si aparece "worker.type worker id es inválido", agregar que se revise el
tipo de cotizante.

Después del POST:
- Si no quedó autorizado y está en espera de validación: consultar por
  zipkey hasta 6 veces, con espera de 10 segundos entre intentos (evitar
  HTTP 429). Cortar si queda autorizado o si las reglas de rechazo
  contienen "Documento procesado anteriormente".
- Si fue procesado anteriormente: consultar por CUNE. Si la consulta por
  CUNE también dice procesado anteriormente, obtener el CUNE real con el
  mismo criterio de FaclatamConsultarDocumento.scrap_for_cune
  (catálogo DIAN de producción o habilitación, span.cufe-text) y volver a
  consultar por ese CUNE. Si esa consulta autoriza, guardar ese CUNE.
- Conservar trackid y cune del envío original cuando la consulta no los
  traiga.

## Persistencia

Traducir la respuesta a los estados que ya use EWO, con este significado:
- autorizado -> enviado
- en espera de validación y hay trackid -> pendiente de autorización
- cualquier otro caso -> error

Guardar, con los mismos límites que oceanicipc cuando el campo exista:
response_respuesta (20), response_resultado (50), response_mensaje (4000),
trackid, reglas de rechazo y de notificación, cune, XML, request, response,
operador y fecha/hora. Registrar un log por documento:
"Envio: {respuesta} - {mensaje}" o "Envio: {error}".
Un documento con error no debe abortar el lote.

## Forma de trabajar

1. Localiza en EWO modelos de nómina, empleado, conceptos, empresa,
   operador, folios y ambiente. Escribe el mapa campo EWO -> campo JSON
   FacLatam antes de codificar. Si un dato obligatorio no existe, detente
   y pregunta; no inventes columnas.
2. Implementa el armado del JSON, el cliente HTTP, el extractor, la
   consulta y la persistencia separados, como en oceanicipc.
3. Cubre con pruebas de unidad, sin llamar a FacLatam:
   - nómina individual
   - nota de reemplazo con predecessor
   - nota de eliminación sin worker/payment/accrued/deductions y con
     period del documento referenciado
   - documento ya enviado o sin detalles
   - respuesta autorizada, en espera (zipkey), rechazo, procesado
     anteriormente y error de armado
4. No cambies el flujo de otros documentos electrónicos (factura, documento
   soporte) salvo que compartan operador, folios o ambiente y el cambio sea
   necesario para nómina.
```

El punto que más conviene fijar en EWO es el contrato de salida: el JSON de `INFO_NOMINA_FACLATAM`, más el ciclo de envío, consulta por zipkey/CUNE y estados de `API_FACLATAM_NOMINA`. El diccionario intermedio de `NominaData` existe para alimentar también a TFHKA; en EWO se puede ir de las tablas propias directo a ese JSON.