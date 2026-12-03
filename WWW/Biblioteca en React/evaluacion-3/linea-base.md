# Línea base E3 — BL-E3-01

**Fecha de registro:** 2026-11-30 (UTC).  
**Repositorio:** `INF301-Biblioteca-BEC`.  
**HEAD observado:** `5e86d46` (`fix(frontend): guarda imágenes del rediseño en Git LFS`).  
**Estado Git:** 261 rutas reportadas modificadas antes de crear este expediente. No se limpiaron ni sobrescribieron. La comparación ignorando finales de línea no mostró diferencias de texto en `WWW/Biblioteca en React/src` ni en `WWW/entrega_caso16/src/main/java`; eso no convierte el árbol entero en una versión limpia.  
**Huella de `git diff --binary HEAD`:** `b14745cd0290863ba9c93c360188c56841a3d2f027b2b006af165b7ff0ec7311`.

Esta línea base identifica la versión de código por su commit y deja explícito que el árbol de trabajo no está limpio. Antes de la entrega se debe fijar una versión final (commit o snapshot identificado) y repetir contra ella los recorridos críticos. No se creó commit.

## Entorno observado

| Componente | Observación |
|---|---|
| Docker | Cliente y servidor 29.6.2; Compose v5.3.1. |
| Backend | Proyecto Compose `bec-caso16`; 11 contenedores en ejecución, Oracle healthy. Solo el gateway publica `127.0.0.1:8443`; los servicios y la base no publican puertos al host. |
| Gateway / catálogo | `GET /api/health` por HTTPS con CA del runtime: HTTP 200, `UP`. `GET /api/catalog?size=1`: HTTP 200, total 12 y 1 elemento retornado. Son comprobaciones de solo lectura, no una prueba completa de UI. |
| React | No había servidor en 5173 ni `.env.local`. Runtime y URL de backend se pasan al proceso de Vite; no se escriben secretos en `.env.local`. |
| Toolchain React | Node 24.16.0 y pnpm global 11.13.1; `.mise.toml` declara Node 22 y pnpm 10.34.3. Se reinstalaron dependencias Linux con `corepack pnpm@10.34.3 install --force --frozen-lockfile`; `package.json` y `pnpm-lock.yaml` figuran modificados por EOL, pero `git diff --ignore-space-at-eol` no muestra diferencias de texto. Rolldown faltaba antes; el servidor Vite pudo iniciar después. |
| Comprobaciones estáticas | `pnpm typecheck`: PASS. `node --test scripts/paths.test.mjs`: 6/6 PASS. Son controles técnicos, no recorridos funcionales E3. |
| Toolchain E2E | El RUN H2-05 previo usó Java Temurin 21.0.13.1/Maven 3.9.9 temporales; esa instalación ya no está. Los protocolos P02/P03 actuales usan la imagen Docker fijada `maven@sha256:3a4ab3276a087bf276f79cae96b1af04f53731bec53fb2e651aca79e4b10211e` (Temurin 21.0.7, Maven 3.9.9 y keytool), wrapper bridge dedicado por RUN, Playwright Python 1.55.0 y Chromium 140.0.7339.16 fuera del repositorio. No se instalaron paquetes del sistema ni dependencias en la aplicación. |
| E2E aislado | `test_frontend_local.py` compila desde backend archivado en HEAD y levanta runtime H2 temporal con datos sintéticos; cada runtime se eliminó al finalizar. RUN-E3-H2-01 conserva la falla inicial de timing del correo. Dos diagnósticos P05 posteriores y la suite completa RUN-E3-H2-05 pasaron; el arnés ahora espera el mensaje inicial antes del reenvío y redacta tokens en la captura. H2-05: 25/25 comprobaciones UI y 16/16 grupos de recorridos, sin errores JavaScript. Ver `evidencias/h2/`. |

## Alcance de esta línea base

Los siguientes puntos describen el estado inicial observado el 2026-11-30. El addendum del 2026-12-01 registra las ejecuciones y correcciones posteriores; no interpretar el estado inicial como el vigente.

- Las comprobaciones del backend activo son de lectura. No se modificaron solicitudes, préstamos, reservas, lectores ni pagos.
- Las evidencias históricas de H2/Oracle de otras fechas y hashes son antecedentes, no resultados de esta versión.
- Al corte inicial, `P01-A` se había aprobado dos veces con capturas de escritorio/móvil; `P01-L` se había comprobado una vez por GET y `P01-R` seguía pendiente de laboratorio. Ver addendum para el cierre posterior de P01.
- Al corte inicial, H2-05 demostraba recorridos funcionales en runtime sintético, no una validación Oracle ni cierre completo de CA02/CA03. Persistencia, idempotencia/conflicto, titularidad, agregación de cuatro servicios y recuperación se abordaron en los RUN H2 posteriores del addendum.
- Los recorridos H2 mutantes no alteran Oracle. Sus datos y credenciales temporales se destruyeron al concluir el runner.
- El contenido de los archivos de credenciales/runtime y sus valores no se copian aquí.
- El hash fuente frontend de los RUN H2 es `7c5d9f083b8a99448e3283e9b815eb42c46b2d7066a99d66468729121fb26de3`; el arnés `scripts/test_frontend_workflows.py` quedó con SHA256 `b329eaa47d89a25b09fc15710350de4c6febdfca5ee0ae150d4cc16a3ad4b837` tras corregir la espera y la redacción de tokens. El árbol sigue sucio y no congelado.

