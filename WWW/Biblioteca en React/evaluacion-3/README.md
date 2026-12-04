# Evaluación 3 — integración y validación

Expediente de trabajo para la Evaluación de Unidad 3. La estructura de la aplicación y el backend existentes se conserva; se registra el cambio puntual de resiliencia en `src/Account.tsx`, junto con inventario, protocolos, pruebas y evidencias de esta evaluación.

## Estado al iniciar

- La línea base y sus límites están en [`linea-base.md`](linea-base.md).
- El inventario y su matriz de trazabilidad están en [`inventario-flujos.csv`](inventario-flujos.csv) y [`matriz-final.csv`](matriz-final.csv); `estado_al_inicio_e3` conserva el registro histórico.
- Los tres recorridos críticos y sus criterios están en [`protocolos.md`](protocolos.md).
- Los resultados se registran en [`ejecuciones.csv`](ejecuciones.csv); las limitaciones e incidencias en [`incidencias.csv`](incidencias.csv).
- El cierre, las métricas con denominador y los límites están en [`informe-final.md`](informe-final.md); evidencias y cambios se indexan en [`indice-evidencias.md`](indice-evidencias.md) y [`bitacora-integracion.csv`](bitacora-integracion.csv).
- Las pruebas contra el Oracle compartido se limitan a GET de lectura. Los flujos mutantes se ejecutan en H2 desechable o, para el único smoke complementario ORA-WRITE, en una instancia Oracle aislada y descartable.

## Recorridos críticos seleccionados

1. **F03 — catálogo público:** lectura real desde React mediante API Gateway e Inventory.
2. **F08 — solicitud HOME:** escritura persistente en Orders, con disponibilidad de Inventory, sesión autorizada e idempotencia.
3. **F17 — Mi cuenta:** acceso protegido y agregación GraphQL de Clients, Orders, Inventory y Payments.

Estos recorridos cubren lectura, persistencia, autorización y los cuatro subsistemas. Las pruebas mutantes E3 se ejecutan en laboratorios desechables; el Oracle compartido solo recibió GET. Se realizó además un smoke de escritura API en Oracle aislado, documentado como evidencia acotada y no como aceptación completa.

## Prueba de catálogo de solo lectura

El script [`scripts/test_catalog_readonly.py`](scripts/test_catalog_readonly.py) comprueba que la pantalla de React recibe el catálogo por API, que muestra títulos presentes en la respuesta y que no desborda el viewport en escritorio y móvil. Produce JSON y capturas bajo `evidencias/`.

Los resultados P01-A/L descritos abajo son ejecuciones históricas Oracle GET-only. La receta local anterior para `test_catalog_readonly.py` quedó retirada: instruía arrancar Vite y no corresponde al runner H2 actual. No inicies, detengas ni reconfigures el servidor Vite/proxy existente. Para nuevas pruebas mutantes usa el procedimiento H2 aislado de **Reproducir los recorridos H2**; conserva en el expediente únicamente resúmenes saneados, no correlations ni respuestas crudas.

## Resultados registrados — 2026-11-30

- **P01-A:** dos RUN independientes aprobados en 1440×900 y 390×844; los diez títulos visibles coinciden con los diez elementos recibidos por React, sin overflow ni errores JavaScript.
- **P01-L:** en el segundo RUN, `size=20` devolvió HTTP 200 y `size=21` HTTP 400 `PAGINATION`; son solicitudes GET de solo lectura.
- **H2 desechable — RUN inicial:** 25/25 comprobaciones de `test_ui.py` aprobadas. `RUN-E3-H2-01` conservó una falla del arnés en el reenvío: el POST respondió 200 pero no aparecieron las dos tarjetas antes del límite; los casos posteriores no se ejecutaron. Se conserva como resultado fallido original.
- **P05 — diagnóstico y repetición:** `RUN-E3-H2-03` y `RUN-E3-H2-04` aprobaron el alta sintética, llegada del correo inicial antes del reenvío, dos mensajes, rechazo del token anterior y aceptación del renovado. En `evidencias/h2/RUN-E3-H2-04-mailbox-1440x900.png` los tokens están redactados. La captura provisional de H2-03 se retiró porque mostraba tokens; su JSON saneado se conserva.
- **H2 desechable — RUN-E3-H2-05:** pasaron 25/25 comprobaciones UI y 16/16 grupos de recorridos. Se completaron activación y login, solicitud HOME, entrega, comprobante, devolución, control de salida y morosidad en los cuatro tamaños definidos por la suite. La suite ahora espera el primer correo antes del reenvío y redacta los tokens antes de capturar.
- El resultado de H2-05 confirma recorridos/subpasos, pero **no cierra CA02 ni CA03**: faltan persistencia de la solicitud tras sesión nueva y replay/conflicto de idempotencia; también titularidad cruzada, cobertura demostrable de los cuatro servicios GraphQL, límites y recuperación ante dependencia caída. P01-R sigue pendiente.
- Cada runner H2 eliminó runtime, datos y credenciales sintéticos al terminar. Ninguna mutación se dirigió a Oracle.

