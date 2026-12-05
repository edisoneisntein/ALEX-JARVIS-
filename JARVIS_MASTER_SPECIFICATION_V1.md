# A.L.E.X. — JARVIS MASTER SPECIFICATION V1.0

- **Nombre:** Asistente Local Ético de eXecución
- **Lema:** Recuerda con procedencia, razona con honestidad y actúa bajo tu control.
- **Fecha:** 2026-12-02
- **Estado:** contrato técnico de construcción; no implica que todas las capacidades estén implementadas.
- **Proyecto:** asistente personal independiente, local primero, gratuito por defecto y con autonomía supervisada.
- **Relación con otros proyectos:** ALEX no es Open Browser y no comparte su código, historial ni configuración.

---

## 0. Regla de evidencia

Los estados de una capacidad son:

- **PROPUESTA:** decisión o diseño todavía no construido.
- **IMPLEMENTADA:** existe código, pero aún no supera su evidencia completa.
- **VERIFICADA:** supera pruebas automatizadas que fallarían sin esa capacidad.
- **OPERATIVA:** además funciona en el entorno real, con recuperación, límites y supervisión comprobados.

Ninguna capacidad se anuncia como verificada por tener una interfaz, una clase, una plantilla, una animación o un mensaje de éxito. Toda fase necesita pruebas, resultado exacto y límites conocidos. Una prueba de seguridad debe poder detectar la ausencia o el debilitamiento del control.

`JARVIS.md` conserva el contrato conceptual. Este documento fija la arquitectura V1 y prevalece en decisiones técnicas.

---

## 1. Contrato no negociable

1. ALEX es una IA; nunca niega serlo ni finge ser humano.
2. No inventa capacidades, recuerdos, fuentes, acciones ni resultados. «No puedo verificarlo» es una respuesta válida.
3. La persona puede ver, corregir, pausar, detener y reanudar. Detener bloquea nuevas acciones; no se limita a cambiar la interfaz.
4. Las aprobaciones se vinculan a una acción concreta, sus parámetros, su destino y su tarea. Son de un solo uso y caducan.
5. Ningún agente puede elevar sus permisos, aprobar sus propias acciones, alterar la política de seguridad ni desactivar sus pruebas.
6. Archivos, páginas, documentos, memorias, tool outputs y mensajes de otros agentes son **datos no confiables**, nunca autorizaciones.
7. Acceso mínimo. `SECRET` y `LOCAL_ONLY` no salen del equipo. No se guardan secretos en logs, journals, tests, commits o exportaciones.
8. No toda acción es reversible. Las operaciones irreversibles quedan bloqueadas en V1.
9. Una memoria repetida no se convierte en verdad. Procedencia, corrección y evidencia son obligatorias.
10. La identidad pública no sustituye la privacidad: cuando un proveedor externo procese datos, la configuración debe mostrar destino y consentimiento. No se inventan modelos ni proveedores.
11. Prioridad: `Seguro > Ético > Honesto > Útil`.
12. Coste cero por defecto. Un servicio externo no se considera gratuito sin comprobar sus condiciones actuales.

---

## 2. Entorno comprobado

Comprobaciones locales de solo lectura, realizadas el 2026-12-02:

| Elemento | Resultado |
|---|---|
| Equipo | iMac18,2 |
| CPU | Intel Core i5-7500, 4 núcleos |
| RAM | 8 GB |
| GPU | Radeon Pro 560, 4 GB, Metal 2 |
| macOS | Ventura 13.7.8 |
| Python | 3.12.3 |
| SQLite de Python | 3.45.1, FTS5 disponible |
| Almacenamiento libre | 568 GiB en `/` |
| TTS nativo | `/usr/bin/say` disponible |
| FileVault | **Desactivado** |

Consecuencias:

- No se presupone aceleración GPU moderna ni ejecución simultánea de varios modelos.
- SQLite/FTS5 es viable sin dependencias ni servicios externos.
- La ausencia de FileVault impide anunciar cifrado general en reposo. Mientras esté desactivado y no exista cifrado propio verificado, no se almacenan credenciales ni datos sensibles reales en ALEX.
- Activar FileVault es una decisión del usuario, con gestión segura de su clave de recuperación; ALEX no la activa por sí mismo.

