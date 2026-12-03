# ADR-004 — Gratuidad, sanción de tiempo y decisiones de negocio explícitas

**Estado:** adoptada para esta entrega por decisión explícita del responsable del encargo; regla de sanción no provisional.

La rúbrica solicita un servicio de pagos. Caso16 exige sanción **en tiempo**, no multas, precios de materiales ni pasarela de cobro. Inventar dinero para “mostrar una integración” contradice el dominio.

Se implementa Payments como límite real, persistente e independiente: política MUNICIPAL_FREE, una evaluación EXEMPT/0CLP por préstamo, lectura autorizada, contrato interno idempotente y rechazo422 de toda intención monetaria del frontend. GraphQL lo integra y la saga de entrega recupera su caída. No hay proveedor bancario, webhook ni transacción económica simulada. Un supuesto pago no puede levantar una sanción.

Parámetros configurables de esta implementación para valores que el caso no cuantifica; no se atribuyen a una decisión explícita del usuario ni a una aprobación institucional:

- Cada documento tiene homeDays1–30 y roomHours1–8; sala termina como máximo a23:59:59.999999999 del mismo día en Santiago.
- Retención de solicitud20min; reserva específica hasta90d; máximo5copias por solicitud.

**Regla de sanción temporal adoptada explícitamente por el usuario para esta entrega, no provisional:** un día de bloqueo por cada día o fracción de atraso, máximo30d, contado desde devolución. Varias devoluciones consolidan el mayor vencimiento; no se cobran ni suman multas. Devolución exactamente al vencimiento no sanciona.

**Reglas del caso:** material devuelto disponible tras30min exactos; un préstamo no puede invadir una reserva de otro lector. La reserva propia de hoy puede consumirse al entregar; una reserva no es entrega ni permite salida.

La regla de sanción está implementada y tiene cobertura unitaria de vencimiento exacto, fracción de día y tope. Su adopción para esta entrega no afirma una aprobación institucional distinta de la decisión recibida. Los demás parámetros son configuraciones del proyecto, no decisiones del usuario ni normativa institucional universal. Si la evaluación exige una pasarela monetaria a pesar del caso, debe acordarse un caso de uso adicional explícito; no se afirma haberlo cumplido clandestinamente.