Los casos completos, subpasos, fallas y pendientes están en [`ejecuciones.csv`](ejecuciones.csv), con resumen de H2-05 en [`evidencias/h2/RUN-E3-H2-05.json`](evidencias/h2/RUN-E3-H2-05.json). La falla H2-01 no se borra ni se reclasifica; los diagnósticos posteriores muestran que el comportamiento de reenvío funciona cuando la prueba sincroniza primero el correo inicial.

## Resultados y revalidación — 2026-12-01

Los resultados de esta sección superseden los estados provisionales del 30-11 y de la primera actualización del 01-12. Las pruebas finales identifican el frontend por SHA256 `30f4695f97f618f5eb41aa22047e668618780b2c16f77eb7a7b6d302126a1965`; backend compilado desde `git archive HEAD` (`5e86d46`). Sigue siendo un árbol de trabajo no congelado.

- **P01-A y P01-L, Oracle solo lectura:** `RUN-E3-P01-04`, `-05` y `-06` aprobaron 11/11 checks cada uno en Chromium 1440×900 y 390×844. React muestra 10 títulos de la página que coinciden con la respuesta real, total API 12, sin overflow ni errores JavaScript. En los tres runs `size=20` devolvió 12/12 y `size=21` HTTP 400 `PAGINATION`. No se mutó Oracle.
- **P01-R, fallo y recuperación de Inventory:** aprobada en tres laboratorios H2 independientes, `RUN-E3-P02P03-20`, `-21` y `-22`: caída controlada devuelve 502 `DEPENDENCY_UNAVAILABLE`, no conserva resultados viejos y el reintento restaura catálogo 12/12; el estado de error es usable en móvil.
- **P02, solicitud HOME:** aprobada en `RUN-E3-P02P03-20/-21/-22`. React crea una solicitud HTTP 201 con clave de idempotencia; replay conserva el ID, cambio de payload con la misma clave se rechaza con `IDEMPOTENCY_CONFLICT`, queda una sola fila y el ejemplar `HELD`. La solicitud sobrevive un nuevo login. Sin sesión/token revocado se rechazan; el rol bibliotecario recibe 403 y no altera solicitud ni inventario.
- **P03, GraphQL de Mi cuenta:** aprobada en tres runs H2 para los criterios ejecutables: agregación Clients/Orders/Inventory/Payments con trazas, titularidad y falta de sesión, `first=20/21`, complejidad >100, error parcial por caída de Payments y recuperación. Se corrigió `src/Account.tsx`: ahora conserva los campos GraphQL disponibles, marca la política fallida como no disponible y ofrece reintento. La UI parcial y su recuperación aprobaron en los tres runs. No se forzó una consulta por encima de depth 6: el esquema acíclico no tiene una selección válida que lo exceda.
- Cada run `RUN-E3-P02P03-20`, `-21` y `-22` pasó 49/49 comprobaciones sobre una base H2 sintética recién sembrada (12 títulos/24 copias/2 lectores), con Chromium desktop/móvil y cero errores JavaScript. El launcher versionado fue utilizado en RUN22. Los servicios, datos y credenciales H2 se eliminaron. H2 no sustituye aceptación sobre Oracle.
- `RUN-E3-P02P03-19` se conserva como error de arnés: 47 comprobaciones previas pasaron, luego una aserción esperaba `EXEMPT` literalmente mientras la interfaz muestra la traducción `Sin cobro`. No se clasifica como defecto ni se sobrescribe.
- La recuperación del contenedor Oracle existente se hizo con `docker start`; se conservó el volumen `bec-caso16_oracle-data`, sin Compose ni operaciones destructivas. Quedó `healthy`, API health/catálogo y React vía Vite devolvieron HTTP 200, catálogo total 12. La causa del exit 255 original sigue desconocida; `OOMKilled=false`. Todas las pruebas contra Oracle fueron GET.
- Vite existente en `127.0.0.1:5173` quedó activo y respondió `GET /` 200 y `GET /api/catalog?size=1` 200 (total 12). No se detuvo el proceso.
- `corepack pnpm@10.34.3 typecheck`, `build` y `test:paths` (6/6) pasaron tras el cambio de `Account.tsx`. Los scripts H2 reproducibles, prerequisitos y limitaciones están en `scripts/`.

