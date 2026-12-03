# Informe de validación — Evaluación de Unidad 3

**Corte de evidencia:** 2026-12-02 (incluye smoke Oracle aislado, dos ciclos ROOM/sanción, fronteras de reposición repetidas y pruebas suplementarias React/JUnit en H2 descartable)
**Repositorio / HEAD de los runs suplementarios:** `20deafa6`
**Frontend P05 RUN26/27:** SHA-256 `30f4695f97f618f5eb41aa22047e668618780b2c16f77eb7a7b6d302126a1965`
**Backend P05 RUN26/27:** snapshot `git archive HEAD`; JUnit B/C y React/H2 se ejecutaron en el árbol dirty identificado en cada JSON. Cada artefacto JAR está identificado en su RUN.
**Estado de versión:** árbol de trabajo preexistente y modificado, no congelado. Los resultados acreditan únicamente los hashes indicados; no constituyen aceptación de un futuro commit distinto.

## Dictamen

Los protocolos críticos de catálogo público, solicitud HOME y Mi cuenta GraphQL aprobaron sus criterios ejecutables; el subflujo ROOM de solicitud, entrega, morosidad, devolución y sanción persistente pasó en dos laboratorios H2 independientes (RUN26/27). R15 queda aprobado al combinar esos retornos UI con dos repeticiones JUnit de los límites de reposición; el inventario integral queda en 3/17 y 14 flujos parciales. La evaluación no se declara globalmente cerrada: persisten ramas y dependencias pendientes, el árbol no está congelado y aún no se ha repetido el snapshot desde un checkout limpio. La rúbrica exige que un tercero pueda iniciar y repetir las pruebas, no una constancia firmada de reproducción por una persona externa.

Las pruebas que escriben datos o fuerzan fallos usaron un laboratorio H2 desechable con datos sintéticos. Solo los checks de catálogo hicieron GET al Oracle compartido. No se infiere aceptación Oracle a partir de H2.

## Línea base y cambios

- P05 RUN26/27 corresponden al corte anterior `5e86d46` y al hash frontend indicado arriba. Los runs suplementarios B/C y React/H2 corresponden a HEAD `20deafa6`; sus manifiestos y hashes probados se registran en sus JSON. Todos los resultados se limitan a los árboles identificados y aún no constituyen reproducción desde checkout limpio.
- Se ajustó `WWW/Biblioteca en React/src/Account.tsx`: una falla de la política de Payments ya no borra la respuesta parcial válida de GraphQL; se identifica la política como no disponible y se ofrece reintento. Los errores de solicitudes no se representan como listas vacías.
- El arnés E3 verifica Inventory caído/recuperado, permisos negativos para rol bibliotecario, persistencia/idempotencia y errores parciales GraphQL. Se añadieron wrappers y un lanzador Docker versionados para reproducir el laboratorio.
- `corepack pnpm@10.34.3 typecheck`, `build` y `test:paths` (6/6) pasaron después del cambio frontend.
- El Oracle existente se recuperó con `docker start`, conservando `bec-caso16_oracle-data`; quedó healthy. La causa del exit 255 anterior sigue desconocida (`OOMKilled=false`). No se detuvo ni mutó en esta evaluación.

## Resultados de protocolos críticos

| Protocolo | Evidencia final | Resultado |
|---|---|---|
| P01-A — lectura de catálogo | `RUN-E3-P01-04/-05/-06`, tres corridas | Aprobado; Oracle GET-only. React muestra 10 títulos de la página y el API informa total12; escritorio y móvil sin overflow ni errores JS. |
| P01-R — falla/recuperación Inventory | `RUN-E3-P02P03-20`–`-24`, `-26/-27`; 7 repeticiones completas | Aprobado. Durante caída: HTTP502 `DEPENDENCY_UNAVAILABLE`; tras recuperación/reintento, catálogo restablecido. |
| P01-L — límite de paginación | `RUN-E3-P01-04/-05/-06`, tres corridas | Aprobado: `size=20` HTTP200 con12 elementos; `size=21` HTTP400 `PAGINATION`; solo GET. |
| P02-A/R/L — solicitud HOME | `RUN-E3-P02P03-20`–`-24`, `-26/-27`; 7 repeticiones completas | Aprobado para HOME: HTTP201, titularidad/estado, replay y conflicto idempotente, una fila y persistencia tras login nuevo; se mantienen rechazos de sesión/rol sin mutación. |
| P03-A/R/L — Mi cuenta GraphQL | `RUN-E3-P02P03-20`–`-24`, `-26/-27`; 7 repeticiones completas | Aprobado para criterios ejecutables: titularidad, límites, trazas de servicios, parcial de Payments visible y recuperación/reintento. |
| P05 — subflujo préstamo ROOM | `RUN-E3-P02P03-26/-27`; 34/34 checks por RUN | Aprobado en H2 dos veces: solicitud/replay, entrega ACTIVE/ROOM, plazo, morosidad, devolución tardía, sanción persistida y bloqueo en sesión nueva. El atraso se indujo con un fixture `dueAt` H2; no demuestra reloj real ni aceptación Oracle. |

