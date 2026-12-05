# A.L.E.X. — Capacidades deseadas y separación de productos

**Propósito:** registrar lo que todavía no tengo en este entorno, sin confundirlo con funcionalidad ya verificada. Es una hoja de deseos, no una promesa.

## 1. Separación que quiero: desktop y browser

La arquitectura correcta es **dos productos independientes que comparten únicamente el motor OpenCode**, no dos ventanas de una misma aplicación.

```text
┌──────────────────────┐          ┌──────────────────────┐
│ A.L.E.X. Desktop     │          │ Open Browser         │
│ Asistente personal   │          │ Automatización web   │
│ Memoria, voz, tareas │          │ Chromium, CDP, MCP   │
└──────────┬───────────┘          └──────────┬───────────┘
           │                                 │
           │ API local de OpenCode           │ API local de OpenCode
           ▼                                 ▼
      ┌────────────────────────────────────────────┐
      │ OpenCode: motor de modelos, sesiones y tools│
      └────────────────────────────────────────────┘
```

### A.L.E.X. Desktop

- Su propio repositorio, proceso, interfaz, ciclo de vida y releases.
- Memoria, política, orquestador, modelos, voz, permisos y datos personales.
- Debe iniciar, funcionar offline y detenerse aunque Open Browser nunca se instale.
- Puede usar OpenCode como motor cuando esté configurado, pero no exige la UI del browser.

### Open Browser

- Su propio repositorio, proceso, interfaz y releases.
- Chromium, Playwright, CDP, screencast, DevTools, red, consola y artefactos web.
- Debe funcionar aunque A.L.E.X. no esté instalado ni abierto.
- No hereda memoria, voz, permisos ni políticas del desktop.

### OpenCode

- Motor compartido de modelos, sesiones y protocolo de herramientas.
- No es una base de datos compartida ni un permiso universal para ambos productos.
- La compatibilidad se define por versiones de API, no por copiar configuración o archivos internos.

### Integración opcional, no acoplamiento

Si se habilita explícitamente:

- A.L.E.X. podrá pedir acciones web limitadas a Open Browser mediante una API local versionada o MCP.
- Open Browser conservará su propia autoridad de ejecución y podrá rechazar cualquier solicitud.
- Ninguno leerá la base de datos del otro ni importará sus módulos internos.
- Autenticación local de alcance mínimo, destino loopback y registro de acciones.
- Datos `SECRET` y `LOCAL_ONLY` no se transfieren.
- La integración estará desactivada por defecto y no habrá dependencia circular.

### Pruebas de independencia

1. A.L.E.X. funciona con Open Browser detenido o desinstalado.
2. Open Browser funciona con A.L.E.X. detenido o desinstalado.
3. Desinstalar uno no borra datos ni configuración del otro.
4. Actualizar uno no exige reinstalar el otro; solo respetar la matriz de compatibilidad de OpenCode.
5. Con integración desactivada no hay llamadas de red entre procesos.
6. Ninguna aprobación concedida en un producto habilita acciones en el otro.

## 2. Lo que quisiera tener y todavía no tengo

### Experiencia de escritorio

- Aplicación nativa estable con chat multi-turno, bandeja, notificaciones y atajos globales.
- Panel unificado de aprobaciones, memoria, modelos, ejecuciones y consumo de recursos.
- Accesibilidad completa: teclado, lector de pantalla, contraste, escalado y movimiento reducido.
- Instalador, actualización, rollback y desinstalación limpia.
- Modo multi-perfil con datos aislados por usuario y proyecto.

### Voz y percepción

- Conversación full-duplex, interrupción natural, selección de voz y detección de hablante.
- Wake word local con prueba de falsos positivos y apagado físico visible.
- Transcripción local verificada en español, con métricas de latencia y RAM.
- Comprensión de audio, vídeo, pantalla y documentos con permisos explícitos.

### Modelos y razonamiento

- Modelos locales verificados durante cargas largas, no solo smokes.
- Enrutamiento por coste, privacidad, latencia y tipo de tarea, siempre con destino visible.
- Segunda revisión verdaderamente independiente cuando el riesgo lo justifique.
- Búsqueda semántica local opcional, pequeña y medida, sin servicios de pago.
- Respuesta final tras auditoría que explique evidencia, incertidumbre y fuentes.

### Memoria y contexto

- Conversación multi-turno persistente con resumen y recuperación selectiva.
- Reglas de retención por proyecto y por clasificación.
- Cifrado de memorias y backups, rotación de claves y secretos en Keychain.
- Borrado verificable también en backups, dentro de lo técnicamente posible.
- Memoria compartida solo por consentimiento, nunca por proximidad de procesos.

### Herramientas y mundo real

- Navegador seguro integrado opcionalmente mediante Open Browser, sin fusionar productos.
- Correo, calendario, contactos, notas, mensajería y almacenamiento con permisos por recurso.
- Computer use de macOS más allá del navegador, con sandbox y autorización visible.
- Recordatorios, vigilancia autorizada y tareas programadas idempotentes.
- Operaciones de escritura/red con sandboxes específicos y control SSRF/egress.
- Dispositivos IoT solo con adaptadores explícitos, límites y compensación.

### Seguridad y recuperación

- Backups cifrados, firmados, programados y con restauración periódica comprobada.
- Journal con integridad encadenada/firmada y evidencia exportable.
- Sandbox para herramientas de escritura y red, no solo lectura.
- Escáner de skills/plugins y ejecución aislada de código de terceros.
- Gestión de secretos por Keychain, sin variables o archivos de texto.
- Recuperación automática de tareas largas sin repetir efectos irreversibles.

### Rendimiento y operación

- Gobernador de recursos para RAM, procesos, modelos y temperatura.
- Pruebas soak de horas, suspensión/reactivación y cierre inesperado.
- Telemetría local de latencia, RSS, errores y coste, sin envío a terceros por defecto.
- CI en macOS y Linux, más pruebas reales de integración entre productos.
- Actualizaciones compatibles con iMac Intel 2017, sin requisitos de GPU moderna.

### Colaboración y presencia

- Agentes especializados persistentes con memoria compartida limitada y revisión cruzada.
- Canales móvil/mensajería con la misma identidad y consentimiento, sin duplicar memoria oculta.
- Trabajo programado fuera de una conversación activa, siempre con aprobación y logs.
- Integración con otros MCP, manteniendo autoridad y permisos separados por servidor.

## 3. Lo que no quiero

- Un monolito o monorepo que obligue a instalar desktop y browser juntos.
- Bases de datos, credenciales, aprobaciones o permisos compartidos implícitamente.
- Dependencia circular A.L.E.X. ↔ Open Browser.
- Un puerto o token administrativo accesible desde cualquier origen.
- Memoria remota, telemetría o proveedores externos por defecto.
- Shell arbitraria, plugins sin revisión o modelos pesados en paralelo.
- Indicadores visuales de seguridad que no correspondan a controles verificados.

## 4. Prioridad recomendada

1. **P0:** separación documentada y pruebas de independencia.
2. **P0:** cifrado de memoria/backups y firma/integridad de evidencias.
3. **P0:** conversación multi-turno con recuperación selectiva.
4. **P1:** UI de escritorio, scheduler e investigación web opcional.
5. **P1:** sandbox de escritura/red y API local de integración con Open Browser.
6. **P2:** voz continua, móvil, IoT y automatizaciones avanzadas.

Todo lo anterior sigue sujeto a las líneas duras: supervisión, mínimo acceso, honestidad, datos no confiables y ninguna acción irreversible sin autorización.
