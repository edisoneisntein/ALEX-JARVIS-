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

## Pendiente para cambiar de estado

- Observación de al menos 300 segundos con el sistema operativo usable y sin swapping que degrade la sesión.
- Repetición de varias tareas, no solo una palabra.
- Confirmación de que RSS, TTFT y tokens/s permanecen dentro de presupuestos declarados.
- Documentar cualquier throttling térmico solo si existe una sonda fiable; no inferirlo de una única lectura.
