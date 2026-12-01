"""Genera informe/informe.docx (1 página) a partir de los CSV de datos/ y audio/.

Las cifras del informe se calculan aquí desde los CSV; si los datos cambian,
basta con volver a ejecutar el script.

Uso:  python scripts/generar_informe.py
"""

import csv
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
SALIDA = RAIZ / "informe" / "informe.docx"

FUENTE = "Calibri"
GRIS = "D9E2F3"


def leer(ruta):
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# ---------- Datos ----------
autoridad = leer(DATOS / "conflictos_por_autoridad.csv")
mes = autoridad[0]["mes"]
autoridad = [r for r in autoridad if r["mes"] == mes]
for r in autoridad:
    r["total"] = int(r["total"])
    r["gobierno_nacional"] = int(r["gobierno_nacional"])
total_casos = sum(r["total"] for r in autoridad)
total_nacional = sum(r["gobierno_nacional"] for r in autoridad)
autoridad.sort(key=lambda r: -r["total"])

socio = next(r for r in autoridad if r["tipo"] == "Socioambiental")
actividad = [r for r in leer(DATOS / "socioambientales_por_actividad.csv") if r["mes"] == mes]
mineria = next(r for r in actividad if r["actividad"] == "Minería")
suma_actividad = sum(int(r["casos"]) for r in actividad)

correcciones = leer(DATOS / "correcciones_manuales.csv")
grabaciones = leer(RAIZ / "audio" / "grabaciones.csv")
radios = leer(DATOS / "radios.csv")
filas_catalogo = leer(RAIZ / "insumos-clase2" / "radios.csv")
catalogo = {r["medio"]: r for r in filas_catalogo}
n_catalogo = len(filas_catalogo)  # hay nombres repetidos: contar filas, no nombres
TIPOS = {"musica": "música", "noticia": "noticia", "anuncio": "anuncio",
         "publicidad": "publicidad", "ruido": "ruido"}
n_pdfs = len(list((RAIZ / "insumos-clase2" / "pdfs-escaneados").glob("*.pdf")))
n_ocr = len([p for p in (DATOS / "ocr").iterdir() if p.is_dir()])

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
anio, num_mes = mes.split("-")
mes_texto = f"{MESES[int(num_mes) - 1]} {anio}"


def pct(a, b):
    return f"{100 * a / b:.1f}%"


# ---------- Formato ----------
doc = Document()
seccion = doc.sections[0]
seccion.page_width, seccion.page_height = Cm(21), Cm(29.7)  # A4
for lado in ("left_margin", "right_margin"):
    setattr(seccion, lado, Cm(2))
seccion.top_margin = seccion.bottom_margin = Cm(1.8)

normal = doc.styles["Normal"]
normal.font.name = FUENTE
normal.font.size = Pt(10.5)
normal.element.rPr.rFonts.set(qn("w:eastAsia"), FUENTE)
normal.paragraph_format.space_after = Pt(3)
normal.paragraph_format.line_spacing = 1.05


def titulo_seccion(texto):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(texto)
    r.bold, r.font.size = True, Pt(12)
    r.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
    return p


def parrafo(*partes, estilo=None):
    """partes: textos, o tuplas (texto, 'b') para negrita."""
    p = doc.add_paragraph(style=estilo)
    for parte in partes:
        texto, negrita = (parte if isinstance(parte, tuple) else (parte, None))
        p.add_run(texto).bold = bool(negrita)
    return p


def vineta(*partes):
    p = parrafo(*partes, estilo="List Bullet")
    p.paragraph_format.space_after = Pt(1)
    return p


def sombrear(celda, color):
    tcPr = celda._tc.get_or_add_tcPr()
    sombra = OxmlElement("w:shd")
    sombra.set(qn("w:val"), "clear")
    sombra.set(qn("w:color"), "auto")
    sombra.set(qn("w:fill"), color)
    tcPr.append(sombra)


def tabla(encabezados, filas, anchos, alinear_derecha=(), negrita_ultima=False):
    t = doc.add_table(rows=1, cols=len(encabezados))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    # Anchos fijos: Word ignora los anchos de celda si la tabla se autoajusta
    tblPr = t._tbl.tblPr
    diseno = OxmlElement("w:tblLayout")
    diseno.set(qn("w:type"), "fixed")
    tblPr.append(diseno)
    for columna, ancho in zip(t.columns, anchos):
        columna.width = Cm(ancho)
    for fila_datos in filas:
        t.add_row()
    for i, fila in enumerate(t.rows):
        valores = encabezados if i == 0 else filas[i - 1]
        for j, (celda, valor) in enumerate(zip(fila.cells, valores)):
            celda.width = Cm(anchos[j])
            p = celda.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            if j in alinear_derecha:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r = p.add_run(str(valor))
            r.font.size = Pt(9.5)
            if i == 0:
                r.bold = True
                sombrear(celda, GRIS)
            elif negrita_ultima and i == len(t.rows) - 1:
                r.bold = True
    return t


def fuente_tabla(texto):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(1)
    r = p.add_run(texto)
    r.italic, r.font.size = True, Pt(8.5)