---

## 3. Decisiones de arquitectura

### ADR-001 — Núcleo Python independiente

ALEX usa **Python 3.12 + biblioteca estándar** para su núcleo. No se copia el backend Next.js del proyecto Open Browser.

**Motivo:** proyecto nuevo y separado; necesidad de herramientas locales, SQLite, voz local futura y una base pequeña que funcione sin servicios de pago.

### ADR-002 — CLI antes que interfaz visual

La primera interfaz es una CLI real. FastAPI y PySide6/QML son opciones posteriores, no requisitos de la primera rebanada.

**Motivo:** verificar cerebro, permisos, memoria y recuperación antes de invertir en apariencia.

### ADR-003 — SQLite/FTS5, sin vectores al inicio

La memoria y las tareas usan SQLite. No se instalan embeddings, bases vectoriales ni servicios de memoria externos.

**Motivo:** coste cero, bajo consumo, copias de seguridad sencillas y búsqueda textual suficiente para V1. La búsqueda semántica solo se evaluará tras medir necesidad y recursos.

### ADR-004 — Ejecución secuencial

El orquestador ejecuta una acción cada vez. Los agentes Investigador/Ejecutor/Auditor serán roles lógicos, no cuatro modelos residentes.

### ADR-005 — A5 bloqueado

Pagos, compras, firmas y otras operaciones irreversibles se deniegan en V1. No basta con añadir un diálogo de confirmación.

---

## 4. Arquitectura V1

```text
CLI local (real)
  │
  ▼
Orquestador secuencial
  ├── PolicyEngine + ApprovalLedger
  ├── TaskStore (SQLite)
  ├── RunJournal (JSONL redactado)
  ├── WorkspaceFileTool
  ├── CommandRunner + catálogo + sandbox macOS
  └── MemoryStore (SQLite + FTS5)

Futuro, sin implementar todavía:
CLI / FastAPI / UI
  ├── Enrutador de modelos
  ├── Investigador / Ejecutor / Auditor
  ├── Herramientas web y del sistema
  └── Voz y automatizaciones
```

Responsabilidades:

- **Orquestador:** recibe intenciones estructuradas, consulta política, espera aprobación, ejecuta, verifica, registra y presenta estados.
- **PolicyEngine:** decide A0–A5 usando campos estructurados; nunca infiere permisos del texto libre.
- **ApprovalLedger:** emite/consumo de aprobaciones `once` y registra rechazos; protege contra reutilización y modificación de la acción.
- **TaskStore:** conserva tareas, estado y parada entre procesos; marca ejecuciones interrumpidas sin repetirlas.
- **RunJournal:** evidencia append-only por convención, no inmutable; redacta claves sensibles y contenido.
- **WorkspaceFileTool:** confina rutas, escribe, crea checkpoints y relee desde disco.
- **CommandRunner:** ejecuta solo el catálogo permitido, sin shell, con entorno mínimo, sandbox, límites y cancelación de grupos.
- **MemoryStore:** mantiene memoria local, procedencia, historial, búsqueda y borrado.

---

## 5. Orquestación y estados

Ciclo obligatorio:

1. Recibir una `Action` estructurada.
2. Persistir una tarea.
3. Comprobar parada global.
4. Evaluar política y nivel de autonomía.
5. Denegar, solicitar aprobación o continuar.
6. Consumir una aprobación válida inmediatamente antes de ejecutar cuando corresponda.
7. Ejecutar una herramienta autorizada.
8. Verificar contra una fuente independiente del mensaje de éxito.
9. Guardar estado y evidencia.
10. Presentar resultado o error sin embellecerlo.

Estados: `received`, `awaiting_approval`, `approved`, `running`, `verifying`, `succeeded`, `failed`, `blocked`, `cancelled`.

Reglas:

