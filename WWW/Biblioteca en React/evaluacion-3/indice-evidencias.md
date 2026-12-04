# Índice de evidencias E3

Los paths son relativos a `WWW/Biblioteca en React/evaluacion-3/`. Los JSON de las ejecuciones son el registro principal: contienen estado, versión/hashes, ambiente, checks, correlaciones y referencias a capturas. No copiar tokens, cookies, llaves ni runtime a este expediente.

## Documentos de trazabilidad

| Artefacto | Uso |
|---|---|
| [`informe-final.md`](informe-final.md) | Dictamen, resultados, métricas con denominador y límites de validez. |
| [`linea-base.md`](linea-base.md) | Commit, hash frontend, entorno, estado del árbol y condiciones de prueba. |
| [`inventario-flujos.csv`](inventario-flujos.csv) | Inventario de 17 flujos, roles, riesgo, criterios, dependencias y estado inicial preservado. |
| [`matriz-final.csv`](matriz-final.csv) | Requisito → prueba → estado observado → evidencia y limitación. |
| [`protocolos.md`](protocolos.md) | Criterios esperados y procedimientos P01/P02/P03. |
| [`ejecuciones.csv`](ejecuciones.csv) | Registro cronológico de aprobadas, fallidas, incompletas e interrumpidas. |
| [`incidencias.csv`](incidencias.csv) | Hallazgos, causa, impacto, acción y estado. |
| [`bitacora-integracion.csv`](bitacora-integracion.csv) | Cambios/integraciones y revalidaciones por orden temporal. |

## P01 — Catálogo, paginación e Inventory

### Oracle, solo lectura

- [RUN-E3-P01-04.json](evidencias/RUN-E3-P01-04.json), [RUN-E3-P01-05.json](evidencias/RUN-E3-P01-05.json), [RUN-E3-P01-06.json](evidencias/RUN-E3-P01-06.json): 11 checks por corrida para catálogo React, desktop/móvil y límites GET.
- Capturas P01-04: [escritorio](evidencias/RUN-E3-P01-04-catalog-1440x900.png), [móvil](evidencias/RUN-E3-P01-04-catalog-390x844.png). P01-05: [escritorio](evidencias/RUN-E3-P01-05-catalog-1440x900.png), [móvil](evidencias/RUN-E3-P01-05-catalog-390x844.png). P01-06: [escritorio](evidencias/RUN-E3-P01-06-catalog-1440x900.png), [móvil](evidencias/RUN-E3-P01-06-catalog-390x844.png).
- Límites: `size=20` HTTP 200/12; `size=21` HTTP 400 `PAGINATION`. Oracle no recibió escrituras.

### H2 desechable, fallo y recuperación

- [RUN20 JSON](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20.json), [RUN21 JSON](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21.json) y [RUN22 JSON](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22.json): P01-R 4/4 assertions en cada uno de tres laboratorios independientes.
- Capturas RUN20: [falla escritorio](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20-inventory-outage-1440x900.png), [falla móvil](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20-inventory-outage-390x844.png), [recuperación móvil](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20-inventory-recovery-390x844.png). Capturas RUN21: [falla escritorio](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21-inventory-outage-1440x900.png), [falla móvil](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21-inventory-outage-390x844.png), [recuperación móvil](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21-inventory-recovery-390x844.png).
- Los JSON registran las correlaciones de outage/recovery y limpieza del lab. HTTP 502 `DEPENDENCY_UNAVAILABLE` durante la caída; después del reintento, el API vuelve a 12 títulos y React muestra la primera página.
- Capturas RUN22: [falla escritorio](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22-inventory-outage-1440x900.png), [falla móvil](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22-inventory-outage-390x844.png), [recuperación móvil](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22-inventory-recovery-390x844.png).

## P02 — Solicitud HOME

- [RUN20 JSON](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20.json), [RUN21 JSON](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21.json) y [RUN22 JSON](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22.json); 22/22 checks P02 por RUN.
- Capturas del flujo GUI: [RUN20](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20-request-account.png), [RUN21](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21-request-account.png).
- Captura del flujo GUI RUN22: [solicitud y cuenta](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22-request-account.png).
- Los JSON correlacionan POST 201, replay, conflicto `IDEMPOTENCY_CONFLICT`, lectura persistente, titularidad y comprobación de estado `HELD`; también registran 401 sin sesión/token revocado y 403 para rol bibliotecario, sin mutación adicional.
- La fixture de préstamo posterior se creó solamente en H2 para demostrar GraphQL; no se creó préstamo en Oracle.

## P03 — Mi cuenta GraphQL

