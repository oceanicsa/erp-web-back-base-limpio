EWO NEL I

El envío a la DIAN pasa solo por FacLatam. El proceso toma los documentos de nómina de un `ProcesoUUID`, arma el JSON del operador, lo envía y guarda el estado. Un fallo de un documento no detiene el lote; un fallo del operador sí aborta todo el proceso.

## Punto de entrada

`Procesos.procesar_metodo_enviar_nomina` instancia `NominaEnviarDocumentos` y llama `enviar(parametros["ProcesoUUID"])`.

```525:527:ocprocesos/fact_electronica/utils/procesos.py
    def procesar_metodo_enviar_nomina(self, parametros):
        envio_nomina = NominaEnviarDocumentos()
        envio_nomina.enviar(parametros["ProcesoUUID"])
```

Los documentos ya deben existir en `NominaElectronica` con ese `proceso_uuid` y `estado_envio = 0` (sin enviar). Este proceso no liquida ni crea la nómina.

## Capas

| Capa | Clase | Archivo | Responsabilidad |
|---|---|---|---|
| Orquestación | `NominaEnviarDocumentos` | `nel_enviar.py` | Operador, lote, validación, despacho y conteo |
| Datos internos | `NominaData` | `nomina_info.py` | Lee tablas y arma `objNomina` + `info_adicional` |
| Contrato FacLatam | `INFO_NOMINA_FACLATAM` | `nomina_info_faclatam.py` | Traduce `objNomina` al JSON del API |
| Envío | `API_FACLATAM_NOMINA` | `enviar_nomina.py` | POST, reintentos y consulta por CUNE |
| HTTP | `FaclatamRequestNomina` | `api_faclatam_nomina.py` | URL, Bearer, ambiente, folios, set de pruebas |
| Respuesta | `FaclatamExtractorRespuesta` | `extraer_respuesta.py` | Interpreta el sobre de la DIAN |
| Consulta | `FaclatamConsultarDocumento` | `consultar_documento.py` | `status/zip` y `status/document` |
| Estado | `NominaDocumentoEstado` | `nomina_doc_estado.py` | Persiste estado, CUNE, XML, request y log |
| DTO | `RespuestaEnviar` | `nomina_doc_datos.py` | Objeto que viaja entre envío y persistencia |
| Pendientes | `NominaConsultarDocumento` | `nel_consultar.py` | Reconsulta lo que quedó en espera |

`NominaData` sigue armando un diccionario con claves en español. FacLatam no lo recibe: `INFO_NOMINA_FACLATAM` lo convierte. Para mantener el envío hay que tocar las dos capas en el mismo orden.

```mermaid
sequenceDiagram
    participant P as Procesos
    participant E as NominaEnviarDocumentos
    participant D as NominaData
    participant F as INFO_NOMINA_FACLATAM
    participant A as API_FACLATAM_NOMINA
    participant H as FacLatam / DIAN
    participant S as NominaDocumentoEstado

    P->>E: enviar(proceso_uuid)
    E->>E: operador, token, URL
    loop cada NominaElectronica del UUID
        E->>E: estado sin enviar y con detalles
        E->>D: load_nomina_data
        D-->>E: objNomina + info_adicional
        E->>F: obtener_estructura_faclatam
        F-->>E: JSON FacLatam
        E->>A: enviar
        A->>H: POST payroll o payroll-adjust-note
        H-->>A: ResponseDian
        opt en espera de validación
            A->>H: POST status/zip hasta 6 veces
        end
        opt procesado anteriormente
            A->>H: POST status/document por CUNE
        end
        A-->>E: RespuestaEnviar
        E->>S: registrar_respuesta o registrar_error
    end
```

## Qué aborta el lote

`_verificar_operador` corre antes del ciclo. Si falla, no se envía ningún documento:

- No hay fila en `INP_OperadoresTecnologicos` con `PredeterminadoNomina = 1`.
- `tokennomina` o `tokenpasswordnomina` vacíos. FacLatam solo usa `tokennomina` como Bearer; la puerta igual exige los dos.
- `urlnomina` vacía.
- El operador de nómina predeterminado debe cumplir `es_faclatam` (`operador == 3`). En ese caso se llama `validar_token_operador_faclatam(..., es_nomina=True)`. Si la configuración apaga esa validación, el método retorna sin hacer nada. Si falla, la excepción lleva el prefijo `Faclatam validacion:`.

