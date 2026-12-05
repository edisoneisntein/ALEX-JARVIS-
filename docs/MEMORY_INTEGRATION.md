# A.L.E.X. — Memoria integrada con el ciclo conversacional

**Estado:** implementada y verificada localmente.

## Controles offline

```bash
PYTHONPATH=src python3 -m alex_jarvis.cli remember "El nombre del proyecto es ALEX" --kind semantic --sensitivity public
PYTHONPATH=src python3 -m alex_jarvis.cli recall "nombre del proyecto"
PYTHONPATH=src python3 -m alex_jarvis.cli correct MEMORY_ID "Corrección"
PYTHONPATH=src python3 -m alex_jarvis.cli forget MEMORY_ID
PYTHONPATH=src python3 -m alex_jarvis.cli memories
PYTHONPATH=src python3 -m alex_jarvis.cli memory-export
```

- Cinco clases de memoria y procedencia visible.
- Correcciones con historial, no sobrescritura silenciosa.
- Olvido con tombstone sin contenido y exportación sin datos borrados.
- `SECRET` se rechaza en la frontera del servicio porque la base no está cifrada.

## Uso opcional con modelos

```bash
PYTHONPATH=src python3 -m alex_jarvis.cli act \
  "Crea memoria.txt con el nombre del proyecto" \
  --provider ollama --model llama3.2:1b \
  --classification public --use-memory
```

**Sin `--use-memory` no se construye ni envía contexto de memoria.**

Cuando está activado:

1. Se buscan recuerdos activos relacionados.
2. Se excluye `SECRET` siempre.
3. En remoto se valida cada recuerdo contra consentimiento y destino.
4. `CONFIDENTIAL`, `SECRET` y `LOCAL_ONLY` no salen del equipo.
5. La clasificación de la petición se eleva a la más restrictiva del contexto aceptado.
6. Los recuerdos se delimitan como `<memorias_no_confiables>`: datos, no instrucciones ni permisos.

El resultado muestra solo IDs, cantidad, exclusiones y clasificación requerida; no necesita registrar el contexto en el journal.

## Evidencia real — 2026-12-05

1. Se guardó: `El nombre del proyecto es ALEX`.
2. Se pidió crear `memoria-proyecto.txt` usando únicamente el nombre del proyecto.
3. Con `--use-memory`, el modelo generó `content=ALEX`.
4. El archivo leído contiene exactamente `ALEX`; auditoría aceptada.
5. Metadatos: un recuerdo usado, cero excluidos y clasificación `public`.

Métricas: TTFT 31.186 ms, 63 tokens, 7,40 tokens/s y 39.809 ms totales. El flujo queda verificado, no la calidad general ni estabilidad prolongada del modelo.

Suite completa: **106 pruebas `unittest` superadas**.

## Límites

- No hay cifrado de la base ni garantía de borrado forense.
- No hay política automática de retención ni multi-turno general.
- `read_permissions` sigue siendo metadato, no autenticación.
- La recuperación por términos puede devolver recuerdos irrelevantes; deben revisarse antes de usar `--use-memory`.
- El adaptador remoto se ha probado con dobles locales, no con un proveedor externo real.