Los nueve escenarios P01-A/R/L, P02-A/R/L y P03-A/R/L suman **55/55** repeticiones completas: P01-A/L tres cada uno y los restantes siete cada uno. P05 añade dos repeticiones completas; no se cuenta como nuevo flujo del inventario. `RUN-E3-P02P03-25` queda como intento de arnés incompleto: 73/73 checks globales y 18 checks P05 pasaron antes de un timeout del selector de Morosidad, previo al fixture; no se cuenta como repetición completa. `RUN-E3-P02P03-19` y demás RUN incompletos siguen documentados en `ejecuciones.csv` sin atribuir fallos de producto cuando la causa fue el arnés.
## Métricas y denominadores

Las métricas se limitan al alcance E3 documentado en este expediente; no son una nota académica ni un porcentaje de calidad global.

| Métrica | Cálculo | Resultado |
|---|---|---|
| Cobertura de diseño del inventario | Flujos con objetivo, riesgo, criterio, protocolo y dependencia registrados / 17 flujos inventariados | 17/17 = 100% de diseño/mapeo. No implica que todos estén probados o aprobados. |
| Ejecución de plan crítico | Repeticiones aprobadas de los nueve escenarios P01/P02/P03 / repeticiones completas ejecutadas sobre el hash identificado | 55/55 = 100%; P01-A/L=3 cada uno y P01-R/P02/P03=7 cada uno. |
| Aprobación observada de checks en corridas finales exitosas | Checks aprobados / ejecutados en 10 RUN completos del core | 472/472 = 100%; excluye RUN25 incompleto y las pruebas complementarias Oracle/Policies. |
| Logro integral del inventario | Flujos cuyo criterio de aceptación E3 está demostrado completamente / 17 flujos | 3/17 = 17,6% (R03, R15 y R17). Catorce permanecen parciales por ramas o requisitos no demostrados. Esta métrica estricta no oculta los subflujos aprobados. |

El conteo de logro integral distingue estado **APROBADO**, **PARCIAL** y **NO EJECUTADO** por flujo en `inventario-flujos.csv` y `matriz-final.csv`. El hecho de que haya cobertura de diseño no permite reportar los flujos parciales como logrados. No se midieron tiempos de respuesta/carga, capacitación de usuarios, aprendizaje menor a cuatro horas ni tasa de error humano menor al 1%; no se extraen conclusiones de rendimiento o usabilidad.

## Alcance pendiente y límites de validez

- **Congelación y reproducibilidad de entrega:** el árbol Git continúa sucio por cambios preexistentes y cambios de evaluación. No se creó commit ni se mezcló el trabajo ajeno. Falta fijar el snapshot candidato y repetirlo desde un checkout limpio, comprobando que las instrucciones permitan a un tercero iniciar y repetir las pruebas; no se requiere ni se afirma una firma externa.
- **Cobertura funcional:** el subflujo ROOM P05 pasó dos veces en H2, incluido el ciclo de devolución/sanción; el `dueAt` se adelantó como fixture y no prueba reloj real ni fronteras de vencimiento ROOM. La suite suplementaria JUnit A aporta otras ramas y solo cubrió +1799/+1800 s; las ejecuciones B/C repitieron T11 y comprobaron `RESHELVING` a +1799 s y `AVAILABLE` a +1800/+1801 s. Junto con los retornos UI P05 RUN26/27, esto satisface R15. Siguen pendientes la matriz completa de roles, TTL natural y los criterios restantes de los flujos parciales. R02 y R16 no se elevan.
- **Dependencias externas y negocio:** SMTP real, biometría física y RFID real quedan expresamente fuera del alcance acordado; se usaron adaptadores TEST/sintéticos y control de salida software-only. La frontera R15 se verificó con reloj mutable H2, no con una espera natural de 30 minutos ni Oracle; la morosidad ROOM por reloj natural sigue pendiente por separado.
- **GraphQL:** el límite de profundidad configurado es 6; el esquema actual no permite formar una selección válida que lo exceda. No se inventó una consulta inválida para afirmar cobertura. La complejidad >100 sí fue rechazada.
- **Oracle/Evaluación 2:** al corte RUN24 la comprobación Oracle de esta evaluación era solo lectura. Posteriormente se ejecutó un smoke de escritura API en Oracle desechable (ver actualización del 2026-12-02 abajo); la aceptación ORA03–ORA12 sigue incompleta y el perfil Oracle versionado no se reprodujo sin workaround (I-E3-08).
- **Equipo:** Sebastián Huerta trabajó en Figma y el documento de evidencia de E1; Tomás Cano integró el frontend; Eduardo Rodríguez desarrolló el backend; Miguel Huerta se atribuye el trabajo E3 realizado hasta ahora. No se asignan porcentajes ni aportes adicionales sin respaldo. La sección permanece como `[Sección]`.
- **Alcance condicional:** ADR-001 documenta por qué no se incorporó analítica independiente y ADR-002 por qué gRPC no aplica al diseño actual. No se reportan como defectos pendientes sin revisar esas decisiones.