Tampoco hay lote si no existe ninguna `NominaElectronica` con ese `proceso_uuid`.

## Qué se evalúa en cada documento

`_verificar_nomina`:

- `estado_envio` distinto de `0`: log `El estado del documento es diferente de sin enviar` y se cuenta como no procesado. No se reenvía un enviado, un pendiente ni un error.
- Si no es nota de eliminación y no tiene filas en `NominaElectronicaDetalle`: log `El documento no tiene detalles registrados`. La eliminación sí se envía sin detalles.

Si `NominaData.load_nomina_data` devuelve falso, se guarda el error y se sigue con el siguiente. Una excepción al armar el JSON de FacLatam o al enviarlo también se guarda en ese documento y el lote continúa.

## Tablas involucradas

### 1. NOM_NOMINAELECTRONICA
Cabecera de las nominas electrónicas. Cada registro es una nomina electrónica de un empleado.

| Columna                      | Tipo de dato          | Predeterminado | Descripción                                                                                                    |
| ---------------------------- | --------------------- | -------------- | -------------------------------------------------------------------------------------------------------------- |
| `ID`                         | `NUMBER(10,0)`        | `0`            | Identificador único de la tabla.                                                                               |
| `ANIO`                       | `NUMBER(5,0)`         | `0`            | Año.                                                                                                           |
| `MES`                        | `NUMBER(5,0)`         | `0`            | Mes.                                                                                                           |
| `EMPLEADOID`                 | `NUMBER(10,0)`        | `0`            | Identificador del empleado.                                                                                    |
| `ESTADOENVIO`                | `NUMBER(3,0)`         | `0`            | `0` = Sin enviar, `1` = Enviado OK, `9` = Enviado Error.                                                       |
| `TIPODOCUMENTO`              | `NUMBER(3,0)`         | `0`            | `0` = Nómina, `1` = Nota de ajuste, `2` = Nota de eliminación.                                                 |
| `PREFIJO`                    | `VARCHAR2(5 CHAR)`    | —              | Prefijo del documento.                                                                                         |
| `NUMERO`                     | `NUMBER(10,0)`        | —              | Número del documento.                                                                                          |
| `CONSECUTIVO`                | `VARCHAR2(50 CHAR)`   | —              | Consecutivo del documento.                                                                                     |
| `RANGONUMERACION`            | `VARCHAR2(50 CHAR)`   | —              | Consecutivo desde el que comienza la serie del documento.                                                      |
| `PERIODO`                    | `NUMBER(3,0)`         | `NULL`         | Período.                                                                                                       |
| `NOMINAREFERENCIADAID`       | `NUMBER(10,0)`        | `0`            | Identificador de la nómina referenciada.                                                                       |
| `TOTALDEVENGADOS`            | `NUMBER`              | `0`            | Total de devengados.                                                                                           |
| `TOTALDEDUCCIONES`           | `NUMBER`              | `0`            | Total de deducciones.                                                                                          |
| `TOTALNETO`                  | `NUMBER`              | `0`            | Total neto.                                                                                                    |
| `CONNOTAPORREALIZAR`         | `NUMBER(3,0)`         | `NULL`         | Indicador relacionado con nota por realizar.                                                                   |
| `FECHAINGRESO`               | `DATE`                | `01/01/2000`   | Fecha de ingreso.                                                                                              |
| `FECHARETIRO`                | `DATE`                | `01/01/2000`   | Fecha de retiro.                                                                                               |
| `TIPODECONTRATO`             | `NUMBER(3,0)`         | `NULL`         | `1` = Fijo, `2` = Indefinido, `3` = Obra o labor, `4` = Ocasional, `5` = Aprendizaje, `6` = Práctica/Pasantía. |
| `EMPLEADOCIUDAD`             | `VARCHAR2(5 CHAR)`    | —              | Ciudad del empleado.                                                                                           |
| `EMPLEADODIRECCION`          | `VARCHAR2(100 CHAR)`  | —              | Dirección del empleado.                                                                                        |
| `TIENESALARIOINTEGRAL`       | `NUMBER(3,0)`         | `0`            | `0` = No, `1` = Sí.                                                                                            |
| `SUELDO`                     | `NUMBER`              | —              | Sueldo del empleado.                                                                                           |
| `TIPOCOTIZANTE`              | `VARCHAR2(2 CHAR)`    | —              | Tipo de cotizante.                                                                                             |
| `SUBTIPOCOTIZANTE`           | `VARCHAR2(2 CHAR)`    | —              | Subtipo de cotizante.                                                                                          |
| `ALTORIESGOPENSION`          | `NUMBER(3,0)`         | `0`            | `0` = No, `1` = Sí.                                                                                            |
| `TIEMPOLABORADO`             | `NUMBER(5,0)`         | `NULL`         | Tiempo laborado.                                                                                               |
| `FECHALIQUIDACIONINICIO`     | `DATE`                | `01/01/2000`   | Fecha inicial de liquidación.                                                                                  |
| `FECHALIQUIDACIONFIN`        | `DATE`                | `01/01/2000`   | Fecha final de liquidación.                                                                                    |
| `FECHASDEPAGO`               | `VARCHAR2(100 CHAR)`  | —              | Fechas de pago separadas por coma, en formato `YYYY-MM-DD`.                                                    |
| `FECHAHORADECREACION`        | `DATE`                | `01/01/2000`   | Fecha y hora de creación.                                                                                      |
| `FECHAHORAENVIO`             | `DATE`                | `01/01/2000`   | Fecha y hora del último proceso de envío.                                                                      |
| `USUARIOENVIO`               | `VARCHAR2(10 CHAR)`   | —              | Usuario que realizó el envío.                                                                                  |
| `CUNE`                       | `VARCHAR2(100 CHAR)`  | —              | Código Único de Documento Soporte de Pago de Nómina Electrónica.                                               |
| `VERSIONIPC`                 | `VARCHAR2(20 CHAR)`   | —              | Versión del aplicativo IPC que realizó el proceso.                                                             |
| `OPERADORID`                 | `NUMBER(10,0)`        | —              | Operador utilizado para enviar el documento.                                                                   |
| `FOLIOASIGNADOID`            | `NUMBER(10,0)`        | —              | Folio asignado al enviar a la DIAN (FacLatam).                                                                 |
| `PROCESOUUID`                | `VARCHAR2(40 CHAR)`   | —              | Identificador asignado para procesamiento en bloque.                                                           |
| `RESPONSERESPUESTA`          | `VARCHAR2(20 CHAR)`   | —              | Respuesta del operador.                                                                                        |
| `RESPONSEFECHAHORA`          | `DATE`                | `01/01/2000`   | Fecha y hora de respuesta.                                                                                     |
| `RESPONSERESULTADO`          | `VARCHAR2(50 CHAR)`   | —              | Resultado de la respuesta.                                                                                     |
| `RESPONSEMENSAJE`            | `VARCHAR2(4000 CHAR)` | —              | Mensaje de respuesta.                                                                                          |
| `RESPONSETRACKID`            | `VARCHAR2(100 CHAR)`  | —              | Identificador de seguimiento de la respuesta.                                                                  |
| `RESPONSEREGLASRECHAZO`      | `VARCHAR2(4000 CHAR)` | —              | Reglas de rechazo reportadas.                                                                                  |
| `RESPONSEREGLASNOTIFICACION` | `VARCHAR2(4000 CHAR)` | —              | Reglas de notificación reportadas.                                                                             |
| `TIEMPOPROCESO`              | `VARCHAR2(100 CHAR)`  | —              | Tiempo del procesamiento.                                                                                      |
| `REQUESTOBJECT`              | `CLOB`                | —              | Objeto de solicitud enviado.                                                                                   |
| `RESPONSEOBJECT`             | `CLOB`                | —              | Objeto de respuesta recibido.                                                                                  |
| `DOCUMENTOXML`               | `CLOB`                | —              | Documento XML.                                                                                                 |
| `REPORTARCESANTIAANUAL`      | `NUMBER(3,0)`         | —              | `0` = No, `1` = Sí.                                                                                            |

