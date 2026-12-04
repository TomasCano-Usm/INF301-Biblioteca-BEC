# Protocolos de validación E3

## Reglas comunes

- Registrar `RUN`, fecha/hora UTC, commit y estado del árbol, runtime, navegador, viewport, cuenta/rol ficticio, IDs de datos, resultado observado y evidencias.
- Mantener los resultados esperados escritos antes de ejecutar. Clasificar cada escenario `APROBADA`, `FALLIDA`, `BLOQUEADA` o `NO EJECUTADA`.
- Los tres recorridos críticos se repiten dos veces de forma independiente, restaurando el estado de prueba entre ejecuciones. Repetir al menos en 1440×900 y 390×844; indicar emulación Chromium.
- Correlacionar acción de UI, petición/respuesta, trazas y persistencia por `X-Correlation-ID`, ID de operación o ID de solicitud. Saneamiento obligatorio de logs y exports de red.
- No cambiar la base Oracle actualmente compartida. Cualquier mutación o caída controlada de servicio va en H2 desechable/Oracle aislado con datos sintéticos y procedimiento de restauración.

## P01 — F03 catálogo público (lectura)

**Trazabilidad:** R03/R07 → F03 → CA01 → P01.  
**Precondiciones:** versión fijada; visitante sin sesión; API Gateway e Inventory disponibles; viewport registrado. Solo se necesitan datos públicos.

**CA01:** la pantalla muestra el catálogo recibido a través de `/api` y los títulos visibles pertenecen a la respuesta real de Inventory; no se atribuyen al frontend datos que no devolvió el servicio. No hay desbordamiento horizontal en escritorio ni móvil.

| Escenario | Procedimiento y resultado esperado | Evidencia |
|---|---|---|
| P01-A éxito | Abrir Catálogo sin sesión; esperar respuesta real; comparar títulos renderizados con el payload de catálogo; verificar HTTP exitoso y conteo consistente. | Captura escritorio/móvil, JSON saneado de UI y registro método/ruta/estado. |
| P01-R fallo/recuperación | Solo en laboratorio aislado: detener Inventory o inyectar indisponibilidad controlada; abrir/actualizar catálogo. La UI informa fallo, no presenta datos anteriores como respuesta actual; al recuperar Inventory, reintentar y mostrar catálogo. | RUN del fallo y RUN de recuperación, logs de servicio y capturas. |
| P01-L límite | En laboratorio o mediante solicitudes estrictamente GET de solo lectura, consultar el tamaño máximo contractual (20) y el valor inmediatamente superior (21). El máximo se acepta; el exceso se rechaza con error controlado y no rompe la pantalla. | Petición/respuesta depurada, criterio de contrato y estado UI. |

**Regla de aceptación:** A debe pasar en ambas repeticiones y ambos viewports. R y L se consideran aprobados cuando el rechazo y la recuperación corresponden al contrato; un bloqueo del laboratorio se informa como bloqueado, no como aprobado.

**Estado vigente al 2026-12-01:** sobre frontend SHA256 `30f4695f97f618f5eb41aa22047e668618780b2c16f77eb7a7b6d302126a1965`, P01-A y P01-L pasaron tres ejecuciones Oracle GET-only (`RUN-E3-P01-04/-05/-06`): cada una 11/11 checks, 10/10 títulos visibles coincidentes con la página API (total 12), `size=20` HTTP 200 y `size=21` HTTP 400 `PAGINATION`, sin overflow ni errores JS en 1440×900 y 390×844. P01-R pasó tres ejecuciones H2 independientes (`RUN-E3-P02P03-20/-21/-22`): caída de Inventory expuesta como 502 `DEPENDENCY_UNAVAILABLE`, sin resultados antiguos, recuperación por reintento con 12 títulos API y 10 de la página visible, incluyendo vista móvil. Ver [`ejecuciones.csv`](ejecuciones.csv) y `evidencias/`.

## P02 — F08 solicitud HOME (cambio persistente)

**Trazabilidad:** R08/R04 → F08 → CA02 → P02.  
**Precondiciones:** lector activo sin sanción ni préstamos vencidos; ejemplar sintético disponible; estado inicial restaurado; sesión y clave de idempotencia válidas.