## Rebase y resultados vigentes — 2026-12-01

- **Identificación de código:** HEAD `5e86d46`; frontend probado SHA256 `30f4695f97f618f5eb41aa22047e668618780b2c16f77eb7a7b6d302126a1965`. Para P02/P03 el backend se reconstruye desde `git archive HEAD`; cada informe JSON registra su propio hash de JAR y del runner. Este SHA identifica las entradas de frontend consideradas por el runner, pero no congela todo el árbol ni reemplaza un tag/snapshot de entrega. El árbol ya estaba dirty (261 rutas observadas al comienzo) y además ahora contiene el cambio intencional E3 en `src/Account.tsx`; no se descartaron cambios ajenos.
- **Controles de compilación:** después del cambio de `Account.tsx`, `corepack pnpm@10.34.3 typecheck`, `build` y `test:paths` (6/6) pasaron.
- **P01-A/P01-L:** `RUN-E3-P01-04/-05/-06`, todos con el hash frontend anterior, pasaron 11/11 checks cada uno contra el Oracle existente por GET. En 1440×900 y 390×844 la página visible de 10 títulos coincide con la respuesta del API (total 12), sin overflow ni errores JS. `size=20` devuelve 12; `size=21` HTTP 400 `PAGINATION`.
- **P01-R:** tres H2 aislados independientes, `RUN-E3-P02P03-20/-21/-22`, comprobaron fallo Inventory 502 `DEPENDENCY_UNAVAILABLE`, ausencia de datos obsoletos y recuperación por reintento; también se verificó el error móvil sin overflow.
- **P02:** `RUN-E3-P02P03-20/-21/-22`, tres H2 recién sembrados (12 títulos/24 copias/2 lectores), aprobaron 22/22 checks cada uno: solicitud HOME desde React, sesión/titularidad, POST 201, replay, conflicto de idempotencia, una fila persistida, copia `HELD`, nuevo login, no-session/token revocado y denegación 403 a bibliotecario sin mutación.
- **P03:** en los mismos tres RUN H2 pasaron 18/18 checks cada uno. Mi cuenta agrega Clients, Orders, Inventory y Payments con correlación; se probaron ownership, no-session, límites `first=20/21`, cost >100, caída de Payments, presencia de campos parciales, error localizado de política, reintento y recuperación. El cambio de `src/Account.tsx` separa errores parciales por subsistema; no se alteró backend.
- **Errores históricos:** RUN17/18 continúan archivados con 39/40 checks, antes del cambio de UI. RUN19 conserva 47 checks previos pasados y error del arnés por comparar `EXEMPT` con el texto UI `Sin cobro`. No se reescriben ni se cuentan como fallas de la versión actual; RUN20/21/22 son tres repeticiones completas posteriores.
- **Oracle compartido:** el mismo contenedor se inició con `docker start`, conservando `bec-caso16_oracle-data`; su exit 255 original permanece sin causa conocida (`OOMKilled=false`). Quedó healthy y API health/catalog respondió 200/total 12. Las pruebas `RUN-E3-P01-04/-05/-06` fueron GET-only. No se ejecutó escritura, parada ni reinicio posterior del Oracle.
- **Servicios al cierre:** Vite preexistente permanecía activo en `127.0.0.1:5173`, y HTTPS `/` y `/api/catalog?size=1` habían respondido 200, total 12. No se detuvo.
- **Límites:** H2 usa datos sintéticos y no equivale a aceptación Oracle. El TTL natural de 20 minutos no se esperó; el esquema GraphQL acíclico no permite una selección válida que exceda depth 6; ROOM, CRUD y ramas específicas pendientes se describen en la matriz. Analítica/gRPC tienen ADR de no aplicabilidad. El informe previo Oracle de E2 conserva ORA03–12 parciales/pendientes.
- RUN22 validó end-to-end el launcher versionado con imagen Docker fijada por digest y volvió a aprobar 49/49 checks; el mismo run usó un H2 desechable y no tocó Oracle.
- Al corte de esta ampliación, los resultados demostraban repetibilidad de los tres protocolos críticos sobre el hash señalado, pero el árbol no estaba congelado ni se había repetido desde un checkout limpio. La rúbrica exige que las instrucciones permitan a un tercero ejecutar las pruebas; no exige una constancia firmada de reproducción externa.

## Evidencia adicional — 2026-12-02