# ---------- Contenido ----------
p = doc.add_paragraph()
p.paragraph_format.space_after = Pt(0)
r = p.add_run("Conflictos sociales y radios locales: prueba de extracción")
r.bold, r.font.size = True, Pt(16)
r.font.color.rgb = RGBColor(0x1F, 0x3A, 0x5F)
p = doc.add_paragraph()
r = p.add_run(f"Datos de {mes_texto} · repositorio extraccion-olivar · "
              f"{date.today().strftime('%d/%m/%Y')}")
r.italic, r.font.size = True, Pt(9)

titulo_seccion("Pregunta")
parrafo("¿Qué tipos de conflicto social predominan en el Perú y qué autoridad debe "
        "atenderlos? Como prueba complementaria: ¿aparecen estos conflictos en la "
        "programación en vivo de radios locales?")

titulo_seccion("Fuentes y cómo se extrajeron")
vineta(("Defensoría del Pueblo: ", "b"),
       f"Reporte Mensual de Conflictos Sociales de {mes_texto}, PDF escaneado de 5 páginas. "
       "Texto leído con PaddleOCR (modelos PP-OCRv5 mobile, 2 procesos en paralelo). "
       "Un script convierte los 8 cuadros en CSV y compara cada columna con la fila TOTAL.")
vineta(("Radios: ", "b"),
       f"catálogo de {n_catalogo} radios del proyecto Tremor. Se grabaron 5 minutos de "
       f"{len(grabaciones)} radios de Amazonas a la vez; el primer minuto de una se "
       "transcribió con Whisper (faster-whisper, modelo small) y se clasificó a mano.")

titulo_seccion(f"Tabla 1. Conflictos según tipo y competencia del gobierno nacional, {mes_texto}")
principales, resto = autoridad[:5], autoridad[5:]
filas = [[r["tipo"], r["total"], pct(r["total"], total_casos), r["gobierno_nacional"]]
         for r in principales]
filas.append([f"Otros ({len(resto)} tipos)", sum(r["total"] for r in resto),
              pct(sum(r["total"] for r in resto), total_casos),
              sum(r["gobierno_nacional"] for r in resto)])
filas.append(["Total", total_casos, "100.0%", total_nacional])
tabla(["Tipo de conflicto", "Casos", "%", "Competencia del gob. nacional"], filas,
      [6.5, 2, 2, 5], alinear_derecha=(1, 2, 3), negrita_ultima=True)
fuente_tabla("Fuente: Defensoría del Pueblo, Reporte N.° 258, Cuadro 7 "
             "(datos/conflictos_por_autoridad.csv).")

titulo_seccion("Tabla 2. Radios grabadas el 30 de noviembre de 2026")
filas = []
for g in grabaciones:
    contenido = [f"{r['minuto']}–{r['minuto_fin']} {TIPOS.get(r['tipo'], r['tipo'])}"
                 for r in radios
                 if r["radio"] == g["medio"]]
    filas.append([g["medio"], catalogo[g["medio"]]["provincia"],
                  f"{float(g['segundos_audio']) / 60:.1f} min",
                  "1 min" if contenido else "No",
                  "; ".join(contenido) if contenido else "—"])
tabla(["Radio", "Provincia", "Grabado", "Transcrito", "Contenido identificado"], filas,
      [4.6, 2.3, 1.8, 1.9, 6.4])
fuente_tabla("Fuente: audio/grabaciones.csv y datos/radios.csv.")

titulo_seccion("Hallazgo")
parrafo("La mitad de los conflictos son socioambientales (",
        (f"{socio['total']} de {total_casos}", "b"),
        f"), y en {socio['gobierno_nacional']} de ellos ",
        (f"({pct(socio['gobierno_nacional'], socio['total'])})", "b"),
        " la autoridad competente es el gobierno nacional. Dentro de los socioambientales "
        f"predomina la minería ({mineria['casos']} casos). En el minuto de radio "
        "transcrito solo hubo música, así que aún no es posible comparar.")

titulo_seccion("Limitaciones y errores corregidos")
cuadros_corregidos = sorted({c["cuadro"] for c in correcciones})
vineta(("Cobertura: ", "b"),
       f"se procesó {n_ocr} de {n_pdfs} reportes y 1 minuto de 1 radio. "
       "Los insumos no incluyen los reportes N.° 261 y 263.")
vineta(("Correcciones manuales: ", "b"),
       f"{len(correcciones)} celdas que el OCR no leyó (guiones sobre fondo oscuro) en los "
       "cuadros de muertos y heridos (21 y 23), verificadas contra la imagen del PDF "
       "(datos/correcciones_manuales.csv).")
vineta(("Errores de la fuente, sin corregir: ", "b"),
       f"en el Cuadro 17 las actividades suman {suma_actividad} casos, pero el total dice "
       f"{socio['total']}, y la minería figura con {mineria['porcentaje']}% "
       f"cuando {mineria['casos']}/{socio['total']} es {pct(int(mineria['casos']), socio['total'])}. "
       "El Cuadro 21 se titula «julio 2025» en el reporte de agosto.")
vineta(("Whisper: ", "b"),
       "el filtro de voz descartó los 5 minutos por ser música; sin el filtro, Whisper "
       "inventó la frase «Subtítulos realizados por la comunidad de Amara.org», que se "
       "marcó como ruido.")

SALIDA.parent.mkdir(exist_ok=True)
doc.save(SALIDA)
print(f"Informe guardado en {SALIDA.relative_to(RAIZ)}")