- RUN completos: [JSON de RUN20](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20.json), [RUN21](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21.json) y [RUN22](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22.json); 18/18 checks P03 por RUN.
- Capturas RUN20: [Mi cuenta escritorio](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20-account-1440x900.png), [Mi cuenta móvil](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20-account-390x844.png), [caída de Payments](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20-payments-outage.png), [reintento/recuperación](evidencias/p02-p03/RUN-E3-P02P03-20/RUN-E3-P02P03-20-payments-recovery.png).
- Capturas RUN21: [Mi cuenta escritorio](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21-account-1440x900.png), [Mi cuenta móvil](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21-account-390x844.png), [caída de Payments](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21-payments-outage.png), [reintento/recuperación](evidencias/p02-p03/RUN-E3-P02P03-21/RUN-E3-P02P03-21-payments-recovery.png).
- Capturas RUN22: [Mi cuenta escritorio](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22-account-1440x900.png), [Mi cuenta móvil](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22-account-390x844.png), [caída de Payments](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22-payments-outage.png), [reintento/recuperación](evidencias/p02-p03/RUN-E3-P02P03-22/RUN-E3-P02P03-22-payments-recovery.png).
- Cada JSON conserva consulta/respuesta saneada, correlation ID, errores parciales y extractos sanitizados de trazas. Se ven campos de Clients, Orders, Inventory y Payments; en outage GraphQL devuelve `DEPENDENCY_UNAVAILABLE` junto a datos disponibles, React conserva el contenido parcial, marca la política no disponible y permite reintentar.
- Límite `first=20/21`, coste >100 y consulta cross-owner están registrados con sus códigos. La expiración natural y el probe de profundidad imposible se declaran no ejecutados.

## Regresión de flujos existentes y activación TEST

- [H2-05 UI](evidencias/h2/RUN-E3-H2-05/react.json) y [workflows](evidencias/h2/RUN-E3-H2-05/frontend-workflows.json): 25/25 checks UI y 16/16 grupos de flujo en una corrida H2; capturas relacionadas están en el mismo directorio.
- Evidencia de activación: [H2-03 JSON](evidencias/h2/RUN-E3-H2-03.json), [H2-04 JSON](evidencias/h2/RUN-E3-H2-04.json) y [captura H2-04](evidencias/h2/RUN-E3-H2-04-mailbox-1440x900.png). El PNG H2-04 redacta tokens. La captura provisional H2-03 con tokens fue retirada; el JSON seguro se conserva.
- [H2-01 JSON](evidencias/h2/RUN-E3-H2-01.json) preserva la falla inicial de timing del test. La repetición sincronizada aprobó; no se borra el RUN histórico.

## Historia de preparación del arnés

Los JSON `evidencias/p02-p03/RUN-E3-P02P03-01` a `-19` preservan errores de infraestructura o automatización encontrados al construir el laboratorio. Los IDs no se reutilizan ni se cuentan como regresiones de producto si no alcanzaron una observación válida. RUN19, en particular, pasó 47 checks y se detuvo por una aserción del test que esperaba `EXEMPT` en lugar del texto UI `Sin cobro`; RUN20/21 verifican la corrección.

## P02 móvil y Secret Manager — RUN23/24

- Los JSON incluyen las dos probes Secret Manager por run, sus correlations y trazas `secrets` GET HTTP200/403; contienen solo nombres de campos, status/error y correlation. No se conserva body, token ni valor secreto. H2 aislado, no aceptación Oracle.
- [RUN-E3-P02P03-23 JSON](evidencias/p02-p03/RUN-E3-P02P03-23/RUN-E3-P02P03-23.json)
  - P02 móvil: [diálogo](evidencias/p02-p03/RUN-E3-P02P03-23/RUN-E3-P02P03-23-request-dialog-390x844.png), [solicitud/cuenta móvil](evidencias/p02-p03/RUN-E3-P02P03-23/RUN-E3-P02P03-23-request-account-390x844.png), [cuenta escritorio](evidencias/p02-p03/RUN-E3-P02P03-23/RUN-E3-P02P03-23-request-account-1440x900.png).
  - P01-R móvil: [falla Inventory](evidencias/p02-p03/RUN-E3-P02P03-23/RUN-E3-P02P03-23-inventory-outage-390x844.png), [recuperación](evidencias/p02-p03/RUN-E3-P02P03-23/RUN-E3-P02P03-23-inventory-recovery-390x844.png).
  - P03: [Payments outage](evidencias/p02-p03/RUN-E3-P02P03-23/RUN-E3-P02P03-23-payments-outage.png), [recuperación](evidencias/p02-p03/RUN-E3-P02P03-23/RUN-E3-P02P03-23-payments-recovery.png).