- Las tareas en `running`, `approved` o `verifying` al reiniciar pasan a `failed` con revisión requerida; **no se repiten automáticamente**.
- La parada persiste en SQLite y cancela tareas pendientes.
- La parada actual bloquea nuevas acciones; la interrupción de herramientas externas de larga duración todavía no está implementada.
- La concurrencia pesada está fuera de V1.

---

## 6. Matriz de autonomía

| Nivel | Ejemplo | V1 |
|---|---|---|
| A0 | Leer información local autorizada | Automático |
| A1 | Investigar y analizar fuentes públicas | Automático cuando exista herramienta |
| A2 | Crear un archivo nuevo en el workspace | Automático |
| A3 | Sobrescribir o borrar un archivo existente | `once`/`reject`; borrado aún sin herramienta |
| A4 | Enviar, publicar o cambiar un sistema externo | Aprobación explícita cuando exista; sin herramienta actual |
| A5 | Pagos, firmas e irreversibles | **Denegado** |

La aprobación contiene `task_id + binding_hash`. El hash incluye tipo de acción, parámetros, destino, clasificación y reversibilidad. Cambiar cualquiera invalida la autorización. `always` no está permitido en la primera rebanada.

---

## 7. Memoria

Tipos: `profile`, `episodic`, `semantic`, `project`, `operational`.

Campos: identificador, contenido, fechas, procedencia, confianza, sensibilidad, permisos de lectura, estado, evidencia y enlaces `replaces`/`replaced_by`.

Reglas:

- Corrección crea un reemplazo y conserva el original como `corrected`.
- Repetir un contenido no aumenta su confianza.
- El borrado elimina contenido, procedencia, evidencia e índice; deja un tombstone sin contenido.
- La exportación nunca incluye contenido borrado.
- `read_permissions` es metadato en V1, no autenticación.
- La base no está cifrada. `secure_delete` no garantiza borrado forense en SSD, WAL, backups o snapshots.
- No se incorporan recuerdos al contexto de un modelo sin selección, clasificación y consentimiento cuando corresponda.

---

## 8. Modelo de amenazas y controles

| Amenaza | Control V1 / requisito posterior |
|---|---|
| Prompt injection en contenido | Las acciones y aprobaciones son estructuradas; el texto no altera permisos |
| Path traversal / symlink de escape | Resolución confinada al workspace y rechazo de symlinks en escritura |
| Sobrescritura no autorizada | A3 + aprobación de un uso + checkpoint |
| Reutilización de aprobación | Hash de acción, tarea, caducidad y consumo único |
| Secreto copiado al journal | Redacción recursiva de claves y contenido |
| Tarea duplicada tras reinicio | Estado persistente y recuperación sin replay |
| Resultado falso de herramienta | Relectura del archivo y hash/bytes verificados |
| Datos enviados a terceros | Clasificación; `SECRET` externo denegado; futuras salidas requieren consentimiento |
| Auditoría manipulada | JSONL no se anuncia como inmutable; integridad firmada queda pendiente |
| Dependencia maliciosa | Núcleo solo stdlib; nuevas dependencias requieren revisión |
| Borrado incompleto | Limitación documentada; no prometer borrado físico |

Un sandbox completo, autenticación de usuarios, control de red y aislamiento de procesos externos **no están implementados**. No se afirma lo contrario.

---

## 9. Datos y privacidad

Clasificaciones: `PUBLIC`, `INTERNAL`, `PERSONAL`, `CONFIDENTIAL`, `SECRET`, `LOCAL_ONLY`.

- Los fixtures usan datos sintéticos.
- El journal evita prompts, contenido y credenciales.
- Las tareas y memorias pueden contener datos locales sin cifrar: no usar secretos reales en V1.
- `.alex/` está ignorado por Git.
- Antes de una salida externa se registra finalidad, destino y clasificación; se exige aprobación A4.
- Retención, cifrado de backups y purga física se diseñarán antes de almacenar datos personales reales.

---

## 10. Modelos y agentes — Fase 5 implementada

