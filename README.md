# A.L.E.X. — Asistente Local Ético de eXecución

> **Recuerda con procedencia, razona con honestidad y actúa bajo tu control.**

Asistente personal **local primero, gratuito por defecto y supervisado por una persona**. A.L.E.X. es un proyecto independiente: no contiene ni sustituye al proyecto Open Browser.

## Estado real

### Implementado y verificado

- Orquestador secuencial con estados y tareas persistentes en SQLite.
- Matriz de autonomía A0–A5; A5 está bloqueado en V1.
- Aprobaciones `once`/`reject`, vinculadas a tarea, parámetros y destino exactos; caducan y no pueden reutilizarse.
- Creación de archivos nuevos dentro del workspace y modificación de existentes con aprobación.
- Confinamiento de rutas, bloqueo de path traversal y symlinks de escape.
- Checkpoints antes de sobrescribir y verificación del resultado contra disco.
- Journal JSONL durable con redacción de contenido sensible; **no se anuncia como inmutable**.
- Parada persistente, reanudación explícita y recuperación sin repetir automáticamente tareas interrumpidas.
- Memoria SQLite/FTS5 con cinco tipos, procedencia, correcciones, búsqueda, exportación y borrado mediante API.
- Catálogo cerrado `system.uname`, `system.sw_vers`, `git.status` y `git.diff`, sin shell ni red.
- Sandbox macOS verificado: lectura limitada, escritura y red bloqueadas; otros sistemas deniegan herramientas que lo requieran.
- Procesos con entorno limpio, salida acotada, timeout y cancelación del grupo completo, incluidos descendientes abandonados.
- `ModelRouter` offline por defecto, adaptador Ollama con streaming/TTFT y adaptador remoto OpenAI-compatible con consentimiento y bloqueo de datos sensibles.
- Coordinador que propone `Action` JSON sin ejecutarla y Auditor que exige evidencia independiente.
- Benchmarks con RSS, TTFT y tokens/s; la estabilidad prolongada nunca se presupone.
- CLI `ai-status` y `propose`, sin ejecución automática de propuestas.
- `ConversationService`: intención → propuesta → política → aprobación → ejecución → auditoría → respuesta, disponible con `act`.
- Memoria conversacional opcional con `--use-memory`, filtros de sensibilidad/consentimiento y recuerdos marcados como no confiables.
- CLI offline `remember`, `recall`, `correct`, `forget`, `memories` y `memory-export`.
- Backups SQLite consistentes, manifiesto SHA-256, verificación y restauración reversible.
- Retención opt-in con preview y confirmación `--apply --yes`.
- Pruebas automatizadas con `unittest`, sin dependencias externas.

### Todavía no implementado

- Conversación general multi-turno con memoria inyectada automáticamente y respuesta generada tras la auditoría.
- API FastAPI, interfaz gráfica, voz continua y wake word.
- Navegador, correo, calendario, mensajería o control de aplicaciones.
- Scheduler, operaciones externas y acciones A5.

La CLI actual **no finge ser un chatbot**: demuestra el núcleo de ejecución supervisada sobre el que se añadirán esas capacidades.

## Coste y recursos

- Python 3.12 y biblioteca estándar para el núcleo.
- SQLite + FTS5; sin base vectorial ni servicios de memoria de pago.
- Sin Docker ni infraestructura obligatoria en la nube.
- Ejecución secuencial para un iMac con 8 GB de RAM.
- Modelos locales pequeños, voz local y API visual se evaluarán en fases posteriores. Ningún servicio externo se dará por gratuito sin comprobarlo.

## Ejecutar la demo

No requiere instalar paquetes:

```bash
PYTHONPATH=src python3 -m alex_jarvis.cli --workspace .alex/demo-workspace demo
```

La demo crea un archivo, pide aprobación para modificarlo, verifica el cambio, vuelve a pedir permiso para una segunda modificación y comprueba que el rechazo no altera el contenido.

## Pruebas

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Uso básico