- [RUN-E3-P02P03-24 JSON](evidencias/p02-p03/RUN-E3-P02P03-24/RUN-E3-P02P03-24.json)
  - P02 móvil: [diálogo](evidencias/p02-p03/RUN-E3-P02P03-24/RUN-E3-P02P03-24-request-dialog-390x844.png), [solicitud/cuenta móvil](evidencias/p02-p03/RUN-E3-P02P03-24/RUN-E3-P02P03-24-request-account-390x844.png), [cuenta escritorio](evidencias/p02-p03/RUN-E3-P02P03-24/RUN-E3-P02P03-24-request-account-1440x900.png).
  - P01-R móvil: [falla Inventory](evidencias/p02-p03/RUN-E3-P02P03-24/RUN-E3-P02P03-24-inventory-outage-390x844.png), [recuperación](evidencias/p02-p03/RUN-E3-P02P03-24/RUN-E3-P02P03-24-inventory-recovery-390x844.png).
  - P03: [Payments outage](evidencias/p02-p03/RUN-E3-P02P03-24/RUN-E3-P02P03-24-payments-outage.png), [recuperación](evidencias/p02-p03/RUN-E3-P02P03-24/RUN-E3-P02P03-24-payments-recovery.png).

RUN23 y RUN24: 56/56 checks cada uno; P02 móvil 6/6, P04 Secret Manager autorizado/denegado 4/4.

## Evidencia complementaria — 2026-12-02

- [Oracle aislado, RUN-E3-ORACLE-WRITE-20261202C](evidencias/oracle-write/RUN-E3-ORACLE-WRITE-20261202C.json): smoke API 6/6 en volumen desechable (crear, leer, verificar persistencia tras reinicio de Inventory, archivar y confirmar 404). No es prueba UI ni aceptación ORA03–12; JAR no se vincula a HEAD. Se archivó el documento y se destruyeron volumen/runtime. El Oracle compartido no recibió escrituras.
- [Oracle aislado C, E3-ORACLE-ISOLATED-C-20261202](../../entrega_caso16/evidencias/oracle/oracle-isolated-C-20261202.json): ORA02 read-only aprobado, ORA04 denegación cross-schema esperada y flujo API sintético ORA05 por HTTPS con Mail TEST. Evidencia suplementaria, fuera de denominadores core; los checks TLS de Gateway no cuentan como ORA03, que sigue pendiente de JDBC TCPS/2484 positivo y negativos CA/DN. No es UI ni PMR; JAR sin vínculo a HEAD y candidato C permanece activo.
- [Sanción temporal, RUN-E3-POLICIES-UNIT-20261202A](evidencias/policies/RUN-E3-POLICIES-UNIT-20261202A.json): suite unitaria `PoliciesTest` 5/5; T_UNIT_03 comprueba exacto al vencimiento, +1 segundo y tope 30 días. La decisión de un día por día/fracción de atraso, máximo30, fue adoptada por el usuario para esta entrega, no provisional. La prueba unitaria por sí sola no acredita persistencia; el ciclo E2E temporal se comprobó por separado en H2 en RUN26/27, sin aceptar Oracle. R16 sigue PARCIAL.
- La escritura Oracle aislada requirió un workaround temporal TLS/listener no versionado; la reproducibilidad del perfil desde el repositorio sigue en I-E3-08.


### Ciclo ROOM P05 — RUN25–27

- `RUN-E3-P02P03-25`: [JSON del intento incompleto](evidencias/p02-p03/RUN-E3-P02P03-25/RUN-E3-P02P03-25.json); 18 checks P05 pasaron antes del timeout del selector de Morosidad. El fallo precedió al fixture; no se indujo atraso ni se probó devolución. No cuenta como repetición completa.
- `RUN-E3-P02P03-26`: [JSON](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26.json); [solicitud](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26-room-request.png), [Mi cuenta](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26-room-account-request.png), [entrega](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26-room-issued.png), [morosidad vacía](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26-room-overdue-empty.png), [morosidad](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26-room-overdue.png), [devolución](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26-room-return.png), [sanción](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26-room-sanction-account.png), [solicitud bloqueada](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26-room-request-blocked.png).
- `RUN-E3-P02P03-27`: [JSON](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27.json); [solicitud](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27-room-request.png), [Mi cuenta](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27-room-account-request.png), [entrega](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27-room-issued.png), [morosidad vacía](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27-room-overdue-empty.png), [morosidad](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27-room-overdue.png), [devolución](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27-room-return.png), [sanción](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27-room-sanction-account.png), [solicitud bloqueada](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27-room-request-blocked.png).