**CA02:** al confirmar desde React, Orders crea una única solicitud HOME válida, conserva titularidad y reserva/retiene el ejemplar según contrato. Tras recargar o consultar en una sesión nueva, se observa el mismo ID y estado; UI, respuesta y persistencia coinciden.

| Escenario | Procedimiento y resultado esperado | Evidencia |
|---|---|---|
| P02-A éxito | Iniciar sesión como lector; solicitar ejemplar HOME desde catálogo; seguir respuesta de `POST /api/requests`; recargar y consultar la cuenta. Verificar ID, titular, estado e Inventory posterior. | Captura, POST/GET o consulta autorizada, correlación e inspección de estado en H2. |
| P02-R rechazo | Repetir la operación sin sesión y con un token revocado. Se deniega (401/403 según contrato), no se crea solicitud y no se modifica el ejemplar. El runner no espera los 20 minutos de TTL: el vencimiento natural debe quedar como NO EJECUTADO hasta que exista un reloj controlable en H2. | Respuestas de rechazo, consulta posterior de solicitudes/ejemplar, sin tokens. |
| P02-L idempotencia | Reenviar exactamente la misma operación con la misma `Idempotency-Key`: debe devolver el resultado original sin duplicar. Reusar la clave con payload distinto debe producir conflicto contractual sin segunda mutación. Restaurar el fixture antes de repetir. | Dos respuestas y consulta independiente del número de solicitudes/estado de ejemplar. |

**Regla de aceptación:** además de la respuesta inmediata, la persistencia debe sobrevivir a recarga/nueva sesión. Para una conclusión completa, dos RUN independientes deben empezar desde el fixture restaurado.

**Estado vigente al 2026-12-01:** CA02 para solicitud HOME pasó en tres RUN H2 independientes (`RUN-E3-P02P03-20/-21/-22`), con 22/22 checks P02 por ejecución: creación desde GUI (HTTP 201), sesión y titularidad, replay con misma clave/ID, conflicto por payload distinto, exactamente una fila persistida, ejemplar retenido, persistencia tras iniciar sesión nueva, ausencia de sesión/token revocado, y rechazo del rol bibliotecario (403) sin otra solicitud ni mutación de Inventory. H2 usó datos sintéticos y se limpió al terminar. ROOM y expiración natural del TTL no se probaron; no se afirma cierre de todas las modalidades de F08. RUN19 contiene un subpaso adicional aprobado, pero el run completo tuvo un error de arnés en una aserción posterior y no reemplaza las tres repeticiones aprobadas.

## P03 — F17 Mi cuenta GraphQL (acceso protegido)

**Trazabilidad:** R17 → F17 → CA03 → P03.  
**Precondiciones:** dos lectores ficticios y datos separados; préstamos/ejemplares y una evaluación de pago/assessment sintéticos para demostrar campos de los cuatro servicios; sesión de lector autenticado; límite GraphQL documentado.

**CA03:** Mi cuenta ejecuta la agregación GraphQL real detrás del Gateway. El lector solo recibe su propia identidad y recursos. La pantalla trata errores parciales como parciales; no representa la cuenta como completa si falla un servicio.

| Escenario | Procedimiento y resultado esperado | Evidencia |
|---|---|---|
| P03-A éxito | Iniciar sesión como lector A; abrir Mi cuenta; cotejar identidad de Clients, préstamo de Orders, título/ejemplar de Inventory y assessment de Payments con datos sintéticos conocidos. | Captura saneada, query/response depurada, trazas por correlation ID y persistencia consultada. |
| P03-R permisos | Sin sesión, Mi cuenta no entrega datos. Como lector A intentar consultar explícitamente el `readerId` de B; acceso denegado o respuesta limitada por titularidad, sin revelar datos de B ni causar cambios. La expiración natural (TTL de 20 minutos) se mantiene separada de la revocación y queda NO EJECUTADA si no se controla el reloj. | Respuestas y comprobación negativa de campos/PII; ocultar tokens y datos personales. |
| P03-L límites y recuperación | Aceptar `first=20` y rechazar `first=21`; intentar superar costo 100 y comprobar el rechazo configurado. Registrar el límite de profundidad 6; el esquema actual no tiene una ruta recursiva válida que permita excederlo, por lo que no se inventará una prueba de profundidad imposible. En H2 aislado, provocar caída de una dependencia (por ejemplo Payments): observar si GraphQL/UI conservan campos parciales, identificar el error y verificar recuperación al restablecer el servicio. | Errores GraphQL y `extensions.code`, captura, respuesta tras recuperación y logs. Distinguir la respuesta esperada del comportamiento observado. |

