# Protocolo de aceptación Oracle — ejecución parcial comprobada

**Actualización 21-11-2026:** Docker/WSL ya está habilitado. Se construyó la
imagen con Java/Oracle PKI, se recuperó el volumen original y se comprobaron
los siete esquemas, V001/V002, ambos procedimientos `VALID`, JDBC/TCPS positivo,
sembrado y **25 comprobaciones del React contra Oracle**. Evidencia:
[arranque y validación saneada](../evidencias/oracle/arranque.json) y
`WWW/Biblioteca en React/evidencias-oracle/react.json`.

La aceptación completa no está cerrada: la tabla distingue pruebas completas,
parciales y pendientes. Los JUnit H2, la interfaz anterior y las mediciones
históricas conservan su perfil; no se convierten en resultados Oracle.

## Preparación

**Resguardo obligatorio:** en el entorno compartido `bec-caso16`, Oracle está en uso y el Gateway ocupa `127.0.0.1:8443`. No detener, reiniciar, escribir ni reutilizar su volumen/runtime. El wrapper `scripts/deploy.py` usa el nombre de proyecto Compose fijo de `compose.yaml` y no acepta `-p`; un `--runtime` diferente no basta para aislar el volumen ni los contenedores. No usar aquí sus acciones `init`, `up` o `down` para aceptación.

1. Instalar Docker Engine/Compose compatible, JDK 21, `keytool`, Python y dependencias. Reservar al menos 6 GB para una instancia desechable.
2. Elegir un nombre de proyecto único, un runtime nuevo que no exista y un puerto loopback libre. No detener ningún servicio para liberar puertos. El runtime Oracle crea credenciales, claves, certificados y `01-bec.sql`; nunca reutilizar ni publicar esos archivos.
3. Ejecutar `setup.py` con `--runtime`, `--base-port`, `--gateway-port`, `--docker --profile oracle`. El `gateway-port` debe coincidir con el puerto de escucha dentro del contenedor y el destino del publish. Si el host no tiene JDK/`keytool`, usar una herramienta efímera sin red con el runtime montado en una ubicación aislada.
4. Antes de iniciar contenedores, preparar un override Compose temporal que asigne tags de imagen exclusivos a todos los servicios y reemplace (no agregue) el publish fijo del Gateway. Renderizar `docker compose -p "$BEC_ORACLE_PROJECT" -f compose.yaml -f compose.oracle.yaml -f "$BEC_ORACLE_OVERRIDE" config --format json`; comprobar el nombre del proyecto, tags, runtime/bind mounts, volumen, redes internas y puerto. Verificar también que no existan recursos con ese proyecto y que el puerto esté libre. Si algo no coincide, no ejecutar `up`.

Solo después de aprobar esas verificaciones, usar desde `WWW/entrega_caso16/`:

```bash
export BEC_ORACLE_PROJECT='bec-e3-oracle-<identificador-unico>'
export BEC_RUNTIME='/ruta/nueva-y-aislada/runtime'
export BEC_ORACLE_OVERRIDE='/ruta/privada/al/override-compose.yaml'
export BEC_GATEWAY_PORT='19443' # ejemplo: comprobar disponibilidad antes de usarlo
export BEC_UID="$(id -u)"
export BEC_GID="$(id -g)"
python3 scripts/setup.py --runtime "$BEC_RUNTIME" --base-port 9100 \
  --gateway-port "$BEC_GATEWAY_PORT" --docker --profile oracle
docker compose -p "$BEC_ORACLE_PROJECT" -f compose.yaml -f compose.oracle.yaml \
  -f "$BEC_ORACLE_OVERRIDE" config --format json
docker compose -p "$BEC_ORACLE_PROJECT" -f compose.yaml -f compose.oracle.yaml \
  -f "$BEC_ORACLE_OVERRIDE" up -d --build
docker compose -p "$BEC_ORACLE_PROJECT" -f compose.yaml -f compose.oracle.yaml \
  -f "$BEC_ORACLE_OVERRIDE" ps
```

La configuración debe mostrar únicamente el proyecto, imágenes, volumen/redes y runtime exclusivos. No compartir los tags `bec-caso16:1.0` / `bec-oracle-java:1.0` ni el volumen `oracle-data` prefijado por otro proyecto. Tras `up`, antes de cualquier prueba funcional, inspeccionar labels Compose, IDs, puertos publicados y mounts reales de todos los contenedores. Generar el runtime solo una vez y nunca sobreescribirlo para “recuperar” el volumen. `up`/bootstrap puede crear usuarios y schemas: ejecutarlo únicamente sobre la instancia desechable verificada. No se necesita introducir una contraseña Oracle manual. Véase [recuperación y credenciales](recuperacion_oracle.md). No publicar el runtime ni logs iniciales que puedan contener la clave administrativa.

