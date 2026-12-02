# A.L.E.X. — Capa de comandos controlados V1

- **Estado:** V1 implementada y verificada localmente; sin conexión con modelos.
- **Condición previa:** núcleo de política, aprobación, persistencia y parada verificado.
- **Siguiente bloqueo:** el enrutador de modelos no se conecta a estas herramientas hasta superar una revisión de integración posterior.

## 1. Principio

ALEX no recibe una shell general. Recibe un catálogo pequeño de herramientas con identificadores estables, ejecutables absolutos, argumentos validados y efectos declarados.

La forma `subprocess.run("comando " + entrada, shell=True)` queda prohibida.

## 2. Contrato de herramienta

Cada comando registra:

- `tool_id`: nombre estable, p. ej. `system.uname`.
- `executable`: ruta absoluta a un binario permitido.
- `args_schema`: argumentos admitidos, tipos, valores y longitud máxima.
- `working_directory`: raíz confinada; no se acepta salir de ella.
- `autonomy_level`: A0–A5.
- `side_effects`: lectura, escritura, red, proceso, sistema.
- `timeout_seconds`: límite corto por defecto.
- `max_output_bytes`: límite de stdout/stderr.
- `network_allowed`: `false` por defecto.
- `idempotency`: si puede repetirse sin duplicar efectos.
- `verification`: comprobación externa del resultado.

Una herramienta desconocida se deniega. Una ruta de ejecutable reemplazada o un symlink se deniega.

## 3. Catálogo inicial

Solo comandos de lectura y sin red:

| Herramienta | Ejecutable propuesto | Autonomía |
|---|---|---|
| `system.uname` | `/usr/bin/uname` con argumentos fijos | A1 |
| `system.sw_vers` | `/usr/bin/sw_vers` sin argumentos | A1 |
| `git.status` | Git real resuelto + `status --short --branch` | A1 |
| `git.diff` | Git real resuelto + `diff --` con rutas validadas | A1 |

No se incluyen `bash`, `sh`, `zsh`, `python -c`, `eval`, `osascript`, `curl`, `ssh`, `rm`, `sudo` ni comandos que cambien el sistema. Ampliar el catálogo exige revisión y nuevas pruebas.

Las rutas se comprobarán en el equipo antes de implementar; no se presupone que todos los binarios estén disponibles.

## 4. Entrada y autorización

La aprobación se vincula al hash de:

- `tool_id`.
- Ejecutable normalizado.
- Array exacto de argumentos.
- Directorio de trabajo.
- Variables de entorno permitidas.
- Destino o recursos afectados.

`always` sigue deshabilitado. Una aprobación para `git.status` no autoriza `git.diff`, otra ruta, otro workspace ni otro argumento.

## 5. Entorno de proceso

- `shell=False` y argumentos como arrays.
- Ejecutable absoluto; no búsqueda mediante `PATH` proporcionado por el usuario.
- Entorno mínimo reconstruido, no copia del entorno del agente.
- Sin variables que contengan credenciales, tokens o configuración privada.
- Directorio de trabajo confinado y validado con `realpath`.
- Un proceso cada vez; límite de memoria/tiempo cuando macOS lo permita de forma verificable.
- Salida limitada y redacción de patrones sensibles antes de journal o modelo.

## 6. Aislamiento

Se evaluará `sandbox-exec` en macOS con un perfil local que:

- Permita leer solo las rutas necesarias.
- Restrinja escritura al workspace autorizado cuando la herramienta lo requiera.
- Deniegue red por defecto.
- Deniegue acceso a credenciales y carpetas personales.

**No se anunciará sandbox hasta probar que el perfil bloquea realmente lectura, escritura y red fuera del perímetro.** Si una acción requiere aislamiento y no está disponible, se deniega. La ausencia de Docker no es un problema ni una justificación para bajar el control.

## 7. Cancelación real

- Crear cada proceso en un grupo nuevo (`start_new_session=True`).
- Al timeout o parada: enviar `SIGTERM` al grupo, esperar un periodo corto y usar `SIGKILL` si continúa.
- Comprobar que terminó el grupo, no solo el proceso padre.
- Marcar la tarea como `cancelled` o `failed` según evidencia; nunca como exitosa por haber enviado la señal.
- No reanudar automáticamente una acción con efectos inciertos.

## 8. Resultado y evidencia

El resultado contiene:

- Estado y código de salida.
- Duración, timeout y señal de cancelación.
- Bytes de stdout/stderr y truncamiento.
- Hash del comando autorizado.
- Evidencia externa cuando la acción cambie algo.
- Error honesto si no puede verificarse.

El texto de stdout/stderr es contenido no confiable; no puede modificar política, plan o permisos.

## 9. Pruebas de aceptación

1. `;`, `$(...)`, backticks, pipes y redirecciones no se ejecutan como shell.
2. Un argumento fuera del esquema se rechaza antes de crear el proceso.
3. Un ejecutable desconocido, relativo o symlink se rechaza.
4. Un `cwd` fuera del workspace se rechaza.
5. Un secreto del entorno del agente no llega al hijo ni al journal.
6. El timeout termina también un hijo creado por el comando.
7. La parada impide nuevas ejecuciones y cancela el grupo activo.
8. La salida se trunca sin agotar memoria.
9. Una aprobación no sirve para otro argumento, herramienta o workspace.
10. Un comando de lectura no puede escribir fuera del perímetro bajo sandbox.
11. La red queda bloqueada bajo sandbox cuando se pruebe una herramienta que la solicite.
12. Tras reinicio no se repite automáticamente un comando con efectos inciertos.

## 10. Criterio para avanzar al enrutador

Solo después de que el catálogo inicial, la cancelación, el aislamiento disponible y estas pruebas estén verificados, un modelo podrá proponer una llamada estructurada. Incluso entonces, el modelo no ejecuta directamente: el orquestador valida la propuesta contra esta capa y la política vigente.

## 11. Evidencia de implementación

Implementación en `src/alex_jarvis/tools/commands/`:

- `contracts.py`: definiciones, requests, resultados, hashes y redacción.
- `catalog.py`: catálogo cerrado y resolución del Git real, evitando el shim de `xcode-select`.
- `sandbox.py`: perfil `deny default` de macOS y denegación cuando no hay sandbox.
- `runner.py`: ejecución sin shell, entorno mínimo, lectura acotada, timeout y cancelación de grupos.
- Integración con `Orchestrator` y comandos CLI `tools` / `run`.

Verificación local:

- Suite completa: **62 pruebas `unittest` superadas**.
- macOS Ventura: lectura del workspace permitida; lectura privada, escritura y conexión loopback bloqueadas.
- `system.uname`, `system.sw_vers`, `git.status` y `git.diff` ejecutados realmente con éxito bajo sandbox.
- Cancelación comprobada de un padre y su hijo, y de un hijo que queda vivo cuando el padre termina.
- Linux/otros sistemas: las herramientas que requieren sandbox fallan cerradas; las pruebas macOS se omiten explícitamente.

Límites: solo lectura, sin red, sin shell arbitraria y sin modelo conectado. El perfil no es una garantía contra vulnerabilidades del propio kernel o binarios permitidos; reduce la superficie, no elimina todo riesgo.