### 2. NOM_NOMINAELECTRONICADET
Detalle de la cabecera de la nomina electrónica. No necesariamente corresponde exactamente a los mismos registros de la nomina.

| Columna               | Tipo de dato       | Predeterminado | Descripción                                                                                          |
| --------------------- | ------------------ | -------------- | ---------------------------------------------------------------------------------------------------- |
| `ID`                  | `NUMBER(10,0)`     | `0`            | Identificador único de la tabla.                                                                     |
| `NOMINAELECTRONICAID` | `NUMBER(10,0)`     | —              | Identificador de la nómina electrónica asociada.                                                     |
| `CAMPOREPORTADO`      | `NUMBER(10,0)`     | —              | Campo reportado.                                                                                     |
| `TIPO`                | `VARCHAR2(1 CHAR)` | —              | `D` = Devengado, `C` = Deducido.                                                                     |
| `CONCEPTO`            | `NUMBER(10,0)`     | —              | Concepto asociado al detalle.                                                                        |
| `VALOR`               | `NUMBER`           | `0`            | Valor del concepto.                                                                                  |
| `CANTIDAD`            | `NUMBER`           | `0`            | Cantidad reportada.                                                                                  |
| `PORCENTAJE`          | `NUMBER`           | `0`            | Porcentaje aplicado.                                                                                 |
| `TIPOHORAEXTRA`       | `NUMBER(3,0)`      | `0`            | `0` = No definido, `1` = HEDO, `2` = HENO, `3` = HEDF, `4` = HENF, `5` = HODF, `6` = HONF, `7` = RN. |
| `NOMINAID`            | `NUMBER(10,0)`     | —              | Identificador de la nómina asociada.                                                                 |
| `TIPOCAUSACION`       | `VARCHAR2(1 CHAR)` | —              | `NULL` = No es causación, `M` = Mensual, `A` = Anual.                                                |