El bootstrap SQL crea siete usuarios `BEC_AUTH`, `BEC_CLIENTS`, `BEC_INVENTORY`, `BEC_ORDERS`, `BEC_PAYMENTS`, `BEC_NOTIFICATIONS`, `BEC_MAIL`; se conecta como cada propietario antes de crear sus objetos. No otorga `SELECT ANY TABLE`, DBA ni acceso cruzado. Gateway y GraphQL no reciben usuario Oracle ni red de datos.

## Lista de aceptación con evidencia obligatoria

| ID | Prueba a ejecutar | Resultado exigido | Estado actual |
|---|---|---|---|
| ORA01 | Versión de imagen/Oracle, `compose ps`, registro de digest y recursos | Imagen descargada, Oracle y diez aplicaciones estables | COMPROBADO: arranque; digest, límites y 11 contenedores en arranque.json. No es un soak de producción |
| ORA02 | Consultar objetos y errores de compilación | Siete repositorios V001, V002 inventory/orders, procedimientos VALID y sin errores | COMPROBADO: validate.sql y cero errores de compilación; repetido en C aislado con `BEC_SCHEMA_VALIDATION=OK`, cero códigos ORA/PLS/SP2 y cero objetos INVALID ([evidencia C](../evidencias/oracle/oracle-isolated-C-20261202.json)) |
| ORA03 | JDBC por TCPS/2484 con CA y DN CN=oracle | Conexión válida; CA incorrecta o DN incorrecto falla | PARCIAL: no se ejecutó el cliente JDBC TCPS explícito contra Oracle; los positivos/negativos de CA y hostname fueron contra HTTPS del Gateway y no cuentan para este criterio. JDBC TCPS positivo y negativos CA/DN siguen pendientes |
| ORA04 | Con credencial BEC_CLIENTS intentar leer BEC_ORDERS.BEC_RECORDS | ORA-00942/ORA-01031; no acceso cruzado | COMPROBADO en C aislado: identidad autenticada BEC_CLIENTS; lectura cruzada rechazada con ORA-00942 ([evidencia C](../evidencias/oracle/oracle-isolated-C-20261202.json)) |
| ORA05 | Inscripción/activación/login, catálogo y solicitud mediante HTTPS | Persistencia real en esquemas Oracle, validaciones y titularidad intactas | COMPROBADO en C aislado para el flujo API sintético: inscripción válida/inválida, activación por Mail TEST, login, catálogo, solicitud ROOM, lectura de titularidad propia y rechazo cross-owner; no implica aceptación global ni prueba UI/PMR ([evidencia C](../evidencias/oracle/oracle-isolated-C-20261202.json)) |
| ORA06 | Entrega HOME y ROOM con RUN/muestra TEST, devolución y recibo | Plazos por ítem; HOME autorizado para salida software y ROOM no | PENDIENTE |
| ORA07 | `bec_tick_inventory` en sandbox con tiempos de frontera | A los 1799 s RESHELVING; a los 1800 s AVAILABLE; sin liberación temprana | PENDIENTE |
| ORA08 | `bec_tick_orders` repetido en sandbox con préstamo HOME vencido | Una entrada OVERDUE por préstamo/día; outbox leído y correo TEST enviado una vez | PENDIENTE |
| ORA09 | Reinicio de contenedores sin eliminar volumen | Identificadores, préstamos, sanciones y deduplicación conservados | PARCIAL: reinicio del Oracle existente conserva catálogo/cuentas/claves; en Oracle descartable, reiniciar únicamente Inventory conservó un documento; reinicio de la BD/stack y préstamos/sanciones/deduplicación pendientes |
| ORA10 | Desde el host, probar puertos de backend/BD y ruta privada sin firma | Sin publicación de puertos internos; llamada privada sin identidad 403 desde red autorizada | PARCIAL: solo gateway publicado según Docker inspect; pruebas negativas de red pendientes |
| ORA11 | Detener payments/inventory/secrets y recuperar | 502/503 controlado; saga/outbox reanuda, sin stock ni evaluación duplicados | PENDIENTE |
| ORA12 | Repetir carga, restauración y flujos con perfil Oracle | Métricas propias de Oracle, respaldo restaurable y aceptación documentada | PENDIENTE |

### Actualización — escritura API en Oracle aislado, 2026-12-02