RUN26/27 pasaron 34/34 checks P05 por corrida. El fixture adelantó `dueAt` directamente solo en H2 con Orders/Inventory detenidos (`real_clock_waited=false`); por tanto no acredita reloj real/frontera ni aceptación Oracle. La biometría/control de salida fueron adaptadores TEST, no hardware. Los dos RUN limpiaron H2 y no usaron Oracle.


## Suite JUnit integrada H2 — ejecuciones suplementarias

- [RUN A — JSON saneado](evidencias/h2/RUN-E3-SYSTEM-H2-20261202A/RUN-E3-SYSTEM-H2-20261202A.json): 26/26; T11 verificó +1799 y +1800 s, pero históricamente no incluyó +1801 s.
- [RUN B — JSON saneado](evidencias/h2/RUN-E3-SYSTEM-H2-20261202B/RUN-E3-SYSTEM-H2-20261202B.json) y [RUN C — JSON saneado](evidencias/h2/RUN-E3-SYSTEM-H2-20261202C/RUN-E3-SYSTEM-H2-20261202C.json): cada uno aprobó `PoliciesTest` 5/5 y `SystemTest` 21/21; ambos repitieron los estados RESHELVING a +1799 s y AVAILABLE a +1800/+1801 s.
- Pruebas backend suplementarias contra H2 descartable; no se suman a 472/472 checks del core ni reemplazan la aceptación Oracle, la reproducción desde checkout limpio o el protocolo manual responsivo.

## React UI automatizada H2 — RUN-E3-UI-H2-20261202A

- [Registro JSON saneado](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/RUN-E3-UI-H2-20261202A.json): 16/16 grupos, 101 eventos HTTP (97×200 y 4×201), cero errores JavaScript y viewports 390×844, 768×1024, 1024×768 y 1440×900.
- Capturas seleccionadas: [reservas](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/P03-account-reservations.png), [cuenta GraphQL](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/P03-cuenta-graphQL.png), [devolución](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/P07-devolucion-salida.png), [morosidad](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/P08-morosidad.png), [comprobante](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/P09-comprobante.png), [bandeja TEST](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/P10-bandeja-test.png), [móvil 390×844](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/responsive-390x844.png) y [escritorio 1440×900](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/responsive-1440x900.png).
- Evidencia suplementaria de UI con datos sintéticos y Mail TEST; el run no afirma una comprobación independiente de persistencia DB, no es el PMR manual y no se agrega al denominador core ni acredita Oracle.

## Evidencia H2 complementaria — 2026-12-04

El archivo [resumen saneado 2026-12-04](evidencias/resumen-saneado-20261204.json) contiene el registro allowlist de las ejecuciones recientes. Excluye correlaciones, IDs de datos/personas, correos, tokens, credenciales, cuerpos, logs crudos y runtime; los artefactos originales permanecen fuera de este expediente.

- **P02/P03/P05:** RUN30, RUN31 y RUN32 aprobaron 90/90 checks cada uno. El resumen conserva el commit backend, los hashes de frontend y el hash de JAR individual; los tres JAR tienen hashes distintos. El fixture `dueAt` de P05 fue adelantado en H2 y no demuestra vencimiento natural.
- **R01:** matriz automatizada de roles 18/18 y observación natural de sesión HTTP expirada (`/api/auth/me`, 401); el observer de TTL no prueba GraphQL tras expirar la sesión.
- **R02/R07:** Inventory rerun13,37/37 checks; incluye CRUD/copias/stock, persistencia tras recarga y reautenticación, filtros individuales, conteos ROOM y paginación.
- **R05/R06/R11:** UI rerun7 y rerun8,17/17 cada una; datos sintéticos, muestra de identidad TEST y Mail TEST. No son hardware biométrico/RFID, SMTP real, persistencia DB independiente ni PMR.
- **R12:** receipt API 3/3 checks de acceso/estado: recibo HOME propio 200, titular distinto 403 y modalidad ROOM 409. El payload del recibo y su correspondencia completa préstamo/modalidad no se asertan; R12 permanece PARCIAL.
- **R13:** ROOM natural 5/5 checks en H2, sin mutar timestamps; evidencia separada del fixture artificial P05.
- **JUnit/H2:** `SystemTest` 21/21 y `PoliciesTest` 5/5 en el commit consignado en el JSON, sin fallas, errores ni omitidas. Incluye preparación visible, aviso HOME y límites de sanción; R16 sigue PARCIAL porque falta afirmar directamente `amount=0` para HOME `EXEMPT`.

Estos registros complementan, pero no reescriben ni amplían los denominadores históricos del corte 2026-12-02. Los requisitos parciales al corte actual son R05, R08, R11, R12 y R16. El protocolo PMR-01..06 continúa pendiente de intervención humana en 1440×900 y 390×844; estas pruebas automatizadas no son sustituto.
