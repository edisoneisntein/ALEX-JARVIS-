# Benchmarks de modelos en el iMac

## Protocolo

1. Identificar el proceso real de inferencia; el PID principal de Ollama no sustituye a `llama-server`.
2. Ejecutar un solo modelo, sin descargas automáticas ni inferencias paralelas.
3. Medir RSS máximo, TTFT, tokens/s, duración y salida.
4. Separar arranque frío y ejecución en caliente.
5. Mantener `NOT_VERIFIED` hasta completar una observación prolongada de estabilidad del sistema y, si hay sonda fiable, térmica.

## Smoke `llama3.2:1b` — 2026-12-02

| Medida | Frío | Caliente |
|---|---:|---:|
| Estado del adaptador | Activo | Activo |
| TTFT | 37.997 ms | 509 ms |
| Total | 38.471 ms | 775 ms |
| Tokens | 8 | 3 |
| Tokens/s | 11.79 | 11.31 |
| Pico RSS válido | No medido | 1.464.410.112 bytes (~1,46 GB) |

- Salida fría: `Lo siento, pero no puedo cumpl` — incompleta; no se considera validación de calidad.
- Salida caliente: `OK.` — respuesta recibida correctamente.
- **Veredicto:** `NOT_VERIFIED`; falta estabilidad prolongada.

Datos estructurados: `benchmarks/llama3.2-1b-smoke.json`.

## Flujo conversacional real — 2026-12-04

`llama3.2:1b` completó una petición de creación de archivo mediante `ConversationService`: propuesta JSON, ejecución y auditoría. El archivo leído contiene exactamente `HOLA_ALEX`.

- TTFT: 3.035 ms.
- Total: 8.096 ms.
- Tokens: 79 a 15,55 tokens/s.
- Evidencia: `benchmarks/llama3.2-1b-conversation-e2e.json`.

Un intento anterior con esquema ambiguo fue bloqueado correctamente por usar `dest` y omitir `content`; se reforzó la validación semántica. El flujo está verificado, pero el modelo sigue `NOT_VERIFIED` para calidad general y estabilidad prolongada.

## Memoria recuperada en ejecución real — 2026-12-05

Se guardó `El nombre del proyecto es ALEX` y se activó `--use-memory`. El modelo generó un archivo cuyo contenido es exactamente `ALEX`, confirmado por lectura directa y auditoría.

- Un recuerdo usado; cero excluidos.
- TTFT: 31.186 ms; total: 39.809 ms.
- 63 tokens a 7,40 tokens/s.
- Evidencia: `benchmarks/llama3.2-1b-memory-e2e.json`.

El flujo demuestra recuperación de memoria, no calidad general ni estabilidad prolongada.

## Pendiente para cambiar de estado

- Observación de al menos 300 segundos con el sistema operativo usable y sin swapping que degrade la sesión.
- Repetición de varias tareas, no solo una palabra.
- Confirmación de que RSS, TTFT y tokens/s permanecen dentro de presupuestos declarados.
- Documentar cualquier throttling térmico solo si existe una sonda fiable; no inferirlo de una única lectura.