Se ejecutó `RUN-E3-ORACLE-WRITE-20261202C` como prueba acotada en un proyecto Compose y volumen descartables, separados del despliegue de uso compartido. El login de una cuenta LIBRARIAN sintética respondió HTTP 200; el `POST /api/documents` creó un documento de prueba sin copias (201); el GET de catálogo confirmó el mismo ID (200). Tras reiniciar únicamente el servicio Inventory, otro GET devolvió el documento activo (200). Se archivó por API (200) y el GET final respondió 404 `NOT_FOUND`. Resultado: 6/6 checks; el documento se archivó antes de eliminar la instancia.

Durante readiness se observaron dos respuestas GET 502 transitorias mientras Inventory reiniciaba; una vez disponible, la lectura se recuperó. La imagen Gateway y el JAR están identificados en [el JSON saneado de ejecución](../../Biblioteca%20en%20React/evaluacion-3/evidencias/oracle-write/RUN-E3-ORACLE-WRITE-20261202C.json), pero no se afirma que correspondan a HEAD. No hubo interfaz React, préstamo, sanción, reservas ni pruebas de TCPS negativas; este smoke no completa ORA05/ORA09 ni ORA03–ORA12.

El perfil versionado no registró FREEPDB1 con su TLS listener en esta ejecución. Se usaron copias temporales normalizadas a LF y una copia aislada del `tls.sh` del despliegue vigente que añade el registro IPC/`LOCAL_LISTENER`; no se cambió el repositorio para ese workaround. La causa y acción reproducible están en la incidencia E3 I-E3-08. Se retiraron cinco contenedores, tres redes, el volumen `bec-e3-oracle-write-20261202c_oracle-data` y el runtime. El Oracle compartido y su volumen original permanecieron en servicio y no recibieron escrituras ni reinicio; sus comprobaciones posteriores fueron solo GET.

### Ejecución complementaria — candidato Oracle C, 2026-12-02

En el proyecto desechable `bec-e3-oracle-isolated-20261202c` se repitió la validación SQL de solo lectura (ORA02), se comprobó el aislamiento entre esquemas (ORA04) y se ejercitó el flujo sintético de alta, activación, login, catálogo y solicitud por API HTTPS (ORA05). La lectura de `BEC_ORDERS.BEC_RECORDS` como BEC_CLIENTS devolvió el rechazo esperado ORA-00942. El flujo API usó CA y hostname verificados, Mail TEST sin entrega a Internet, dos lectores de seed y doce títulos/24 copias sintéticos; la solicitud ROOM se canceló. No se imprimieron ni conservaron credenciales, tokens, identificadores personales, cuerpos de solicitudes ni logs crudos. El detalle saneado está en [oracle-isolated-C-20261202.json](../evidencias/oracle/oracle-isolated-C-20261202.json).

El Oracle C quedó healthy con su volumen exclusivo; los 11 servicios del candidato permanecieron activos y los proyectos compartidos Oracle/H2 siguieron detenidos. Solo el Gateway publicó `127.0.0.1:19445`; Oracle no publicó puertos. Se registró el SHA-256 del JAR Gateway, pero no un digest de imagen ni vínculo del artefacto a HEAD. Siete contenedores de aplicación tenían 32 reinicios históricos antes de la ejecución; sus contadores no cambiaron durante el flujo, lo que no constituye un soak.

La comprobación HTTPS de CA/hostname, incluidos CA no confiable y hostname incorrecto, fue contra el Gateway y **no acredita ORA03**. Sigue pendiente probar explícitamente JDBC por TCPS/2484 contra Oracle con DN `CN=oracle`, tanto en positivo como con CA/DN incorrectos. Esta evidencia es suplementaria: no incluye UI/Playwright, PMR manual, hardware biométrico/RFID ni SMTP real, no modifica los denominadores core y no cierra la aceptación global. El candidato C permaneció activo con sus datos sintéticos; no se ejecutó cleanup.

### Inspección SQL de solo lectura

Desde la raíz del backend, abrir una consola local dentro del contenedor; no escribir contraseñas en un historial de comandos. Estas variables deben identificar el proyecto/runtime desechable ya verificado:

```bash
export BEC_RUNTIME='/ruta/nueva-y-aislada/runtime'
export BEC_UID="$(id -u)"
export BEC_GID="$(id -g)"
export BEC_ORACLE_PROJECT='bec-e3-oracle-<identificador-unico>'
export BEC_ORACLE_OVERRIDE='/ruta/privada/al/override-compose.yaml'
docker compose -p "$BEC_ORACLE_PROJECT" -f compose.yaml -f compose.oracle.yaml \
  -f "$BEC_ORACLE_OVERRIDE" exec oracle sqlplus / as sysdba
```