## Cierre recomendado

La evidencia respalda los escenarios críticos y el subflujo ROOM P05 en la versión identificada. La Evaluación 3 aún no está finalizada integralmente: deben resolverse o delimitarse los criterios parciales, fijar y repetir el snapshot desde un checkout limpio y completar la aceptación Oracle ORA03–ORA12 en una instancia descartable. La documentación debe permitir que otra persona reproduzca las pruebas; no se afirma que un tercero ya las haya ejecutado. Consultar `indice-evidencias.md`, `matriz-final.csv`, `bitacora-integracion.csv`, protocolos e incidencias para la cadena de evidencia.

## Actualización de cierre de pruebas — 2026-12-02

Esta actualización supersede los conteos de la actualización anterior; los RUN históricos permanecen inmutables. RUN26/27 usaron frontend SHA-256 `30f4695f97f618f5eb41aa22047e668618780b2c16f77eb7a7b6d302126a1965`, backend `git archive HEAD`, H2 sintético, imagen Maven/Temurin fijada por digest y Playwright/Chromium. El árbol de trabajo estaba sucio y no congelado; cada build JAR se identifica en su JSON y los hashes de JAR difieren entre corridas.

- `RUN-E3-P02P03-25`: intento incompleto del arnés, 73/73 checks globales aprobados y 18 checks P05 antes de timeout al seleccionar Morosidad. Falló antes del fixture; no hubo ajuste de base ni prueba de devolución/sanción. Se conserva, pero no cuenta como RUN completo.
- `RUN-E3-P02P03-26` y `-27`: PASSED, 90/90 checks por RUN; 34/34 checks P05 por corrida. Cada uno registra 31 eventos HTTP, 23 trazas y 19 capturas, cero errores JavaScript, y cleanup de servicios/Vite temporal, 12 contenedores, red y runtime H2. Oracle no se usó.
- P05 validó desde UI solicitud ROOM HTTP201 con idempotencia/replay y una sola fila; emisión ACTIVE/ROOM y `dueAt` conforme a `roomHours`/fin de día local; copia ROOM y rechazo de salida por el adaptador software. Morosidad API/UI quedó vacía antes del vencimiento y visible tras el fixture. La devolución tardía aplicó una jornada de sanción, persistió loan CLOSED/item RETURNED/copy RESHELVING y `readyAt=returnedAt+30 min`; una sesión nueva mostró la sanción y su nueva solicitud recibió 409 `READER_SANCTIONED`, sin fila adicional ni mutación de otro ejemplar.
- Para no esperar tres horas reales, se movió directamente `dueAt` de un préstamo/copia sintéticos en las bases H2 de Orders e Inventory, detenidas durante el helper aislado (`--network none`); una fila fue actualizada en cada base. `real_clock_waited=false`: P05 no demuestra vencimiento por reloj, fronteras temporales ROOM ni integración Oracle. La biometría y la salida usaron adaptadores de prueba/software; acreditar SMTP real, biometría física o RFID real está fuera del alcance acordado. P05 aporta la UI de devolución/`readyAt`; JUnit B/C añadieron el estado posterior +1801 s a las comprobaciones +1799/+1800 s y, en conjunto, cierran el criterio funcional R15.
- RUN26 y RUN27 son seeds/copias distintos e independientes. Copias verificadas: `BEC-0003-1` y `BEC-0010-1`; JSONs incluyen timestamps de emisión, fixture, sanción y reposición, correlaciones, capturas y limpieza. RUN25 queda separado y no se mezcla con estas dos repeticiones completas.

