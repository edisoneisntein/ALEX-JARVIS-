# A.L.E.X. — Backup, restauración y retención

**Estado:** implementado y verificado localmente.

## Backup consistente

```bash
PYTHONPATH=src python3 -m alex_jarvis.cli backup create
PYTHONPATH=src python3 -m alex_jarvis.cli backup verify /ruta/al/backup
```

- Usa SQLite `Connection.backup`, no copias manuales incoherentes de WAL.
- Incluye `tasks.sqlite`, `memory.sqlite`, `journal.jsonl` y `manifest.json`.
- El manifiesto registra formato, versión, fecha, tamaño y SHA-256 de cada archivo.
- No incluye `.env`, credenciales, checkpoints ni archivos arbitrarios.
- El destino nuevo nunca se sobrescribe.

## Restauración reversible

```bash
PYTHONPATH=src python3 -m alex_jarvis.cli backup restore /ruta/al/backup --yes
```

- Verifica hashes antes de restaurar.
- Exige `--yes` y se ejecuta antes de abrir las bases.
- Si hay datos actuales, los mueve a `.alex.pre-restore-*` en lugar de eliminarlos.
- Verifica otra vez el resultado copiado.

`--yes` es una aprobación explícita, no una opción predeterminada. La restauración con ALEX abierto no está soportada.

## Retención opt-in

```bash
# Preview: no modifica nada
PYTHONPATH=src python3 -m alex_jarvis.cli retention

# Aplicación explícita
PYTHONPATH=src python3 -m alex_jarvis.cli retention --apply --yes \
  --episodic-days 30 --operational-days 90 --task-days 90 \
  --journal-days 90 --tombstone-days 30 --checkpoint-days 90
```

Solo afecta a:

- Memorias episódicas y operativas antiguas.
- Tombstones antiguos.
- Tareas terminales antiguas; las pendientes se conservan.
- Registros de journal antiguos, dejando evento `retention.pruned`.
- Checkpoints antiguos dentro del directorio autorizado.

Perfil, semántica y proyectos no se borran con la política predeterminada. La aplicación es una decisión de datos potencialmente irreversible, por lo que requiere `--apply --yes`.

## Evidencia

- Backup creado con conexiones abiertas y verificado.
- Corrupción de journal detectada por hash y restauración rechazada.
- Restauración sin `--yes` denegada.
- Recuerdo original recuperado y posterior excluido tras restaurar.
- Estado anterior conservado y comprobado.
- Preview sin cambios y aplicación limitada a datos autorizados.
- Suite completa: **113 pruebas `unittest` superadas**.

## Límites

- SHA-256 detecta alteraciones, pero no autentica quién creó el backup; no hay firma digital.
- No hay cifrado del backup ni programación automática.
- El borrado físico forense en SSD, snapshots y copias externas no está garantizado.
- No hay replicación ni almacenamiento remoto: cualquier copia externa requiere consentimiento y clasificación.