```bash
# Crear un archivo nuevo dentro del workspace autorizado
PYTHONPATH=src python3 -m alex_jarvis.cli --workspace . create nota.txt --content "hola"

# La modificación devuelve awaiting_approval y un task_id
PYTHONPATH=src python3 -m alex_jarvis.cli --workspace . overwrite nota.txt --content "nuevo texto"

# Aprobar solo esa acción o rechazarla
PYTHONPATH=src python3 -m alex_jarvis.cli --workspace . approve TASK_ID
PYTHONPATH=src python3 -m alex_jarvis.cli --workspace . reject TASK_ID

# Catálogo y comandos controlados (sin shell)
PYTHONPATH=src python3 -m alex_jarvis.cli tools
PYTHONPATH=src python3 -m alex_jarvis.cli --workspace . run system.uname
PYTHONPATH=src python3 -m alex_jarvis.cli --workspace . run git.diff README.md

# Estado de IA y propuesta sin ejecución (offline por defecto)
PYTHONPATH=src python3 -m alex_jarvis.cli ai-status
PYTHONPATH=src python3 -m alex_jarvis.cli propose "crea una nota"

# Proveedor local explícito; no descarga modelos
PYTHONPATH=src python3 -m alex_jarvis.cli ai-status --provider ollama --model llama3.2:1b

# Ciclo completo propuesta → política → ejecución → auditoría
PYTHONPATH=src python3 -m alex_jarvis.cli act "Crea nota.txt con contenido HOLA" --provider ollama --model llama3.2:1b
PYTHONPATH=src python3 -m alex_jarvis.cli approve TASK_ID
PYTHONPATH=src python3 -m alex_jarvis.cli reject TASK_ID

# Memoria offline y recuperación opcional en act
PYTHONPATH=src python3 -m alex_jarvis.cli remember "El proyecto es ALEX" --kind semantic --sensitivity public
PYTHONPATH=src python3 -m alex_jarvis.cli recall "proyecto"
PYTHONPATH=src python3 -m alex_jarvis.cli correct MEMORY_ID "El proyecto es A.L.E.X."
PYTHONPATH=src python3 -m alex_jarvis.cli forget MEMORY_ID
PYTHONPATH=src python3 -m alex_jarvis.cli act "Crea memoria.txt con el nombre del proyecto" --provider ollama --model llama3.2:1b --classification public --use-memory

# Backup, verificación, restauración y retención
PYTHONPATH=src python3 -m alex_jarvis.cli backup create
PYTHONPATH=src python3 -m alex_jarvis.cli backup verify /ruta/al/backup
PYTHONPATH=src python3 -m alex_jarvis.cli backup restore /ruta/al/backup --yes
PYTHONPATH=src python3 -m alex_jarvis.cli retention
PYTHONPATH=src python3 -m alex_jarvis.cli retention --apply --yes

# Detener/reanudar; la parada persiste entre procesos
PYTHONPATH=src python3 -m alex_jarvis.cli --workspace . stop
PYTHONPATH=src python3 -m alex_jarvis.cli --workspace . resume
```

Los datos de ejecución se guardan en `.alex/`, ignorado por Git. No introduzcas credenciales en comandos, prompts, archivos de prueba o journals.

## Documentos

- `JARVIS.md`: contrato conceptual original.
- `JARVIS_MASTER_SPECIFICATION_V1.md`: arquitectura, controles, fases y criterios de aceptación.
- `docs/COMMAND_LAYER_SPEC.md`: capa de comandos controlados.
- `docs/MODEL_ROUTER_SPEC.md`: router, privacidad, roles y protocolo de medición.
- `docs/BENCHMARKS.md`: resultados reales y límites de verificación de modelos.
- `docs/CONVERSATION_LOOP.md`: ciclo conversacional supervisado y evidencia real.
- `docs/MEMORY_INTEGRATION.md`: memoria offline y contexto opcional para modelos.
- `docs/RECOVERY_BACKUPS.md`: backup, restauración y retención.
- `docs/ENVIRONMENT_WISHLIST.md`: capacidades deseadas y separación A.L.E.X./Open Browser.
- `AGENTS.md`: reglas obligatorias para quien desarrolle el proyecto.

## Licencia

MIT. Consulta `LICENSE`.