### 3. NOM_NOMINAELECTRONIDETCAUS
Información de las causaciones mensuales a reportar por empleado en una nomina electrónica

| Columna                       | Tipo de dato   | Predeterminado | Descripción                                                |
| ----------------------------- | -------------- | -------------- | ---------------------------------------------------------- |
| `ID`                          | `NUMBER(10,0)` | `0`            | Identificador único de la tabla.                           |
| `NOMINAELECTRONICADETID`      | `NUMBER(10,0)` | —              | Identificador del detalle de nómina electrónica asociado.  |
| `DIASLABORADOS`               | `NUMBER(5,0)`  | `0`            | Días totales laborados, incluidos los días no remunerados. |
| `DIASNOREMUNERADOS`           | `NUMBER(5,0)`  | `0`            | Total de días no remunerados.                              |
| `DIASLIQUIDADOS`              | `NUMBER(5,0)`  | `0`            | Días a liquidar: `DIASLABORADOS - DIASNOREMUNERADOS`.      |
| `SALARIOPROMEDIO`             | `NUMBER`       | `0`            | Salario promedio calculado.                                |
| `AUXILIODETRANSPORTE`         | `NUMBER`       | `0`            | Valor del auxilio de transporte, si aplica.                |
| `PROMEDIOMENSUALOTROSVALORES` | `NUMBER`       | `0`            | Promedio mensual de otros valores que se suman a la base.  |
| `VALORBASE`                   | `NUMBER`       | `0`            | Valor base para la liquidación.                            |
| `VALORPRESTACIONCALCULADA`    | `NUMBER`       | `0`            | Valor calculado de la prestación.                          |
| `VALORYAPAGADO`               | `NUMBER`       | `0`            | Valor de la prestación ya pagado al empleado.              |
| `VALORPRESTACIONCAUSADA`      | `NUMBER`       | `0`            | Valor calculado de la prestación menos el valor ya pagado. |

Comentario de la tabla: Cálculos para la causación de prestaciones sociales de nómina electrónica.

### 4. NOM_NOMINAELECTRONICALOG
Auditorias de envíos de una nomina electrónica.

| Columna               | Tipo de dato          | Predeterminado | Descripción                                      |
| --------------------- | --------------------- | -------------- | ------------------------------------------------ |
| `ID`                  | `NUMBER(10,0)`        | `0`            | Identificador único del registro.                |
| `NOMINAELECTRONICAID` | `NUMBER(10,0)`        | —              | Identificador de la nómina electrónica asociada. |
| `FECHAHORA`           | `DATE`                | `01/01/2000`   | Fecha y hora del registro del log.               |
| `OBSERVACIONES`       | `VARCHAR2(4000 CHAR)` | —              | Observaciones o detalles del evento registrado.  |


## Tipos de documento

En base de datos (`NominaElectronica.tipo_documento`):