**Regla de aceptación:** validar la agregación con los servicios internos reales, no solo una respuesta GraphQL aislada; la prueba de titularidad debe demostrar ausencia de datos de B. El HTTP 200 con `errors` no se considera éxito completo.

**Estado vigente al 2026-12-01:** CA03 pasó en tres RUN H2 independientes (`RUN-E3-P02P03-20/-21/-22`), con 18/18 checks P03 por ejecución, tras el cambio de `src/Account.tsx`. React agrega Clients, Orders, Inventory y Payments con trazas; se probaron titularidad y falta de sesión, `first=20/21`, complejidad >100, respuesta parcial ante caída de Payments, presentación de los otros campos y reintento/recuperación de la política. Los históricos RUN17/18 (39/40 cada uno) se conservan como fallas anteriores al cambio de UI; RUN19 se conserva como error de arnés (la etiqueta visible `Sin cobro` no coincidía con la expectativa literal `EXEMPT`). La expiración natural del token no se ejecutó; la profundidad 6 no puede excederse con una selección válida del esquema acíclico actual. Los tres runs de aceptación usaron H2 sintético, no Oracle. RUN22 ejecutó el launcher versionado de extremo a extremo.

## Otros flujos y regresión

Los 17 flujos están inventariados en `inventario-flujos.csv`. Después de corregir cualquier incidencia, repetir el protocolo que la detectó y las regresiones de los recorridos afectados; conservar RUN original y RUN posterior. Para esta evaluación se usan únicamente adaptadores sintéticos TEST de identidad/biometría, correo y salida software. SMTP real, biometría física y RFID real quedan fuera del alcance acordado; no se acreditan ni se consideran pruebas pendientes.


## Ampliación de evidencia — 2026-12-02

Los estados previos al corte RUN22 permanecen como historia. `RUN-E3-P02P03-23` y `-24` añaden repetición independiente en H2 sobre la misma fuente frontend.

### P02-A móvil

Se añade verificación UI en 390×844: navegación autenticada, catálogo, diálogo de solicitud HOME, respuesta POST y consulta de Mi cuenta con la solicitud visible; no debe haber overflow horizontal y el backend debe aceptar la solicitud con clave de idempotencia. Resultado: 6/6 checks móviles en cada RUN, con capturas del diálogo, cuenta móvil y escritorio. Esto es un subescenario responsive de P02, no un flujo/modalidad adicional. P02 completo en estos dos runs: 25/25 checks por RUN; H2 sintético.

### P04 suplementario — control de Secret Manager

Criterio: el token de servicio autorizado lee únicamente su scope (`GET /v1/secrets/auth` con token `auth`, HTTP 200 y nombres de campos requeridos); un token de otro servicio (`inventory`) no lee el scope `auth` (HTTP 403 `SECRET_SCOPE`, sin bundle). Para ambos resultados, la traza correlation debe registrar `secrets`, método GET y estado correspondiente; el artefacto conserva solo status, error/campos-nombre y correlation, sin body ni valores. Resultado: cuatro checks (dos por dirección) aprobados en cada RUN23/24; autenticación propia y denegación cross-scope repetidas 2/2. H2 aislado únicamente: no prueba rotación, Oracle ni todos los consumidores.

P01-R tiene cinco repeticiones H2 aprobadas (RUN20–24); P02 HOME y P03 GraphQL cinco cada uno (RUN20–24). P01-A/L se mantienen en tres ejecuciones Oracle estrictamente GET-only (RUN-E3-P01-04/-05/-06). P02 móvil y P04 son evidencia complementaria, no incrementan los 17 flujos del inventario. TTL natural sigue NO EJECUTADO; no se prueba profundidad >6 porque no existe selección válida que la exceda en el esquema actual.