### Métricas acumuladas actualizadas

| Métrica | Resultado y denominador | Interpretación |
|---|---:|---|
| Cobertura de diseño | 17/17 flujos inventariados con criterio y trazabilidad | Cobertura documental; no equivale a ejecución/aceptación. |
| Ejecución de escenarios críticos | 55/55 repeticiones aprobadas en nueve escenarios | P01-A/L=3 cada uno; P01-R=7; P02-A/R/L=7 cada uno; P03-A/R/L=7 cada uno. |
| Checks en RUN completos del core | 472/472 checks en diez RUN exitosos | Ocho RUN anteriores sumaban292; RUN26/27 agregan90 cada uno. RUN25 incompleto queda excluido. Oracle-write, PoliciesTest y SystemTest complementan, no se agregan a este denominador. |
| Subflujo P05 ROOM | 68/68 checks en dos RUN H2 independientes | Evidencia de subflujo, no cuenta como flujo 18 ni aprueba por sí sola requisitos completos. |
| Logro integral de flujos | 3/17 (17,6%); 14/17 parciales | R03, R15 y R17 quedan integrales; R02 y R16 se conservan PARCIALES. |

No se declara finalización global de E3. Siguen pendientes fijar/repetir el snapshot desde checkout limpio, aceptación Oracle ORA03–12 e I-E3-08, vencimiento ROOM por reloj natural, TTL natural, ramas parciales restantes y mediciones de rendimiento/usabilidad. JUnit B/C comprobaron +1799, +1800 y +1801 s; junto con P05, R15 está APROBADO funcionalmente, sin afirmar espera de pared ni aceptación Oracle. La reproducción limpia aún no se ejecutó. SMTP real, biometría física y RFID real están fuera del alcance acordado, no son pruebas pendientes.

### Evidencia complementaria posterior — 2026-12-02

- **Oracle, escritura aislada:** `RUN-E3-ORACLE-WRITE-20261202C` aprobó 6/6 operaciones de API en un proyecto/volumen descartable; no se atribuye a HEAD ni a aceptación ORA05/09/03–12. Requirió workaround TLS temporal (I-E3-08); el Oracle compartido no recibió escrituras ni reinicios.
- **Regla de sanción:** decisión explícita del usuario para esta entrega, no provisional: un día de bloqueo por día o fracción, máximo30. `PoliciesTest` pasó5/5; `T_UNIT_03` cubre vencimiento exacto, +1 s y tope30. RUN26/27 añaden el ciclo de un día integrado/persistido en H2, pero R16 sigue PARCIAL por el criterio completo pendiente. JUnit B/C (21/21 `SystemTest` cada una) repitió T11 y verificó RESHELVING a +1799 s y AVAILABLE a +1800/+1801 s.
- **UI suplementaria:** `RUN-E3-UI-H2-20261202A` aprobó 16/16 grupos, 101 eventos HTTP y cuatro viewports, sin errores JavaScript. No afirma persistencia DB independiente, no es PMR manual ni se suma al denominador core.
- **Equipo:** Sebastián Huerta trabajó en Figma y el documento de evidencia de E1; Tomás Cano integró el frontend; Eduardo Rodríguez desarrolló el backend; Miguel Huerta se atribuye el trabajo E3 realizado hasta ahora. No se asignan porcentajes ni aportes adicionales sin respaldo. La sección permanece como `[Sección]`.

Ver [índice de evidencias](indice-evidencias.md), [matriz](matriz-final.csv), [ejecuciones](ejecuciones.csv), [protocolos](protocolos.md) e incidencias. Los JSON RUN25–27, las suites JUnit A/B/C y la [prueba React/H2](evidencias/ui-h2/RUN-E3-UI-H2-20261202A/RUN-E3-UI-H2-20261202A.json) documentan provenance y límites; las pruebas suplementarias no son aceptación Oracle ni cierre integral del expediente.

### Evidencias de repetición ROOM

- [`RUN-E3-P02P03-27` JSON](evidencias/p02-p03/RUN-E3-P02P03-27/RUN-E3-P02P03-27.json)