La aceptación de los tres protocolos críticos está repetida sobre este hash del árbol, pero **la evaluación completa de los 17 flujos sigue teniendo pendientes** detallados en el inventario y en `informe-final.md`: ROOM, CRUD completo y ramas especializadas, vencimiento natural de sesión, aceptación Oracle ORA03–ORA12, adaptadores externos y confirmaciones del equipo. No congelar ni presentar el árbol sucio como una versión final.

## Cuidado del entorno

- No copies credenciales, tokens, cookies, certificados privados ni runtime al expediente.
- No ejecutes `scripts/test_frontend_workflows.py` ni pruebas de solicitudes contra Oracle compartido: crean, cancelan o entregan datos.
- Para los casos mutantes, usa el laboratorio H2 temporal de `scripts/test_frontend_local.py`, o una base Oracle aislada restaurable.
- Cada repetición tiene su propio `RUN`; conserva fallos y bloqueos. No atribuyas evidencia de otra versión a la versión final.

### Reproducir los recorridos H2

El runner de P02/P03 requiere Docker Desktop, Node, Corepack/pnpm, Python 3, OpenSSL, dependencias npm ya instaladas y una imagen Docker Maven/Temurin. Construye el backend desde `git archive HEAD`, crea un runtime H2 sintético en una red bridge privada por RUN y elimina contenedores, red, runtime, datos y credenciales al cerrar. Nunca conecta con Oracle. La imagen queda fijada al digest `maven@sha256:3a4ab3276a087bf276f79cae96b1af04f53731bec53fb2e651aca79e4b10211e` (Temurin 21.0.7, Maven 3.9.9); los wrappers de `mvn`, `keytool` y servicios Java están versionados en [`scripts/`](scripts/). Playwright Python 1.55.0, Chromium 140 y `cryptography` se preparan fuera del árbol de la aplicación:

```bash
cd "WWW/Biblioteca en React"
export BEC_E3_CACHE_ROOT="${BEC_E3_CACHE_ROOT:-${XDG_CACHE_HOME:-$HOME/.cache}/bec-e3}"
export BEC_E3_P02P03_OUTPUT="${BEC_E3_P02P03_OUTPUT:-evaluacion-3/evidencias/p02-p03}"
docker pull maven@sha256:3a4ab3276a087bf276f79cae96b1af04f53731bec53fb2e651aca79e4b10211e
# Ejemplo: confirme que el ID no fue usado; el runner también rechaza sobrescribir evidencia.
evaluacion-3/scripts/run_protocol_h2.sh --run-id RUN-E3-P02P03-33
```

Reemplace `33` por un sufijo numérico nunca usado y confirme que el destino no existe. El launcher verifica e instala fuera del árbol las dependencias de Python/Chromium que falten, instala dependencias frontend fijadas solo si faltan y usa la imagen Maven/Temurin por digest. El runner construye y sirve el frontend de producción mediante el harness; no se debe iniciar, detener ni reconfigurar Vite para esta prueba. Mantenga `BEC_E3_CACHE_ROOT` y `BEC_E3_P02P03_OUTPUT` fuera del repositorio si se personalizan. Cada repetición debe registrar el commit y hashes observados; no asuma que los JAR de distintas corridas son idénticos.
 
### Reproducir la suite integrada backend/H2

Desde `WWW/entrega_caso16/`, construir la imagen auxiliar versionada y correr JUnit:

```bash
docker build \
  -f "../Biblioteca en React/evaluacion-3/scripts/Dockerfile.maven-h2-tests" \
  -t bec-e3-maven-h2-tests:local .
BEC_E3_JAVA_IMAGE=bec-e3-maven-h2-tests:local \
  "../Biblioteca en React/evaluacion-3/scripts/mvn" -q test
```

El wrapper usa `docker run --rm`; `SystemTest` crea servicios locales y un runtime H2 sintético temporal, y lo cierra al terminar. Esta suite no conecta con Oracle ni con el Vite de vista previa; el correo usa el adaptador TEST. Es una prueba backend, no reemplaza los protocolos de UI ni el PMR manual. El Dockerfile fija la imagen Maven/Temurin base; los paquetes de sistema se instalan desde los repositorios de la distribución al construir la imagen.


## Actualización ampliada — 2026-12-02