## Pruebas complementarias posteriores — 2026-12-02

### ORA-WRITE — escritura API en Oracle descartable

**Objetivo:** confirmar que una instancia Oracle aislada permite autenticación y persistencia básica de un documento sin arriesgar la instancia compartida.

**Precondiciones:** proyecto Compose y volumen exclusivos, runtime y certificados sintéticos, cuenta LIBRARIAN de laboratorio, documento único con stock cero; el Oracle compartido no participa. Mantener credenciales solo en memoria.

**Secuencia/esperado:** login permitido; crear documento por `POST /api/documents` (201); consultarlo por catálogo (200); reiniciar únicamente Inventory y verificar lectura persistida (200); archivarlo por API (200); confirmar que ya no es consultable (404). Registrar correlation y status, sin cuerpo de login ni secretos. Destruir proyecto/volumen aislado al terminar.

**Resultado:** `RUN-E3-ORACLE-WRITE-20261202C`, 6/6 aprobados. Hubo dos GET 502 transitorios durante readiness de Inventory y luego recuperación. El documento fue archivado y se eliminó el volumen aislado. La imagen/JAR no están vinculados a HEAD, no hubo frontend/UI, no se reinició Oracle completo y no se cubrieron TCPS negativos, aislamiento de esquemas, procedimientos ni todos los ORA. Fue necesario un workaround temporal de listener porque el perfil versionado no registró FREEPDB1; incidencia I-E3-08 sigue abierta. Este protocolo no convierte ORA05/ORA09 en aceptación completa.

### SANCTION-UNIT — regla adoptada y frontera unitaria

**Regla adoptada para esta entrega, no provisional:** un día de bloqueo por cada día o fracción de atraso, con máximo de 30 días. El vencimiento exacto no sanciona.

**Resultado:** `RUN-E3-POLICIES-UNIT-20261202A`; `PoliciesTest` 5/5 y `T_UNIT_03_sancionFronteraYTope` comprueba vencimiento exacto, +1 segundo = un día, y 100 días = tope 30. Esta prueba unitaria no demuestra persistencia por sí sola; el ciclo ROOM de un día persistido se comprobó por separado en H2 en P05 RUN26/27. La suite integrada `RUN-E3-SYSTEM-H2-20261202A` añade T11 para retorno/sanción y frontera de reposición. Esto no es aceptación Oracle ni cierra el criterio completo; R16 continúa PARCIAL.

## P05 — F08/F13/F15/F16 ciclo de préstamo ROOM

**Objetivo y riesgo:** demostrar que una solicitud para uso en sala recorre la interfaz, Orders, Inventory y Clients; que el vencimiento se detecta en la modalidad correcta; y que una devolución tardía actualiza la circulación y aplica el bloqueo al lector sin afectar otra copia.

**Precondiciones:** laboratorio H2 nuevo y restaurable; lector sintético activo sin sanciones ni préstamos vencidos; copia disponible; cuentas de prueba de lector, bibliotecario y administrador; servicios internos ejecutándose en la bridge privada. Ejecutar en escritorio Chromium 1440×900. No usar el Oracle compartido.

**Secuencia y criterios, escritos antes de ejecutar:**