- **Sanción temporal:** por decisión explícita del usuario para esta entrega, la regla adoptada y no provisional es un día de bloqueo por cada día o fracción de atraso, con máximo de 30 días. `PoliciesTest` pasó 5/5; `T_UNIT_03_sancionFronteraYTope` cubre vencimiento exacto, +1 segundo y tope de 30 días. La prueba unitaria por sí sola no demuestra persistencia; posteriormente RUN26/27 probaron un ciclo integrado de un día con sanción persistida en H2. R16 sigue PARCIAL. Registro: `evidencias/policies/RUN-E3-POLICIES-UNIT-20261202A.json`.
- **Oracle aislado:** `RUN-E3-ORACLE-WRITE-20261202C` pasó 6/6 operaciones de API en una instancia y volumen descartables: login sintético, escritura, lectura, persistencia tras reinicio de Inventory, archivo y GET final 404. El JAR no se atribuye a HEAD y la prueba no fue desde UI ni cierra ORA03–12. Dos 502 transitorios durante restart fueron seguidos de recuperación. El perfil necesitó un workaround de listener TLS temporal; I-E3-08 mantiene la reproducibilidad versionada pendiente. Proyecto y volumen fueron eliminados. El Oracle compartido conservó su volumen original y no recibió writes ni restart.
- En el corte de esta anotación, R02 y R16 permanecían PARCIALES, con 2/17 flujos integrales; el árbol no estaba congelado. El smoke aislado y la suite unitaria eran evidencia suplementaria y no se sumaron a las 292 aserciones de los ocho RUN E3 finales. La actualización posterior de R15 se registra abajo.
- Aportes informados: Sebastián Huerta trabajó en Figma y el documento de evidencia de E1; Tomás Cano integró el frontend; Eduardo Rodríguez desarrolló el backend; Miguel Huerta se atribuye el trabajo E3 realizado hasta ahora. No se asignan porcentajes ni aportes adicionales sin respaldo. La sección permanece como `[Sección]`.


## Ampliación de línea base — 2026-12-02

- Se conserva HEAD `5e86d46`, frontend SHA256 `30f4695f97f618f5eb41aa22047e668618780b2c16f77eb7a7b6d302126a1965`, backend desde `git archive HEAD` y el estado del árbol no congelado descrito en la base anterior.
- `RUN-E3-P02P03-23/-24` se ejecutaron con el launcher fijado por digest, H2 recién sembrado (12 títulos, 24 copias, 2 lectores), Chromium/Playwright en desktop 1440×900 y móvil 390×844. Cada uno aprobó 56/56, 0 errores JS; ambos limpiaron 12 contenedores, bridge y runtime/credenciales.
- P02 HOME móvil (checks 12–17) y Secret Manager (scope propio HTTP200, cross-scope HTTP403 `SECRET_SCOPE`, trazas correlation saneadas) aprobaron en ambos RUN. El JSON no contiene body/token/value de secreto. P01-R, P02 y P03 actuales: cinco repeticiones H2 independientes cada uno, RUN20–24.
- Actualización acumulada: 41/41 repeticiones de nueve escenarios críticos, 292/292 assertions en ocho corridas finales, 17/17 flujos con criterio/protocolo de diseño y logro integral 2/17; 15 quedan parciales. P02 mobile y Secret Manager son casos suplementarios.
- Al corte RUN24, la repetición y el launcher no aceptaban ni cambiaban Oracle; P01-A/L eran GET-only. El contenedor Oracle y Vite preexistentes se preservaron. H2 sintético no sustituye aceptación Oracle. Después, RUN26/27 demostraron el subflujo ROOM con devolución y sanción persistida en H2 (P05, 68/68 checks); P05 no prueba reloj real ni fronteras temporales. La actualización posterior RUN B/C verificó +1799/+1800/+1801 s y, combinada con P05, cerró el criterio funcional R15. Siguen pendientes el snapshot limpio/reproducible, ORA03–12/I-E3-08, TTL natural y ramas funcionales parciales, además de métricas de rendimiento/usabilidad. SMTP real, biometría física y RFID real están fuera del alcance acordado; R02 y R16 permanecen PARCIALES.

## Actualización suplementaria — fronteras R15 y UI H2 — 2026-12-02

- Las ejecuciones JUnit independientes `RUN-E3-SYSTEM-H2-20261202B` y `-20261202C` aprobaron 26/26 métodos cada una. `SystemTest.T11_devolucionSancionYBufferExacto` confirmó RESHELVING a +1799 s y AVAILABLE a +1800 y +1801 s en ambos runs, con reloj mutable H2. Con los dos ciclos P05 RUN26/27 (retorno UI, préstamo CLOSED y `readyAt=returnedAt+30 min`), R15 pasa a APROBADO funcionalmente.
- La prueba automatizada React/H2 `RUN-E3-UI-H2-20261202A` aprobó 16/16 grupos, 101 eventos HTTP y cuatro viewports; no afirmó persistencia DB independiente y no reemplaza el PMR manual. Las tres ejecuciones suplementarias no alteran 472/472 checks core, 55/55 repeticiones ni 68/68 checks P05.
- Métricas integrales actualizadas: 3/17 flujos (R03, R15, R17), 14 parciales. R02 y R16 permanecen parciales. No se infiere aceptación Oracle ni vencimiento ROOM por reloj natural; siguen pendientes el checkout limpio, ORA03–12/I-E3-08, TTL natural, otras ramas y mediciones de rendimiento/usabilidad. SMTP real, biometría física y RFID real siguen fuera del alcance.