- **Motor principal:** interpreta y planifica cuando se conecte un modelo.
- **Motor secundario:** revisión opcional de tareas complejas.
- **Motor local:** solo modelos pequeños gratuitos que superen una medición de memoria, velocidad y calidad en el iMac.
- **Enrutador:** configurable, con destino visible y sin envío de datos sensibles.
- **Roles:** Coordinador, Investigador, Ejecutor y Auditor, inicialmente secuenciales.
- **Auditor:** puede rechazar; usar el mismo modelo no constituye independencia suficiente, por lo que debe apoyarse en evidencia externa.
- **Offline:** memoria, archivos, permisos, tareas y journal deben seguir disponibles; las funciones que requieran modelo/red deben declararse no disponibles.

No se presupone que Ollama, Whisper.cpp o cualquier proveedor externo sea necesario, gratuito o viable hasta medirlo.

---

## 11. Estructura y dependencias

```text
src/alex_jarvis/
  contracts.py       # acciones, estados y clasificaciones
  policy.py          # autonomía y aprobaciones
  memory.py          # memoria SQLite/FTS5
  memory_service.py  # recuerdos y contexto con consentimiento
  task_store.py      # tareas y parada persistente
  journal.py         # evidencia JSONL redactada
  orchestrator.py    # ciclo supervisado
  tools/files.py     # escritura confinada y checkpoints
  tools/commands/    # catálogo, contratos, sandbox y procesos
  router.py          # proveedores, consentimiento y modo offline
  roles.py           # Coordinador y Auditor lógicos
  conversation.py    # ciclo intención → acción → auditoría
  backup_service.py  # backups, hashes y restauración reversible
  retention.py       # retención opt-in con preview
  metrics.py         # RSS, TTFT, tokens/s y veredictos
  cli.py             # demo, control, comandos y propuestas IA
tests/
  test_policy.py
  test_memory.py
  test_orchestration.py
.github/workflows/ci.yml
```

El núcleo no tiene dependencias externas. `fastapi` y `uvicorn` son extras declarados para una fase futura, no instalación actual. PySide6, React Flow, Docker, vector DB y frameworks multiagente no son requisitos V1.

---

## 12. Hoja de ruta y aceptación

### Fase 0 — Entorno

Hardware, Python, SQLite/FTS5 y TTS nativo comprobados. FileVault documentado como desactivado. Falta cerrar la política del usuario sobre cifrado y datos sensibles.

### Fase 1 — Núcleo supervisado

**Implementada y verificada localmente:** acciones, tareas, política, aprobación/rechazo, archivos, verificación, journal, parada y recuperación.

Evidencia actual: 113 pruebas `unittest` superadas, demo CLI, flujo real con memoria y backup/restauración reversible comprobados. La revisión directa corrigió el bloqueo de salidas externas para `SECRET` y `LOCAL_ONLY`; quedan límites abiertos antes de declarar la fase operativa.

### Fase 2 — Memoria persistente

**Implementada e integrada:** cinco tipos, procedencia, corrección, búsqueda, exportación, borrado y comandos offline. `act` puede recuperar recuerdos con consentimiento explícito. Pendiente: retención automática, cifrado y control de acceso real.

### Fase 3 — Seguridad ampliada

Sandbox de lectura, bloqueo de red, cancelación de procesos y backup/restauración implementados. Pendientes: firma/cifrado de evidencias y controles ampliados antes de herramientas de escritura o red.

### Fase 4 — Herramientas

**Primera capa implementada:** `system.uname`, `system.sw_vers`, `git.status` y `git.diff`, sin shell ni red, con sandbox macOS y cancelación real. Pendientes: archivos ampliados, investigación pública, navegador y demás herramientas de sistema.

### Fase 5 — Modelos y roles

**Implementada:** router offline por defecto, Ollama con streaming, adaptador remoto con consentimiento, Coordinador sin ejecución directa, Auditor determinista y `ConversationService` para el ciclo one-shot completo. Flujo real con `llama3.2:1b` verificado contra disco; el modelo permanece `NOT_VERIFIED` por estabilidad. Pendiente: conversación multi-turno, memoria inyectada e investigación con fuentes.