| Valor | Significado |
|---|---|
| 0 | Documento soporte de pago |
| 1 | Nota de ajuste (reemplazo) |
| 2 | Nota de eliminación |

`NominaData` los traduce así:

| BD | `tipoDocumentoNom` | `tipoNota` | `type_document_id` FacLatam |
|---|---|---|---|
| 0 | `102` | no se envía | `9` nómina individual |
| 1 | `103` | `1` reemplazo | `10` nota de ajuste |
| 2 | `103` | `2` eliminación | `10` nota de ajuste |

`prefix` es `prefijo`. `consecutive` es `numero`, no el campo `consecutivo`.

Una nota (ajuste o eliminación) sin `nomina_referenciada_id`, o cuyo documento referenciado no exista, falla el armado con `La nota no tiene definido el documento referenciado` o `No se halló el documento referenciado`.

**Nómina individual y nota de reemplazo** llevan periodo, trabajador, pago, fechas, devengados y deducciones. La de reemplazo agrega `type_note` y `predecessor`.

**Nota de eliminación** solo lleva `type_note`, `predecessor` y `period`. Ese periodo sale del documento referenciado, no del de la nota. No se envían `worker`, `payment`, `payment_dates`, `accrued` ni `deductions`.

`predecessor`:

- `predecessor_number`: `numero` del documento referenciado
- `predecessor_cune`: `cune` del referenciado
- `predecessor_issue_date`: fecha de creación del referenciado (`YYYY-MM-DD`)

## De las tablas al diccionario interno

`NominaData._cargar_datos` llena `nomina_electronica_data['objNomina']` y `info_adicional`.

Datos fijos que siempre van en el diccionario interno: novedad `0`, TRM `0.00`, redondeo `0.00`, moneda `COP`.

**Periodo.** No usa el campo guardado `tiempo_laborado`. Lo calcula en días comerciales: años × 360, meses × 30, días + 1, y si los días pasan de 30 los deja en 30. Fechas: ingreso, inicio y fin de liquidación, emisión y, si existe, retiro. En eliminación, `periodos` queda en `None` porque el periodo que viaja es el del referenciado.

**Trabajador** (no aplica a eliminación):

- Código: `empleado.contrato`
- Identificación: `tipo_identificacion_tributaria.codigo_dian` y `cedula`
- Nombres: `nombre1`, `apellido1`, `apellido2`
- Lugar de trabajo: dirección, ciudad laboral, departamento y país. Si falta dirección, ciudad, zona, país o código ISO, el documento falla
- Sueldo y salario integral del documento de nómina
- Tipo de contrato del documento. Si es `0`, falla. El valor `4` (ocasional) se traduce a `3` (obra o labor) antes de llegar a FacLatam
- Tipo de cotizante a dos dígitos. Subtipo a dos dígitos solo si el empleado es pensionado; si no, `00`
- Alto riesgo de pensión: el valor del documento, o `0`

**Pago.** La forma de pago interna es contado (`1`). El medio de pago DIAN, el banco y la cuenta salen del empleado. Sin medio de pago o sin banco, el documento falla. `tipo_cuenta_bancaria == 'A'` es `AHORROS`; cualquier otro valor es `CORRIENTE`. La cuenta se envía sin guiones ni espacios. Las fechas vienen de `fechas_de_pago`, separadas por coma. En eliminación se leen las fechas del documento referenciado, aunque el JSON de eliminación no incluye el bloque de pago.

**Conceptos.** Se leen los detalles con `campo_reportado`. Tipo `D` es devengado y suma al total; tipo `C` es deducción y suma al total. Si `campo_reportado` está vacío, falla con el nombre del concepto. Si el total deducido supera al devengado, falla antes del HTTP. Los totales del JSON son la suma de los detalles, con dos decimales. En eliminación no se recorren detalles: devengados y deducciones quedan en `None` y los totales se copian del documento referenciado, pero ese cuerpo no se manda a FacLatam.

`campo_reportado` de devengados:

