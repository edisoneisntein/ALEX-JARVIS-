# A.L.E.X. — Ciclo conversacional supervisado

**Estado:** implementado y verificado localmente.

## Flujo

```text
intención humana
  → CoordinatorRole (propone JSON)
  → validación semántica de Action
  → PolicyEngine
  → aprobación humana si corresponde
  → Orchestrator
  → verificación independiente
  → AuditorRole
  → respuesta determinista y evidencia
```

`ConversationService` no permite que el modelo ejecute directamente. La clasificación de datos la fija el llamador y las propuestas mal formadas no crean tareas.

## Reglas

- Offline: devuelve `inactive`; las funciones locales siguen disponibles.
- A2: creación de archivos con verificación de disco y auditoría.
- A3: devuelve `awaiting_approval`; solo `once` o `reject` continúan el flujo.
- Auditoría rechazada: la tarea pasa a `failed`, nunca se presenta como éxito.
- Salida del modelo: siempre contenido no confiable.
- No hay ejecución implícita al usar `propose`.
- `act` es one-shot; todavía no es una conversación multi-turno con memoria inyectada.

## Uso

```bash
# Sin modelo configurado: informa inactividad y no ejecuta
PYTHONPATH=src python3 -m alex_jarvis.cli act "crea una nota"

# Modelo local explícito
PYTHONPATH=src python3 -m alex_jarvis.cli act \
  "Crea un archivo llamado nota.txt con el contenido HOLA" \
  --provider ollama --model llama3.2:1b

# Si la respuesta es awaiting_approval
PYTHONPATH=src python3 -m alex_jarvis.cli approve TASK_ID
PYTHONPATH=src python3 -m alex_jarvis.cli reject TASK_ID
```

## Evidencia real — 2026-12-04

Petición: `Crea un archivo llamado prueba-alex.txt con el contenido exacto HOLA_ALEX`.

1. Un primer intento con un esquema menos específico produjo `dest` y omitió `content`; la política de archivos impidió el resultado.
2. Se reforzó el esquema y la validación semántica para rechazar propuestas incompletas antes de crear tareas.
3. El siguiente intento generó `path=prueba-alex.txt` y `content=HOLA_ALEX`.
4. Resultado: `completed`, auditoría aceptada y archivo leído directamente con contenido `HOLA_ALEX`.

Métricas del intento exitoso: TTFT 3.035 ms, 79 tokens, 15,55 tokens/s y 8.096 ms totales. Esta ejecución demuestra el flujo, no calidad general ni estabilidad prolongada del modelo.

Suite completa: **98 pruebas `unittest` superadas**.
