# Reglas — motor contable nómina

## Bloques y conceptos

| Bloque | Código API | Contenido |
|--------|------------|-----------|
| NOM | `nom` | Devengos, deducciones, SS empleado/empleador (salud, pensión, ARL, retefuente, novedades) |
| PRV | `prv` | Cesantías, intereses, prima, vacaciones provisión |
| PAR | `par` | SENA, ICBF, CCF (`CCF` en catálogo conceptos) |

Clasificación automática por `codigo` en
`nomina_contabilidad_catalogo_service.bloque_para_codigo`.

## Reglas por concepto

| Bloque | Patrón `tipo_regla` |
|--------|---------------------|
| `nom` | `devengo` o `deduccion` (una línea por concepto calculado) |
| `prv` | Par `gasto` (D) + `provision` (C) por concepto |
| `par` | Par `gasto` (D) + `por_pagar` (C) |
| Cualquiera | `contrapartida` para `__CONTRAPARTIDA_DIFERENCIA__` |

## Terceros

| `tercero_modo` | Uso |
|----------------|-----|
| `empleado` | Sueldos, provisiones por empleado |
| `entidad` | Salud/pensión/ARL/CCF/SENA/ICBF → tercero vía entidades del contrato |
| `segun_asiento` | Contrapartida diferencia |

Notas producto (octubre 2026): salud/pensión descuento — un movimiento por empleado,
NIT entidad en tercero, nombre empleado en descripción. SS empleador mensual;
contrapartida agrupada cuenta **2370** cuando aplique en parametrización de créditos.

## Exoneración Art. 114-1 ET

Si liquidación marca empresa exonerada en `bases_liquidacion`, el motor de **nómina**
ya puede omitir conceptos con valor 0. No generar líneas contables para montos 0.

## CC histórico

`nomina_detalle.centro_costo_id` se fija al **persistir** liquidación. El motor **no**
relee el contrato para CC.

## Cuadre

Por bloque: Σ débitos = Σ créditos. Si no, aplicar regla contrapartida por CC. Si
falta regla contrapartida → pendiente `sin_contrapartida`.

## Persistencia comprobantes

Tres `DocumentoCt` (NOM, PRV, PAR) con ítems desde `LineaPropuestaNomina`.
Referencias: `nomina_encabezado.documento_ct_nom|prv|par`. Cada bloque usa tipo
comprobante con código `NOM` | `PRV` | `PAR` (clases 107–109).