En SQL*Plus:

```sql
ALTER SESSION SET CONTAINER = FREEPDB1;
SELECT owner, object_name, status
  FROM dba_objects
 WHERE owner IN ('BEC_INVENTORY','BEC_ORDERS')
   AND object_type='PROCEDURE';
SELECT owner, name, line, position, text
  FROM dba_errors
 WHERE owner LIKE 'BEC_%'
 ORDER BY owner, name, sequence;
SELECT owner, table_name
  FROM dba_tables
 WHERE owner LIKE 'BEC_%'
 ORDER BY owner, table_name;
```

Solo el operador de aceptación usa SYS para inspección. La aplicación nunca lo usa. Registrar versiones de `BEC_SCHEMA_VERSION` conectándose como cada propietario. `SHOW ERRORS` en el bootstrap es informativo: verificar **explícitamente** que no queden objetos INVALID antes de aceptar el despliegue.

### Sembrado y pruebas web

Con los servicios sanos, sembrar **solo si ese runtime no tiene seed-state.json**:

```bash
python3 scripts/seed.py --runtime "$BEC_RUNTIME" --titles 12
python3 scripts/verify_oracle.py
```

El segundo comando contrasta el JAR desplegado, SQL de solo lectura, catálogo,
estado Docker y la evidencia React Oracle ya generada. No ejecuta por sí solo
todo el E2E: para repetirlo, seguir el README de React, copiar `/app/bec.jar`
desde el contenedor y pasarlo a `test_ui.py --backend-artifact`.
No confundirlo con `target/bec.jar`, que puede tener otro hash.

El sembrado de 12 títulos/24 ejemplares/dos lectores y los 25 checks React ya
se ejecutaron. Las pruebas ORA restantes siguen siendo un plan. `seed.py`
funciona por la API pública. `load.py` suma `/proc` de los diez PID locales:
para Docker debe adaptarse el monitor a `docker stats`/cgroups; no usar cifras
de procesos locales como si fueran contenedores Oracle.

### Fronteras de tiempo en sandbox

Los procedimientos reciben un instante ISO-8601 y **no hacen COMMIT**; el worker Java los invoca automáticamente cada segundo dentro de una transacción con el cerrojo `BEC_LOCK`. No requieren permisos `DBMS_SCHEDULER`. Para ORA07/08 preparar datos **solo en una BD descartable**, detener los workers de inventory/orders y ejecutar como el dueño correspondiente:

```sql
SELECT id FROM bec_lock WHERE id=1 FOR UPDATE;
EXEC bec_tick_inventory('2026-11-20T15:29:59Z');
-- Inspeccionar estado/payload del ejemplar con readyAt=15:30:00Z.
EXEC bec_tick_inventory('2026-11-20T15:30:00Z');
-- Debe cambiar a AVAILABLE exactamente en esta frontera.
ROLLBACK;
```

Análogo para `bec_tick_orders` dos veces con el mismo día y préstamo vencido, comprobando un único OUTBOX. Adaptar instantes al fixture real y conservar consultas/estados antes y después. No ejecutar un tiempo futuro artificial sobre datos de biblioteca en uso.

### Puertos, recuperación y cierre

- En el perfil Compose base del histórico, el Gateway publicaba `127.0.0.1:8443`; una corrida aislada debe usar y documentar su propio puerto loopback validado. `private` y `data` son redes internas; gateway no está en `data`.
- La BD escucha TCPS/2484 para aplicaciones; el TCP local de inicialización no está publicado al host. Verificar listener, DN y confianza real antes de ORA03.
- `healthcheck.sh` del contenedor no sustituye la conexión JDBC ni la aceptación de cada servicio.
- Guardar evidencia saneada: fecha UTC, digest JAR/imagen, versiones, pruebas, estados y conteos. **Eliminar** contraseñas, tokens, foto, huella y SQL de bootstrap antes de adjuntar.
- Finalizar solo el proyecto desechable previamente identificado con el mismo `docker compose -p "$BEC_ORACLE_PROJECT" ... down`; comprobar de nuevo el project label antes de ejecutarlo. No usar `scripts/deploy.py down`, no añadir `-v` y no borrar volúmenes para “arreglar” una migración sin respaldo y autorización. No ejecutar cleanup contra `bec-caso16` ni otros proyectos activos.

Si falla la wallet, la sintaxis Oracle JSON, la imagen o el arranque, conservar el resultado como fallo y corregirlo/repetirlo: no sustituir silenciosamente Oracle por H2. Al aprobar ORA01–12, actualizar ADR-003 y la matriz de trazabilidad con evidencia nueva.
