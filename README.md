> **Versión dada de baja (09-12-2026).** Este portal fue reemplazado por la versión con contraseña:
> https://paulgoodman0499.github.io/lex-usach-clave/ (repo `lex-usach-clave`).
> El portal original quedó guardado en `archivo/portal_original.html` y las actualizaciones automáticas
> están desactivadas (Actions → workflows en estado *disabled*). Para reactivarlo: devolver ese archivo a
> `docs/index.html`, ejecutar `python indexar_lex.py --modo excel` y volver a habilitar los workflows.

# Índice LEX – Normativa interna USACH

Herramienta que recorre el **buscador público de normativa interna** de Contraloría Universitaria USACH
(<https://documentos.contraloria.usach.cl/publics/normativa_interna.php>) y genera un Excel con
**tipo, número, fecha, materia y enlace al PDF** de cada resolución, decreto y circular.

Solo registra metadatos y enlaces; no descarga ni redistribuye los documentos.

## Cómo se usa

1. **Automático:** cada lunes en la madrugada GitHub Actions actualiza el índice (solo agrega lo nuevo).
2. **Manual:** pestaña *Actions* → *Indexar LEX USACH* → *Run workflow*. Puedes filtrar por tipo y año.
3. **Descargar el Excel:**
   - desde el repositorio: `salida/LEX_USACH.xlsx` → *Download raw file*; o
   - desde la ejecución: sección *Artifacts* → `LEX_USACH`.
4. Subir el Excel a Drive.

La primera ejecución completa (≈3.400 fichas) tarda cerca de 1–2 horas por la pausa de cortesía
entre consultas. Las siguientes son rápidas porque no vuelven a consultar fichas ya registradas.

## Uso local (opcional)

```bash
pip install -r requirements.txt
python indexar_lex.py --modo indice                 # todo el índice
python indexar_lex.py --modo indice --tipo RES --anio 2026
python indexar_lex.py --modo barrido --anio 2026 --desde 1 --hasta 9999 --leer-pdf
python indexar_lex.py --modo excel                  # solo regenerar el Excel
```

| Modo | Qué hace |
|---|---|
| `indice` | Recorre el buscador LEX página a página y abre cada ficha para obtener el enlace al PDF. Modo principal. |
| `barrido` | Prueba URLs `files/lex/R<aa><número>.pdf` de un año para detectar PDF publicados que no aparecen en el índice (columna *Origen* = barrido). |
| `excel` | Regenera `salida/LEX_USACH.xlsx` desde `datos/lex.csv`. |

## Archivos

- `datos/lex.csv`: base acumulada (clave `TIPO-NÚMERO-AÑO`).
- `salida/LEX_USACH.xlsx`: hoja **LEX** (filtros y enlaces) y hoja **Acerca de** (fuente y fecha).

## Resguardos

Pausa entre consultas, agente identificado, solo lectura de páginas públicas.
Los datos reflejan lo publicado por Contraloría Universitaria; ante dudas, prevalece el documento oficial.
