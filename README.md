# extraccion-olivar

Prueba de extracción de datos de dos fuentes difíciles de leer por computadora:

1. **Reportes escaneados de la Defensoría del Pueblo**: PDFs que son solo imagen. Se leen con OCR (PaddleOCR) y sus cuadros se convierten en CSV.
2. **Radios locales en vivo**: se graban varias a la vez, se transcriben con Whisper y se clasifica lo que se escucha (noticia, anuncio, música, publicidad o ruido).

Con esos datos se arma un informe de una página: [`informe/informe.docx`](informe/informe.docx).

> **Estado actual:** se procesó 1 de los 10 reportes (N.° 258, agosto 2025) y se transcribió 1 minuto de 1 radio. Los scripts ya están preparados para procesar el resto.

## Qué se hizo

| Paso | Script | Resultado |
|---|---|---|
| OCR de los PDFs, usando varios núcleos | `scripts/ocr_pdfs.py` | `datos/ocr/<reporte>/pagina-NN.txt`: texto renglón por renglón |
| Cuadros a CSV, con validación | `scripts/cuadros_a_csv.py` | 8 CSV en `datos/` (uno por cuadro, con columna `mes`) y `datos/revisar.txt` |
| Grabación de radios en paralelo | `scripts/grabar_radios.py` | `audio/*.mp3` y `audio/grabaciones.csv` |
| Transcripción | `scripts/transcribir_audios.py` | `datos/transcripciones/` (no se publica: ver abajo) |
| Clasificación de lo transcrito | a mano | `datos/radios.csv` |
| Informe | `scripts/generar_informe.py` | `informe/informe.docx` |

### CSV de la Defensoría (`datos/`)

Cada cuadro se reconoce por su título, no por su número. Las filas TOTAL no se guardan, pero se usan para comprobar que las filas suman bien. En el reporte, "-" significa cero casos y se guarda como `0`.

| Archivo | Cuadro (rep. 258) | Contenido |
|---|---|---|
| `conflictos_por_region.csv` | 3 | Casos por región, activos y latentes |
| `conflictos_por_autoridad.csv` | 7 | Casos por tipo y autoridad competente |
| `conflictos_nuevos_por_mes.csv` | 8 | Conflictos nuevos en los últimos 13 meses |
| `conflictos_por_tipo.csv` | 15 | Casos por tipo |
| `socioambientales_por_actividad.csv` | 17 | Conflictos socioambientales por actividad |
| `muertos_heridos_por_caso.csv` | 21 | Muertos y heridos por caso |
| `heridos_por_mes.csv` | 22 | Heridos en los últimos 13 meses |
| `muertos_por_mes.csv` | 23 | Muertos en los últimos 13 meses |

`datos/correcciones_manuales.csv` guarda las celdas que el OCR no pudo leer y que se corrigieron mirando la imagen del PDF, cada una con su motivo.

### `datos/radios.csv`

Tiene una fila por tramo de audio, con estas columnas: `radio`, `departamento`, `provincia`, `archivo`, `minuto`, `minuto_fin`, `tipo` (noticia, anuncio, musica, publicidad o ruido), `tema`, `lugar`, `cita` (literal) y `nota`. En las filas de música no se copia la letra.

## De dónde vienen los datos

Están en `insumos-clase2/`, material de la clase 2:

- **`pdfs-escaneados/`**: 10 *Reportes Mensuales de Conflictos Sociales* de la [Defensoría del Pueblo del Perú](https://www.defensoria.gob.pe/categorias_de_documentos/reportes/), de agosto 2025 a julio 2026. Son 5 páginas de cada reporte, convertidas a imagen. Faltan los N.° 261 (noviembre 2025) y 263 (enero 2026). **Los PDFs no se publican en este repositorio** (ver `.gitignore`).
- **`radios.csv`**: catálogo de 348 radios del Perú con la dirección de su señal en vivo. Viene del proyecto [Tremor](https://github.com/nicosil02/tremor) de Nicolás Silva Andújar (licencia MIT). La columna `respondio_30nov` indica qué radios respondieron en una prueba del instructor.
- **Audio**: grabado el 30 de noviembre de 2026 de las señales públicas de Radio Doble R 96.3 (Chachapoyas) y La Única Tropical Jumbilla (Bongará), en Amazonas. **Los audios no se publican.**

## Cómo repetirlo

Se probó en Windows 10 con una laptop de 2 núcleos, 8 GB de RAM y sin tarjeta gráfica.

### 1. Entorno

Instala **Python 3.12** y luego, desde la carpeta del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

La primera vez que se ejecutan, PaddleOCR y Whisper descargan sus modelos (unos 600 MB).

### 2. Defensoría: OCR y cuadros

```powershell
python scripts/ocr_pdfs.py                    # todos los PDFs (~35 s por página)
python scripts/ocr_pdfs.py --pdf reporte-259  # o solo uno
python scripts/cuadros_a_csv.py
```

Después revisa `datos/revisar.txt`. Si hay celdas vacías, compáralas con la imagen del PDF y agrega la corrección a `datos/correcciones_manuales.csv`. Luego vuelve a ejecutar `cuadros_a_csv.py`.

### 3. Radios: grabar y transcribir

```powershell
python scripts/grabar_radios.py --max 2 --minutos 5             # o --departamento Puno
python scripts/transcribir_audios.py --audio la-unica --minutos 1 --sin-vad
```

Después clasifica a mano cada tramo en `datos/radios.csv`.

### 4. Informe

```powershell
python scripts/generar_informe.py
```

## Problemas conocidos y cómo se resolvieron

- **Certificados SSL.** En esta red, Python rechazaba los certificados al descargar modelos. Los scripts llaman a `truststore.inject_into_ssl()`, que hace que Python use los certificados en los que confía Windows. La verificación sigue activa.
- **PaddlePaddle 3.3 falla con la aceleración oneDNN** (`ConvertPirAttribute2RuntimeAttribute not support`). Por eso se fija la versión **3.2.2**, y con ella cada página tarda unos 35 s en lugar de 150 s. Además se usan los modelos *mobile* (PP-OCRv5), porque los *medium* tardaban más de 400 s por página en esta laptop.
- **faster-whisper 1.2.1 no funciona con PyAV 19** (`metadata_errors`). Por eso `transcribir_audios.py` decodifica el audio por su cuenta.
- **Paddle y faster-whisper chocan en el mismo programa** (WinError 127) si se importa Paddle primero. Hay que importar `faster_whisper` antes que `paddle`.
- **Con música, Whisper falla de dos formas.** Su filtro de voz (VAD) descarta tramos enteros, así que hay que usar `--sin-vad`. Y a veces inventa frases que no están en el audio, como "Subtítulos realizados por la comunidad de Amara.org". Revisa siempre lo transcrito.

## Limitaciones

- **Cobertura:** 1 de 10 reportes y 1 minuto de 1 radio. Todavía no se puede comparar la cobertura de las radios con los datos de la Defensoría.
- **Correcciones manuales:** 7 celdas de los cuadros 21 y 23 se corrigieron a mano, porque el OCR no lee los "-" sobre fondo oscuro.
- **Errores en la fuente, sin corregir:**
  - En el Cuadro 17, las actividades suman 100 casos, pero el TOTAL dice 98.
  - En el mismo cuadro, la minería figura con 62.2 %, cuando 59/98 es 60.2 %.
  - El Cuadro 21 se titula "julio 2025" dentro del reporte de agosto.
- **Transcripciones:** no se publican (`datos/transcripciones/` está en `.gitignore`) porque pueden contener letras de canciones protegidas por derechos de autor. Se regeneran con el script.

## Estructura

```
insumos-clase2/   datos de partida (sin los PDFs)
scripts/          programas, en el orden de uso descrito arriba
datos/            texto OCR, CSV y correcciones
audio/            registro de grabaciones (sin los mp3)
informe/          informe de una página
```