1. Como lector, crear desde Catálogo una solicitud `ROOM`, capturar `POST /api/requests` y su clave de idempotencia. Esperado: HTTP201, estado `PENDING`, copia `HELD`, la solicitud aparece en Mi cuenta y un replay con la misma clave devuelve el mismo ID sin otra fila.
2. Como bibliotecario, verificar y entregar desde la cola. Esperado: la fila identifica modalidad Sala; el backend responde con préstamo `ACTIVE`, modo `ROOM`, dueño, copia y vencimiento coherentes; una lectura autenticada posterior y Catálogo confirman préstamo/copia persistidos (`ROOM`).
3. Como administrador, comprobar que el préstamo todavía no aparece en `/api/overdue?mode=ROOM`.
4. Control de tiempo **solo en H2 sintético**: detener Orders e Inventory del RUN, desplazar `dueAt` del préstamo y la copia a 120 segundos antes de la hora de prueba en sus bases H2 independientes mediante helper JDBC aislado (`--network none`), y reiniciar ambos servicios. Registrar el cambio de fixture y las cantidades de filas modificadas, nunca URL, usuario, contraseña o secretos. Esto simula la condición de atraso; no demuestra el paso real de tres horas ni reemplaza los tests de frontera temporal.
5. Como administrador, consultar la pantalla Morosidad con modalidad Sala. Esperado: aparece la copia/lector exactos del préstamo `ROOM`, y la respuesta API y la traza coinciden.
6. Como bibliotecario, registrar la devolución desde la UI. Esperado: HTTP200, `late=true`, `sanctionUntil` presente; loan `CLOSED`, item `RETURNED`, copia `RESHELVING`, `readyAt = returnedAt + 30 min`; lecturas posteriores autenticadas confirman persistencia y sanctionUntil.
7. En una sesión nueva del lector, comprobar el bloqueo mediante lectura de cuenta y tratar de solicitar otra copia. Esperado: el servidor devuelve `READER_SANCTIONED` (409), no agrega una solicitud ni cambia la otra copia.

**Repetición/evidencia:** dos IDs RUN distintos, cada uno desde seed H2 nuevo. Vincular capturas de solicitud, cola/entrega, morosidad y devolución con respuestas, IDs, correlaciones/trazas Gateway→servicios y consultas de estado posteriores. Los adaptadores de identidad/biometría siguen siendo TEST. El fixture de tiempo directo debe aparecer en cada reporte; no mezclarlo con la evidencia de una espera de reloj real. Si una aserción falla, conservar el RUN, diagnosticar y repetir con ID nuevo.


### Resultado de ejecución P05 — 2026-12-02

- `RUN-E3-P02P03-25` quedó INCOMPLETO: 18 checks P05 pasaron hasta la consulta inicial de Morosidad, donde expiró el selector del arnés. El fallo ocurrió antes del fixture; no se mutó H2 para inducir atraso ni se ejecutó devolución/sanción. Se conserva el JSON y no se contabiliza como repetición completa.
- `RUN-E3-P02P03-26` y `-27` aprobaron 34/34 checks P05 cada uno en H2 descartable, con seeds y ejemplares diferentes; total P05 68/68 en dos repeticiones independientes. La UI y API confirmaron solicitud/replay, entrega ROOM, plazo y estado, morosidad vacía inicialmente y visible tras el fixture, devolución tardía, sanción de un día persistida, préstamo cerrado, copia en reposición, sanción visible tras login nuevo y rechazo 409 `READER_SANCTIONED` sin crear otra fila ni alterar otra copia. `readyAt` quedó a 30 minutos de la devolución.
- Para inducir el atraso se actualizó `dueAt` directamente en las bases H2 de Orders e Inventory mientras ambos servicios estaban detenidos; el helper aislado informó una fila modificada por base (dos campos `dueAt` en loan y uno en copy). `real_clock_waited=false`: estos RUN no prueban el vencimiento por reloj real, el límite de tres horas ni las fronteras 1799/1800. Identidad/biometría y control de salida fueron adaptadores software TEST; no se validó hardware ni Oracle.
- Los tres JSON incluyen correlaciones/capturas y limpieza. RUN26/27 limpiaron servicios, Vite temporal, contenedores, red y runtime H2; Oracle no usado. Los 34 checks P05 por ejecución están en el array raíz `checks` del JSON.

### Evidencias de repetición ROOM

- [`RUN-E3-P02P03-27` JSON](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27.json)


## P10 — frontera integrada de reposición (JUnit/H2)

**Objetivo:** comprobar el estado de una copia devuelta alrededor de la ventana `readyAt = returnedAt + 30 min`, usando reloj mutable en la suite integrada, no una espera de pared.