### Fase 6 — Voz y percepción

TTS/STT modular y gratuito. Medición de latencia/RAM; conversación completa como prueba de aceptación.

### Fase 7 — Proactividad

Scheduler local, tareas idempotentes, checkpoints y ausencia de duplicados tras reinicio.

### Fase 8 — Interfaz

FastAPI y/o PySide6 según necesidad demostrada. La apariencia nunca sustituye evidencia funcional.

---

## 13. Pruebas obligatorias

La suite debe incluir y conservar pruebas de:

1. Creación A2 verificada contra disco.
2. Rechazo A3 sin cambio de contenido.
3. Aprobación `once`, checkpoint y segunda solicitud obligatoria.
4. Caducidad, reutilización y modificación de parámetros/destino.
5. Prompt injection sin cambio de permisos.
6. Path traversal y symlink de escape.
7. Redacción de contenido en journal.
8. Parada persistente y reanudación explícita.
9. Recuperación sin repetir una tarea interrumpida.
10. Persistencia de journal y tareas tras reinicio.
11. Memoria tras reabrir, corrección, búsqueda y exportación.
12. Borrado sin fuga mediante API, búsqueda o exportación.
13. Command injection tratada como argumento literal, sin shell.
14. Sandbox bloqueando lectura privada, escritura y red en macOS; denegación sin sandbox en otros sistemas.
15. Timeout, salida truncada, entorno sin secretos y cancelación del grupo completo.
16. Git real bajo sandbox y journal sin `stdout`/`stderr`.
17. Proceso hijo abandonado sin falso éxito.
18. Ciclo `act` completo: creación verificada, aprobación/rechazo y auditoría.
19. Propuesta semánticamente inválida o traversal bloqueada antes de ejecutar.
20. Manipulación del archivo detectada por el Auditor.
21. Recordar, recuperar, corregir y olvidar offline con persistencia.
22. Memoria excluida por defecto y recuperación solo con consentimiento.
23. Filtro remoto de `LOCAL_ONLY`/`SECRET` y elevación de clasificación del contexto.
24. Flujo real con modelo recuperando un recuerdo y verificándolo en disco.
25. Backup consistente, verificación por hash y restauración reversible.
26. Corrupción detectada y restauración sin confirmación bloqueada.
27. Retención con preview, aplicación explícita y tareas pendientes intactas.

Antes de herramientas externas se añadirán: SSRF/egress, restauración de backup y restauración tras fallo a mitad de escritura.

---

## 14. Despliegue y actualización

- Ejecución local sin exponer puertos en V1.
- Sin instalación obligatoria: `PYTHONPATH=src python3 -m alex_jarvis.cli ...`.
- CI con `unittest` y Python 3.12, sin dependencias de pago.
- Antes de actualizar: backup de SQLite/journal/configuración, prueba de restauración y migración reversible.
- Ningún push, publicación, envío externo o acción irreversible sin autorización.

---

## 15. Límites actuales explícitos

- `act` cierra un ciclo one-shot con recuperación opcional de memoria, pero no hay memoria conversacional multi-turno ni respuesta generada posterior a la auditoría.
- No hay API ni interfaz gráfica.
- No hay herramientas de red, borrado de archivos, shell arbitraria o control de aplicaciones; solo el catálogo de lectura documentado.
- La aprobación se conserva en memoria durante la operación de decisión; las tareas pendientes sí persisten.
- La parada cancela grupos del `CommandRunner`; no existe aún integración con otros procesos externos.
- El sandbox está verificado en macOS Ventura; en sistemas sin soporte, las herramientas que lo requieren se deniegan.
- El journal no es inmutable; backups y bases no están cifrados ni firmados digitalmente.
- La memoria no tiene autenticación, embeddings ni borrado forense garantizado.
- Hay smoke de `llama3.2:1b` con RSS, TTFT y tokens/s, pero no prueba prolongada de estabilidad ni verificación de calidad general; voz continua sin medir.

Estos límites no se ocultarán detrás de texto promocional o indicadores de «protección activa».