Esta actualización supersede el corte del 2026-12-01 sin borrar los RUN históricos. Las ejecuciones se realizaron sobre frontend SHA-256 `30f4695f97f618f5eb41aa22047e668618780b2c16f77eb7a7b6d302126a1965` y backend construido desde `git archive HEAD`; el árbol estaba sucio y no congelado. Los runners usaron H2 descartable y limpiaron servicios, red y runtime; RUN26/27 no usaron Oracle.

- `RUN-E3-P02P03-25` se conserva como intento incompleto: 73/73 checks globales y 18 checks P05 habían pasado, pero un timeout del selector de Morosidad detuvo el arnés antes del fixture. No se modificó H2 después de ese punto; no cuenta como repetición completa.
- `RUN-E3-P02P03-26` y `-27` aprobaron 90/90 checks cada uno. P05 aprobó 34/34 en cada laboratorio H2 independiente. La solicitud ROOM se creó por UI (HTTP 201), se repitió con la misma clave idempotente y quedó una fila; la entrega produjo préstamo ACTIVE/ROOM y el plazo esperado. Morosidad inicialmente vacía pasó a mostrar el préstamo tras el fixture; la devolución tardía persistió sanción de un día, `readyAt` a 30 minutos, préstamo CLOSED, item RETURNED y ejemplar RESHELVING. Una sesión nueva mostró la sanción y recibió HTTP 409 `READER_SANCTIONED` al solicitar otro ejemplar, sin fila adicional ni cambio de stock. No hubo errores JavaScript.
- Para inducir el atraso sin esperar tres horas, el helper cambió directamente `dueAt` en las dos bases H2 sintéticas con Orders e Inventory detenidos. `real_clock_waited=false`: P05 no demuestra el vencimiento ROOM por reloj real ni sus fronteras. La corrida histórica JUnit A comprobó +1799/+1800 s; las ejecuciones independientes B y C de `SystemTest.T11_devolucionSancionYBufferExacto` verificaron `RESHELVING` a +1799 s y `AVAILABLE` a +1800 y +1801 s. En conjunto con la devolución UI de RUN26/27, esto cierra el criterio funcional R15; no acredita reloj natural ni Oracle. Identidad y biometría fueron adaptadores sintéticos TEST, no hardware.
- Las suites JUnit H2 B/C pasaron 26/26 métodos cada una; la prueba React automatizada `RUN-E3-UI-H2-20261202A` pasó 16/16 grupos, 101 eventos HTTP y cuatro tamaños de viewport, sin errores JavaScript. Son evidencia suplementaria: la corrida UI no afirmó persistencia DB independiente y ninguna de estas pruebas se suma al denominador core.
- P01-R suma siete repeticiones completas; P02 HOME y P03 GraphQL, siete cada uno. P01-A/L conservan tres corridas Oracle GET-only. Los nueve escenarios críticos suman **55/55** repeticiones aprobadas. P05 aporta **68/68** checks en dos repeticiones independientes.
- Los diez RUN completos considerados para el core suman **472/472** checks (292 en los ocho anteriores y 90 en RUN26 y RUN27). RUN25 queda fuera de ese total. El inventario tiene **3/17** flujos integrales (R03, R15 y R17) y **14 parciales**; P05 es evidencia de un subflujo, no un flujo adicional ni cierre global.

La regla de sanción adoptada explícitamente por el usuario para esta entrega —no provisional— es un día de bloqueo por cada día o fracción de atraso, máximo 30 días. `PoliciesTest` pasó 5/5 y `T_UNIT_03` cubre vencimiento exacto, +1 s y tope30; RUN26/27 añaden un ciclo integrado y persistido de un día en H2. Esto no cierra R16, que permanece PARCIAL por el alcance completo pendiente. El smoke Oracle aislado `RUN-E3-ORACLE-WRITE-20261202C` aprobó 6/6 operaciones de API, pero necesitó workaround TLS temporal y no cierra ORA05/09 ni ORA03–12; I-E3-08 sigue abierta. El Oracle compartido no recibió escrituras ni reinicios.

Siguen pendientes la aceptación Oracle ORA03–12 con el perfil versionado (I-E3-08), fijar el snapshot candidato y repetirlo desde un checkout limpio, el vencimiento ROOM por reloj y las ramas funcionales parciales restantes; el TTL natural y las métricas de rendimiento/usabilidad tampoco están demostrados. R15 sí cumple su criterio funcional con P05 RUN26/27 más las dos repeticiones JUnit B/C, pero la frontera se comprobó con reloj mutable H2, no con espera natural. No se ejecutó todavía una reproducción desde checkout limpio. SMTP real, biometría física y RFID real quedan expresamente fuera del alcance acordado; solo se usan adaptadores TEST/software. Aportes informados: Sebastián Huerta trabajó en Figma y el documento de evidencia de E1; Tomás Cano integró el frontend; Eduardo Rodríguez desarrolló el backend; Miguel Huerta se atribuye el trabajo E3 realizado hasta ahora. La sección se conserva como `[Sección]` hasta que se confirme.

