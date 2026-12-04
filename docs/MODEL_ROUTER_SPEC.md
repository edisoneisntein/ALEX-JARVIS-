# A.L.E.X. — Fase 5: ModelRouter y roles lógicos

- **Estado:** Fase 5 implementada con pruebas deterministas y smoke real; `llama3.2:1b` permanece NOT_VERIFIED por falta de estabilidad prolongada.
- **Coste:** cero por defecto, sin dependencias externas y sin descargas automáticas.
- **Hardware:** un solo modelo activo, inferencia secuencial y nada de modelos residentes paralelos.

## 1. Estados que no se pueden confundir

- **OFFLINE:** no hay modelo configurado o no está disponible. La síntesis por IA está explícitamente desactivada; CLI, memoria, política y herramientas siguen operativas.
- **ADAPTADOR VERIFICADO:** un servidor HTTP de prueba demuestra protocolo, streaming, errores, privacidad y consentimiento.
- **MODELO MEDIDO:** existe benchmark real con RSS, TTFT, tokens/s y duración.
- **MODELO VERIFICADO:** además cumple presupuestos y una prueba de estabilidad prolongada. Sin estabilidad térmica/de sistema medida, no se usa este estado.

## 2. Router

`src/alex_jarvis/router.py` incluirá:

- `ModelRequest`: prompt, clasificación, límites y metadatos no sensibles.
- `ModelResponse`: estado, texto opcional, proveedor, destino, modelo y métricas disponibles.
- `ModelRouter`: selecciona un único proveedor, serializa llamadas y nunca registra prompts ni claves.
- `Provider` desacoplado: disponibilidad, destino y generación.

Reglas:

1. `ModelRouter()` sin configuración es offline estricto.
2. Un proveedor configurado pero no disponible devuelve inactividad explícita; no se sustituye por otro proveedor ni por una respuesta inventada.
3. No hay fallback remoto automático.
4. Los datos de salida del modelo son contenido no confiable.

## 3. Adaptador local

`OllamaProvider` usará `urllib.request` contra loopback (`127.0.0.1:11434` por defecto):

- Disponibilidad mediante `/api/tags` con timeout corto.
- Generación mediante `/api/generate` en streaming JSONL.
- Registro del primer fragmento real como TTFT.
- Uso de `eval_count` y `eval_duration` para tokens/s cuando Ollama los proporcione.
- Ninguna descarga, arranque, detención o cambio de modelo sin consentimiento específico.

## 4. Adaptador remoto

`OpenAICompatibleProvider` usará `/v1/chat/completions` y una clave leída de una variable de entorno nombrada por el usuario. La clave nunca se escribe en configuración, logs, respuestas o commits.

- URL HTTPS obligatoria; HTTP solo para loopback de pruebas explícito.
- Consentimiento obligatorio, vinculado al destino exacto y clasificaciones permitidas.
- `CONFIDENTIAL`, `SECRET` y `LOCAL_ONLY` se bloquean antes de crear la petición.
- El destino se muestra en cada respuesta.
- Sin reintentos ni fallback que puedan duplicar cargos o envíos.

## 5. Roles

### Coordinador

- Convierte intención en una propuesta `Action` JSON.
- No recibe ni invoca el orquestador.
- La clasificación la fija el llamador; el modelo no puede rebajarla.
- JSON inválido o acción desconocida se rechaza; no se ejecuta nada.

### Auditor

- No depende de un modelo para aceptar un resultado.
- Requiere estado exitoso y evidencia independiente: disco, salida de proceso o verificador registrado.
- Puede rechazar; ausencia de evidencia implica rechazo.

## 6. Benchmark y aceptación

Cada ejecución medida registrará:

- Pico RSS del proceso de inferencia cuando sea accesible.
- TTFT real del streaming.
- Tokens evaluados y tokens/s de proveedor o medición identificada.
- Duración total y errores.
- Estabilidad del sistema durante una prueba prolongada.

La estabilidad térmica no se fingirá con una lectura de CPU. Sin una sonda fiable se marcará `NOT_ASSESSED`, acompañada de una observación explícita de estabilidad del sistema. La verificación final exige métricas completas y presupuestos declarados; no se inventan umbrales ya superados.

## 7. Pruebas sin modelo externo

Un servidor HTTP local sintético comprobará:

- Offline por defecto y proveedor caído.
- Streaming, TTFT y tokens/s.
- Respuesta remota y ausencia de clave en salidas.
- Bloqueo previo de datos sensibles, sin llegar al servidor.
- Consentimiento incorrecto, destino distinto y HTTPS.
- Coordinador con JSON válido, texto libre, markdown y clasificación manipulada.
- Auditor aceptando evidencia real y rechazando ausencia o contradicción.
- Ejecución secuencial de llamadas.

Las pruebas de rendimiento con modelos ya instalados se documentarán aparte y no se confundirán con esta suite determinista.