| Código | Concepto | Código | Concepto |
|---|---|---|---|
| 100 | Anticipo | 120 | Indemnización |
| 101 | Auxilio salarial | 121 | Incapacidad común |
| 102 | Auxilio no salarial | 122 | Incapacidad profesional |
| 103 | Apoyo de sostenimiento | 123 | Incapacidad laboral |
| 104 | Básico (valor y días) | 124 | Licencia de maternidad |
| 105 | Bonificación salarial | 125 | Licencia no remunerada (cantidad) |
| 106 | Bonificación no salarial | 126 | Licencia remunerada |
| 107 | Bonificación de retiro | 127 | Otro concepto salarial |
| 108 | Bono EPCTV dinero salarial | 128 | Otro concepto no salarial |
| 109 | Bono EPCTV dinero no salarial | 129 | Pago a tercero |
| 110 | Bono EPCTV especie salarial | 130 | Prima salarial |
| 111 | Bono EPCTV especie no salarial | 131 | Prima no salarial |
| 112 | Cesantías | 132 | Reintegro |
| 113 | Intereses de cesantías | 133 | Teletrabajo |
| 114 | Comisiones | 134 | Auxilio de transporte |
| 115 | Compensación ordinaria | 135 | Viático salarial |
| 116 | Compensación extraordinaria | 136 | Viático no salarial |
| 117 | Dotación | 137 | Vacaciones comunes |
| 118 | Hora extra (exige tipo) | 138 | Vacaciones compensadas |
| 119 | Huelga legal (cantidad) | | |

Deducciones:

| Código | Concepto | Código | Concepto |
|---|---|---|---|
| 500 | AFC | 510 | Otras deducciones |
| 501 | Anticipos | 511 | Pagos a terceros |
| 502 | Cooperativa | 512 | Pensión voluntaria |
| 503 | Deudas | 513 | Planes complementarios |
| 504 | Educación | 514 | Retención en la fuente |
| 505 | Embargo fiscal | 515 | Salud |
| 506 | Fondo de pensiones | 516 | Sanción pública |
| 507 | Fondo de solidaridad | 517 | Sanción privada |
| 508 | Fondo de subsistencia | 518 | Sindicato |
| 509 | Libranza | 519 | Reintegro |

Horas extra en el detalle (`tipo_hora_extra`) y el código que viaja en `tipoHorasExtra`:

| Detalle | Clave interna | `tipoHorasExtra` | Clave JSON FacLatam | `percentage` que se envía |
|---|---|---|---|---|
| 1 | hedo | `0` | `HEDs` | `1` |
| 2 | heno | `1` | `HENs` | `2` |
| 4 | hedf | `2` | `HEDDFs` | `4` |
| 6 | henf | `3` | `HENDFs` | `6` |
| 5 | hodf | `4` | `HRDDFs` | `5` |
| 7 | honf | `5` | `HRNDFs` | `7` |
| 3 | rn | `6` | `HRNs` | `3` |

El `porcentaje` guardado en el detalle no se envía. FacLatam recibe el id de su tabla `type_overtime_surcharges`. Las fechas de la hora extra son sintéticas: inicio de liquidación a las `18:00:00` y `19:00:00`. En `HENDFs` además van `start_date` y `end_date`. Si el campo 118 llega con tipo `0`, el documento falla y el mensaje pide eliminar la nómina, ajustar el concepto y generarla de nuevo.

## JSON que recibe FacLatam

Encabezado común: `type_document_id`, `prefix`, `consecutive`, `payroll_period_id` (`1` semanal, `2` decenal, `3` catorcenal, `4` quincenal, `5` mensual; otro valor lanza excepción), y el establecimiento (`establishment_name`, `establishment_address`, `establishment_phone`, `establishment_municipality`, `establishment_email`). El municipio es `Ciudad.faclatamid`, no el código DANE. Si la ciudad no existe o no tiene ese id, el documento falla.

`period`: `admision_date`, `settlement_start_date`, `settlement_end_date`, `worked_time`, `issue_date` y, si hay retiro, `retirement_date`.

`worker`: `type_worker_id`, `sub_type_worker_id`, `payroll_type_document_identification_id`, `municipality_id`, `type_contract_id`, `high_risk_pension`, `identification_number`, `surname`, `second_surname`, `first_name`, `address`, `integral_salarary`, `salary`. El nombre `integral_salarary` va así, con esa ortografía, porque es el campo del API.

El medio de pago no se traduce con una tabla fija: se busca `DianMedioDePago` por el código DIAN y se envía su `faclatamid`.

`accrued.accrued_total` y `deductions.deductions_total` son los totales calculados en `NominaData`. Hay un acumulador interno de devengados que no se usa en el JSON.