Ver [`informe-final.md`](informe-final.md), [`protocolos.md`](protocolos.md), [`índice de evidencias`](indice-evidencias.md), [matriz](matriz-final.csv) y [ejecuciones](ejecuciones.csv). Las suites JUnit suplementarias son [RUN A](evidencias/h2/RUN-E3-SYSTEM-H2-20261202A/RUN-E3-SYSTEM-H2-20261202A.json), [RUN B](evidencias/h2/RUN-E3-SYSTEM-H2-20261202B/RUN-E3-SYSTEM-H2-20261202B.json) y [RUN C](evidencias/h2/RUN-E3-SYSTEM-H2-20261202C/RUN-E3-SYSTEM-H2-20261202C.json); la prueba UI suplementaria es [RUN React/H2](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/RUN-E3-UI-H2-20261202A.json). Evidencia P05: [intento incompleto RUN25](evidencias/p02-p03/RUN-E3-P02P03-25/RUN-E3-P02P03-25.json), [RUN26](evidencias/p02-p03/RUN-E3-P02P03-26/RUN-E3-P02P03-26.json), [RUN27](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27.json).

## Actualización de evidencia y estado — 2026-12-04

El resumen allowlist de [evidencia saneada](evidencias/resumen-saneado-20261204.json) registra las ejecuciones nuevas sin incluir correlaciones, identificadores de personas o datos de negocio, correos, tokens, credenciales, cuerpos HTTP, logs crudos ni runtime. Los JSON originales permanecen fuera del expediente versionado. Las ejecuciones sin fecha UTC en su artefacto se registran sin inventar una fecha.

- Los tres laboratorios `RUN-E3-P02P03-30/-31/-32` aprobaron 90/90 checks cada uno, 31 eventos HTTP y cero errores JavaScript. Se ejecutaron sobre H2 aislado con React de producción. Los tres comparten hashes de fuente y `dist` del frontend; el hash del JAR backend es distinto en cada RUN y está registrado individualmente en el resumen. El P05 de estos RUN usa un `dueAt` adelantado en el fixture: no es evidencia de espera natural.
- La matriz de rol R01 aprobó 18/18 checks. La expiración natural de sesión se observó por separado en `/api/auth/me` después de aproximadamente 20 minutos, con rechazo 401; esto no es una consulta GraphQL posterior al TTL.
- Las regresiones UI `rerun7/8` aprobaron 17/17 checks cada una; Inventory `rerun13` aprobó 37/37, incluidos filtros individuales y persistencia de metadatos tras recarga y reautenticación. Los IDs asignados para los JSON que no incluían `run_id` se identifican como asignados al registro. Son ejecuciones automatizadas H2, no PMR manual.
- Los checks de recibo R12 (3/3) verifican autorización y códigos HTTP, pero no demuestran todos los campos del payload ni su correspondencia completa con préstamo/modalidad; R12 queda parcial. La suite backend actual pasó `SystemTest` 21/21 y `PoliciesTest` 5/5. La prueba natural ROOM (5/5) es independiente del fixture P05 y no mutó timestamps.

Al corte documentado en las matrices hay **12 requisitos aprobados y 5 parciales**: R05, R08, R11, R12 y R16. Las brechas parciales quedan explicitadas allí: pruebas con muestra/sensor son software TEST, no hardware biométrico/RFID autorizado; falta cerrar el conjunto de reglas/retención por modalidad; el payload del recibo necesita aserciones de contenido/correspondencia; y no hay una aserción directa de que el monto HOME `EXEMPT` sea 0 CLP. Estos estados no constituyen un cierre global.

Las PMR-01 a PMR-06 se mantienen **NO EJECUTADAS** en 1440×900 y 390×844. Las corridas Playwright usan emulación y no sustituyen la intervención manual. Los denominadores históricos del corte 2026-12-02 (incluidos 472/472 checks core) no se recalculan con estas ejecuciones complementarias. No se ejecutó Oracle con escrituras, SMTP real, biometría física ni RFID real; Mail usa TEST. Véanse [`matriz-final.csv`](matriz-final.csv), [`inventario-flujos.csv`](inventario-flujos.csv), [`ejecuciones.csv`](ejecuciones.csv), [`protocolos.md`](protocolos.md) e [`indice-evidencias.md`](indice-evidencias.md). `informe-final.md` queda reservado para la redacción del usuario.