**Precondiciones:** checkout/backend de prueba; H2 sintético y servicios locales aislados creados por `SystemTest`; nunca Oracle compartido. El Dockerfile versionado `scripts/Dockerfile.maven-h2-tests` extiende la imagen Maven/Temurin fijada con Python3/cryptography/OpenSSL. La receta usa paquetes de los repositorios de la distribución, que pueden cambiar. La ejecución histórica usó un Dockerfile temporal fuera del repo con el mismo contenido y SHA-256; la receta quedó versionada después.

**Ejecución reproducible:** desde `WWW/entrega_caso16/`, construir `docker build -f "../Biblioteca en React/evaluacion-3/scripts/Dockerfile.maven-h2-tests" -t bec-e3-maven-h2-tests:local .` y luego ejecutar `BEC_E3_JAVA_IMAGE=bec-e3-maven-h2-tests:local "../Biblioteca en React/evaluacion-3/scripts/mvn" -q test`. RUN A se ejecutó desde el árbol dirty con una imagen auxiliar temporal fuera del repo; RUN B/C usaron la imagen construida desde el Dockerfile versionado. Ninguna corrida provino de checkout limpio.

**Resultado observado:** RUN B y C pasaron cada uno `SystemTest` 21/21 y `PoliciesTest` 5/5, sin fallas/errores; registros en [RUN B](evidencias/h2/RUN-E3-SYSTEM-H2-20261202B/RUN-E3-SYSTEM-H2-20261202B.json) y [RUN C](evidencias/h2/RUN-E3-SYSTEM-H2-20261202C/RUN-E3-SYSTEM-H2-20261202C.json). En ambas corridas, `SystemTest.T11_devolucionSancionYBufferExacto` comprobó `RESHELVING` a +1799 s, `AVAILABLE` exactamente a +1800 s y `AVAILABLE` a +1801 s. Con la evidencia UI P05 de RUN26/27 sobre devolución, cierre de préstamo y `readyAt=returnedAt+30 min`, R15 queda **APROBADO** para su criterio funcional. Es evidencia integrada H2 con reloj mutable, no espera de pared, Oracle ni validación del vencimiento ROOM por reloj natural; esas limitaciones permanecen separadas.

## PMR — protocolo manual responsivo de escritorio y móvil

**Estado:** protocolo preparado; su ejecución manual queda por registrar. No confundirlo con las capturas Playwright de P01/P02/P05 ni atribuir resultados antes de completar la tabla.

**Entorno y resguardo:** usar la versión candidata identificada y un laboratorio H2 descartable con datos sintéticos; restaurar un seed antes de cada viewport si una acción modifica datos. No usar el Oracle compartido. Registrar fecha UTC, commit/hash, navegador y versión, operador, roles ficticios y RUN/evidencia. Usar escritorio Chromium a 1440×900 y móvil a 390×844 (emulación móvil indicada explícitamente).

**Preparación:** iniciar sesión con cuentas sintéticas de lector, bibliotecario y administrador. Verificar que el catálogo cargue y anotar el título/copia de prueba. Si falta una cuenta o servicio, marcar el escenario `BLOQUEADA` o `NO EJECUTADA`; no sustituirlo por datos reales.

| Escenario | Pasos manuales | Resultado visual/funcional esperado en ambos viewports |
|---|---|---|
| PMR-01 Catálogo | Abrir la vista pública, recorrer la navegación, buscar/filtrar un título y cambiar de página si hay paginación. | Contenido y contador coherentes; controles visibles y operables; sin desbordamiento horizontal, texto cortado ni superposición. |
| PMR-02 Sesión y cuenta | Iniciar sesión como lector; abrir Mi cuenta y volver al catálogo; cerrar sesión e intentar volver a la ruta protegida. | Navegación conserva el estado esperado; datos corresponden al lector sintético; tras cerrar sesión no se muestran datos protegidos. |
| PMR-03 Solicitud | Como lector, abrir el diálogo desde un título disponible, revisar campos y confirmar una solicitud HOME en H2. | Diálogo y botones no quedan fuera de pantalla; confirmación visible y solicitud aparece una sola vez en la cuenta. Registrar el ID para verificar estado en la cola. |
| PMR-04 Cola y entrega | Como bibliotecario, localizar la solicitud sintética, abrir su detalle y completar la entrega usando el adaptador TEST. | Fila/acciones legibles, estado cambia una vez y los mensajes de validación/éxito son visibles; no acreditar hardware biométrico/RFID. |
| PMR-05 Morosidad y devolución | Como administrador, filtrar la vista de morosidad; como bibliotecario, abrir el detalle y registrar devolución solo si el caso sintético fue preparado para ello. | Filtros, fechas, estados y confirmaciones son legibles y operables; conservar la clasificación `NO EJECUTADA` si no hay fixture aislado adecuado. |
| PMR-06 Navegación y accesibilidad básica | Recorrer menú, formularios, diálogos y botones con teclado; probar volver/cerrar y el foco visible. En móvil, abrir/cerrar menú y diálogo con teclado virtual si aplica. | Foco visible, controles alcanzables, sin bloqueo de scroll ni elemento fijo que tape contenido; al cerrar diálogo se recupera el contexto. |