Bloques de `accrued` cuando el concepto tiene valor: `worked_days`, `salary`, `transportation_allowance`, `compensation`, horas extra, `common_vacation`, `paid_vacation`, `service_bonus`, `severance`, `work_disabilities`, `maternity_leave`, `paid_leave`, `non_paid_leave`, `bonuses`, `aid`, `legal_strike`, `other_concepts`, `compensations`, `epctv_bonuses`, `commissions`, `third_party_payments`, `advances`, `endowment`, `sustenance_support`, `telecommuting`, `withdrawal_bonus`.

Vacaciones, incapacidades, licencias y huelga envían `start_date` y `end_date` en `None`.

Salud y pensión se acumulan y se envían como un solo valor: `eps_type_law_deductions_id = 4` y `pension_type_law_deductions_id = 5`. El fondo de solidaridad usa el primer elemento de `fondosSP`: `fondosp_deduction_SP` y `fondosp_deduction_sub`, ambos con tipo de ley `9`. Esos nombres también conservan la ortografía del API.

Otras deducciones: `labor_union`, `sanctions`, `orders`, `third_party_payments`, `other_deductions`, `voluntary_pension`, `withholding_at_source`, `afc`, `cooperative`, `tax_liens`, `supplementary_plan`, `education`, `debt`, `refund`, `advances`.

Catálogos que `INFO_NOMINA_FACLATAM` traduce de código DIAN a id FacLatam. Un código fuera de la lista lanza excepción y el documento queda en error.

Tipo de cotizante: `01→1`, `02→2`, `04→3`, `12→4`, `18→5`, `19→6`, `21→7`, `22→8`, `23→9`, `30→10`, `31→11`, `47→12`, `51→13`, `54→14`, `56→15`, `58→16`.

Subtipo: `00→1`, `01→2`, `02→3`, `03→4`, `04→5`, `12→6`, `16→7`, `18→8`, `19→9`, `20→10`, `21→11`.

Identificación: registro civil `11→1`, tarjeta de identidad `12→2`, cédula `13→3`, tarjeta de extranjería `21→4`, cédula de extranjería `22→5`, NIT `31→6`, pasaporte `41→7`, documento extranjero `42→8`, PEP `47→9`, NIT de otro país `50→10`, NUIP `91→11`, PPT `48→12`.

Contrato, ya traducido por `NominaData`: fijo `1`, indefinido `2`, obra o labor `3`, aprendizaje `4`, prácticas `5`.

## HTTP

Base: `{urlnomina}/api/ubl2.1/`. Si la URL no termina en `/`, se agrega.

| Operación | Método y ruta | Cuerpo extra |
|---|---|---|
| Nómina individual | `POST payroll` | En habilitación se agrega `/{set_de_pruebas}` |
| Nota de ajuste o eliminación | `POST payroll-adjust-note` | Igual, con el set de pruebas |
| Consulta por zipkey | `POST status/zip/{zipkey}` | `sendmail`, `sendmailtome` en falso e `is_payroll` en verdadero |
| Consulta por CUNE | `POST status/document/{cune}` | `sendmail` falso, `atacheddocument_name_prefix` vacío, `is_payroll` verdadero |

Header: `Content-Type` y `Accept` `application/json`, `Authorization: Bearer {tokennomina}`.

Antes de cada POST de envío:

- El ambiente sale de `ConfiguracionGeneral.api_faclatam_nomina_ambiente()`. `0` aborta ese documento. `1` es producción y `2` es habilitación.
- En producción debe existir un folio con `folios_usados < folios_adquiridos`. Si no, `No hay documentos electrónicos disponibles`.
- En habilitación el set de pruebas es obligatorio.

Si el cuerpo no es JSON, se recorta desde el primer `{`. Si FacLatam devuelve solo el `ResponseDian`, se envuelve como `{"message": "generada con éxito", "ResponseDian": ...}` para que el extractor lo acepte.

La nota se detecta porque el JSON trae la clave `type_note`. Por eso la eliminación y el reemplazo usan `payroll-adjust-note`, y la nómina individual usa `payroll`.

## Cómo se lee la respuesta

`FaclatamExtractorRespuesta` solo trata como respuesta DIAN un `message` que contenga `generada con éxito`. Después mira qué sobre llegó:

| Sobre | Situación |
|---|---|
| `SendNominaSyncResponse` | Envío síncrono. `IsValid == "true"` es autorizada |
| `SendTestSetAsyncResponse` | Envío asíncrono. Queda en espera, con zipkey y CUNE |
| `GetStatusZipResponse` | Consulta por zipkey |
| `GetStatusResponse` | Consulta por CUNE. El XML está en `XmlBase64Bytes` y el CUNE en `cufecude` |

Autorizada: `response_respuesta = Autorizada`, se decodifica el XML base64 y se guarda el CUNE. El CUNE del envío suele venir en la clave raíz `cune`, no dentro del sobre.

`Batch en proceso de validación.` deja `en_espera_validacion`. Un zipkey sin `IsValid` también: mensaje `En espera de respuesta (envio asincrónico)`.

Rechazo: `StatusMessage` y `ErrorMessage.string`. Si el error es una lista, se concatena con ` | `. Si el texto contiene `Documento procesado anteriormente` y se puede obtener un CUNE (del campo o del mensaje, después de la palabra `CUNE`), se marca `procesado_anteriormente`.

Si `message` no es de éxito, se copia el mensaje y, si vienen, `errors.type_document_id` y `errors.consecutive`. `Server Error` agrega que se revise el JSON o el registro del software de nómina. `worker.type worker id es inválido` agrega que se revise el tipo de cotizante.

Después del POST, `API_FACLATAM_NOMINA` hace esto:

1. Si no quedó autorizada y está en espera, consulta por zipkey hasta 6 veces, con 10 segundos entre intentos. Sale antes si autoriza o si el rechazo dice que ya fue procesado.
2. Si fue procesado anteriormente, consulta por CUNE. Si esa consulta también dice que ya fue procesado, abre el catálogo público de la DIAN (`catalogo-vpfe.dian.gov.co` en producción, `catalogo-vpfe-hab.dian.gov.co` en habilitación), lee el texto del `span.cufe-text` y vuelve a consultar con ese CUNE. Si autoriza, ese CUNE reemplaza al original.
3. La consulta conserva el zipkey y el CUNE del envío cuando la respuesta nueva no los trae.

Una excepción de red o de parseo no tumba el lote: se devuelve `RespuestaEnviar` con `response_respuesta = 9` y el texto del error. El request queda guardado.

## Qué se persiste

`NominaDocumentoEstado.registrar_respuesta`:

| Condición | `estado_envio` |
|---|---|
| `enviado` | `1` Enviado |
| no enviado, en espera y hay zipkey | `2` Pendiente de autorización |
| cualquier otro caso | `9` Error |

También guarda respuesta (20 caracteres), resultado (50), mensaje (4000), fecha, zipkey, reglas de rechazo y de notificación, CUNE, XML, request, response, operador y versión. Con FacLatam asigna `folio_asignado` al primer folio con cupo, solo en producción. En habilitación el folio queda en `None`. El log es `Envio: {respuesta} - {mensaje}`.

`registrar_error` pone estado `9`, respuesta `9`, resultado recortado a 50 caracteres y el mensaje completo. No asigna folio.

El choices de `estado_envio` en el modelo lista 0, 1 y 9. El valor `2` igual se escribe: la constante `ESTADO_ENVIO_PEND_AUTORIZACION` existe y la consulta posterior filtra por ella.

## Consulta posterior de pendientes

`Procesos.procesar_metodo_consultar_autorizacion_docs` llama `NominaConsultarDocumento.consultar_documentos_por_autorizar`. Recorre los documentos en estado `2` y, para FacLatam, consulta otra vez por `response_trackid`.

- Si autoriza, conserva el zipkey y el CUNE ya guardados y actualiza el documento con `registrar_respuesta`.
- Si sigue sin autorizar, solo agrega un log. No cambia el estado, así que el documento sigue pendiente para la siguiente corrida.
- Si la consulta dice que ya fue procesado y el documento tiene CUNE, intenta el mismo scrap del catálogo DIAN y, si el CUNE real autoriza, actualiza el documento.

Esa segunda consulta, en `nel_consultar.py`, llama al extractor con `self.json`. `NominaConsultarDocumento` no tiene ese atributo. Si un pendiente cae en "procesado anteriormente", esa rama falla al armar la respuesta. El camino equivalente durante el envío, en `enviar_nomina.py`, sí pasa el JSON del request.