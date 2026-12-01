"""OCR de los PDFs escaneados con PaddleOCR, usando varios núcleos.

Lee cada página de los PDFs de insumos-clase2/pdfs-escaneados y guarda su
texto renglón por renglón en:

    datos/ocr/<nombre-del-pdf>/pagina-01.txt

Uso (desde la carpeta del repositorio, con el entorno activado):

    python scripts/ocr_pdfs.py                       # todos los PDFs
    python scripts/ocr_pdfs.py --pdf reporte-258     # solo los que contengan ese texto
    python scripts/ocr_pdfs.py --procesos 2 --sobrescribir

Las páginas ya procesadas se saltan, salvo que se use --sobrescribir.
"""

import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_PDFS = RAIZ / "insumos-clase2" / "pdfs-escaneados"
CARPETA_SALIDA = RAIZ / "datos" / "ocr"

# Los escaneos están a ~144 dpi; renderizar a esa resolución evita reescalar.
DPI_POR_DEFECTO = 144

_ocr = None  # un modelo por proceso, cargado una sola vez


def iniciar_proceso(hilos_por_proceso):
    """Carga PaddleOCR en cada proceso trabajador."""
    global _ocr
    import truststore
    truststore.inject_into_ssl()  # certificados de Windows (por si baja modelos)

    from paddleocr import PaddleOCR
    _ocr = PaddleOCR(
        # Modelos "mobile": en esta laptop ~35 s/página; los "medium" tardan >400 s.
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="latin_PP-OCRv5_mobile_rec",  # español
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        cpu_threads=hilos_por_proceso,
        # Aceleración oneDNN. Requiere paddlepaddle 3.2.2: en 3.3 falla con
        # "ConvertPirAttribute2RuntimeAttribute not support".
        enable_mkldnn=True,
    )


def agrupar_en_renglones(textos, cajas):
    """Junta las cajas de texto que están a la misma altura en un solo renglón.

    `cajas` son [x1, y1, x2, y2]. Dos cajas van en el mismo renglón si se
    solapan verticalmente en más de la mitad de la altura de la más baja.
    """
    piezas = sorted(zip(textos, cajas), key=lambda p: (p[1][1] + p[1][3]) / 2)
    renglones = []  # cada uno: [y1, y2, [(x1, texto), ...]]
    for texto, (x1, y1, x2, y2) in piezas:
        if not texto.strip():
            continue
        if renglones:
            ry1, ry2, items = renglones[-1]
            solape = min(ry2, y2) - max(ry1, y1)
            if solape > 0.5 * min(ry2 - ry1, y2 - y1):
                items.append((x1, texto))
                renglones[-1][0] = min(ry1, y1)
                renglones[-1][1] = max(ry2, y2)
                continue
        renglones.append([y1, y2, [(x1, texto)]])
    return [" ".join(t for _, t in sorted(items)) for _, _, items in renglones]


def procesar_pagina(ruta_pdf, indice, dpi, ruta_salida):
    """Renderiza una página, la pasa por OCR y guarda el texto."""
    import pypdfium2 as pdfium

    inicio = time.time()
    documento = pdfium.PdfDocument(ruta_pdf)
    try:
        # pypdfium2 entrega la imagen en BGR, el formato que espera PaddleOCR
        imagen = documento[indice].render(scale=dpi / 72).to_numpy()
    finally:
        documento.close()

    resultado = _ocr.predict(imagen)[0]
    renglones = agrupar_en_renglones(resultado["rec_texts"],
                                     resultado["rec_boxes"].tolist())

    ruta_salida.parent.mkdir(parents=True, exist_ok=True)
    ruta_salida.write_text("\n".join(renglones) + "\n", encoding="utf-8")
    return len(renglones), time.time() - inicio


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pdf", nargs="*", default=None,
                        help="procesar solo los PDFs cuyo nombre contenga estos textos")
    parser.add_argument("--procesos", type=int, default=None,
                        help="procesos en paralelo (por defecto: núcleos físicos)")
    parser.add_argument("--dpi", type=int, default=DPI_POR_DEFECTO)
    parser.add_argument("--sobrescribir", action="store_true",
                        help="volver a procesar páginas que ya tienen texto")
    args = parser.parse_args()

    import psutil
    import pypdfium2 as pdfium

    pdfs = sorted(CARPETA_PDFS.glob("*.pdf"))
    if args.pdf:
        pdfs = [p for p in pdfs if any(f in p.name for f in args.pdf)]
    if not pdfs:
        sys.exit("No se encontró ningún PDF con ese nombre.")

    # Lista de páginas pendientes
    tareas = []
    for ruta_pdf in pdfs:
        documento = pdfium.PdfDocument(ruta_pdf)
        n_paginas = len(documento)
        documento.close()
        for i in range(n_paginas):
            salida = CARPETA_SALIDA / ruta_pdf.stem / f"pagina-{i + 1:02d}.txt"
            if args.sobrescribir or not salida.exists():
                tareas.append((ruta_pdf, i, salida))
    if not tareas:
        print("Todas las páginas ya estaban procesadas (usa --sobrescribir para repetir).")
        return

    nucleos = psutil.cpu_count(logical=False) or 1
    hilos = os.cpu_count() or 1
    procesos = max(1, min(args.procesos or nucleos, len(tareas)))
    hilos_por_proceso = max(1, hilos // procesos)
    print(f"{len(pdfs)} PDF(s), {len(tareas)} página(s) | "
          f"{procesos} procesos x {hilos_por_proceso} hilos | {args.dpi} dpi")

    inicio = time.time()
    errores = 0
    with ProcessPoolExecutor(max_workers=procesos, initializer=iniciar_proceso,
                             initargs=(hilos_por_proceso,)) as pool:
        futuros = {pool.submit(procesar_pagina, str(pdf), i, args.dpi, salida): salida
                   for pdf, i, salida in tareas}
        for hecho, futuro in enumerate(as_completed(futuros), 1):
            salida = futuros[futuro]
            nombre = f"{salida.parent.name}/{salida.name}"
            try:
                n, segundos = futuro.result()
                print(f"[{hecho}/{len(tareas)}] {nombre}: {n} renglones ({segundos:.0f} s)")
            except Exception as e:  # una página fallida no detiene las demás
                errores += 1
                print(f"[{hecho}/{len(tareas)}] {nombre}: ERROR {e}", file=sys.stderr)

    minutos = (time.time() - inicio) / 60
    print(f"Listo en {minutos:.1f} min. Texto en {CARPETA_SALIDA.relative_to(RAIZ)}"
          + (f" | {errores} página(s) con error" if errores else ""))


if __name__ == "__main__":  # necesario en Windows para usar varios procesos
    main()