**Registro por escenario y viewport:** completar `APROBADA`, `FALLIDA`, `BLOQUEADA` o `NO EJECUTADA`, observación y ruta de captura. No declarar aprobación solo por ausencia de errores: anotar el estado funcional, viewport y evidencia.

| RUN / fecha | Escenario | Viewport | Estado | Observación / evidencia |
|---|---|---|---|---|
| Pendiente | PMR-01 a PMR-06 | 1440×900 | NO EJECUTADA | Completar durante recorrido manual de la versión candidata. |
| Pendiente | PMR-01 a PMR-06 | 390×844 | NO EJECUTADA | Completar durante recorrido manual de la versión candidata. |

### Actualización de evidencia — 2026-12-04

- El resumen allowlist saneado [`resumen-saneado-20261204.json`](evidencias/resumen-saneado-20261204.json) registra RUN30/31/32 (P02/P03/P05, H2, 90/90 checks cada uno), la matriz de roles R01, el TTL natural de sesión HTTP, los reruns UI e Inventory, recibos, ROOM natural y JUnit. Los hashes de JAR de RUN30/31/32 son distintos y se conservan por ejecución; no se asume que sean el mismo binario.
- Las observaciones naturales de sesión confirman `/api/auth/me` HTTP 401 `SESSION_EXPIRED` tras aproximadamente 20 minutos. Esto actualiza el estado de TTL de R01. **No** se ejecutó una consulta GraphQL después del vencimiento; las menciones de TTL “no ejecutado” en P02/P03 e hitos anteriores describen esos cortes históricos y no se deben interpretar como una prueba GraphQL posterior al TTL.
- RUN30/31/32 prueban solicitudes HOME y ROOM, titularidad, idempotencia, retención observada, estados de cola y límites/degradación GraphQL. Su fixture P05 adelantó `dueAt` en H2 (`real_clock_waited=false`), por lo que no acredita vencimiento natural. El vencimiento ROOM por reloj natural y la devolución se documentan por separado en `RUN-E3-NATURAL-ROOM-RETURN-20261204A`.
- Inventory rerun13 añade CRUD de documentos/copias/stock, persistencia tras recarga y reautenticación, filtros individuales y conteos ROOM; role matrix R01 18/18, recibos R12 3/3 (solo códigos/propiedad), `SystemTest` 21/21 y `PoliciesTest` 5/5 son evidencia automatizada H2 complementaria.
- El estado documental del 2026-12-04 es 12 requisitos APROBADOS y 5 PARCIALES. Permanecen parciales R05 (hardware biométrico autorizado no probado), R08 (cobertura completa de reglas/modalidades y retención pendiente), R11 (sensor/RFID físico no probado), R12 (payload/correspondencia del recibo no validado) y R16 (falta una aserción directa de gratuidad HOME `amount=0`).
- **PMR-01..06 siguen NO EJECUTADAS** en escritorio 1440×900 y móvil emulado 390×844. Playwright no sustituye el recorrido manual; no se ejecutó PMR en esta actualización. Las ejecuciones nuevas son H2 sintéticas/Mail TEST, no Oracle, SMTP real ni hardware. Los RUN30/31/32 no se agregan retroactivamente a los denominadores históricos del corte 2026-12-02.
