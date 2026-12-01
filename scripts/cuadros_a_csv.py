"""Convierte los cuadros del texto OCR (datos/ocr/) en un CSV por cuadro.

Cada CSV junta todos los meses procesados y tiene una columna "mes" (AAAA-MM,
el mes del reporte). Las filas TOTAL no se guardan: se usan para comprobar que
las filas suman bien.

Los cuadros se reconocen por su título, no por su número, por si la numeración
cambia de un mes a otro.

Celdas que el OCR no pudo leer (sobre todo "-" en celdas oscuras) quedan vacías
y se listan en datos/revisar.txt. Las que ya se revisaron contra la imagen del
PDF se corrigen con datos/correcciones_manuales.csv.

Convención: "-" en el reporte significa cero casos y se guarda como 0.

Uso:  python scripts/cuadros_a_csv.py
"""

import csv
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_OCR = RAIZ / "datos" / "ocr"
CARPETA_DATOS = RAIZ / "datos"
CORRECCIONES = CARPETA_DATOS / "correcciones_manuales.csv"

MESES = {"Ene": 1, "Feb": 2, "Mar": 3, "Abr": 4, "May": 5, "Jun": 6,
         "Jul": 7, "Ago": 8, "Set": 9, "Sep": 9, "Oct": 10, "Nov": 11, "Dic": 12}

# id: (texto que identifica el título, tipo, columnas numéricas)
CUADROS = {
    "muertos_heridos_por_caso": ("MUERTOS Y/O HERIDOS", "casos",
        ["muertos_total", "muertos_civiles", "muertos_pnp_ffaa",
         "heridos_total", "heridos_civiles", "heridos_pnp_ffaa"]),
    "conflictos_por_region": ("SEGÚN REGIÓN", "tabla",
        ["total", "porcentaje", "activo", "latente"]),
    "conflictos_por_autoridad": ("AUTORIDAD COMPETENTE", "tabla",
        ["total", "porcentaje", "gobierno_nacional", "gobierno_regional",
         "gobierno_local", "poder_judicial", "org_const_autonomo",
         "poder_legislativo"]),
    "conflictos_nuevos_por_mes": ("NUEVOS REGISTRADOS", "serie", ["casos"]),
    "conflictos_por_tipo": ("SEGÚN TIPO,", "tabla", ["casos", "porcentaje"]),
    "socioambientales_por_actividad": ("SEGÚN ACTIVIDAD", "tabla",
        ["casos", "porcentaje"]),
    "heridos_por_mes": ("HERIDOS EN CONFLICTOS", "serie", ["casos"]),
    "muertos_por_mes": ("MUERTOS EN CONFLICTOS", "serie", ["casos"]),
}
PRIMERA_COLUMNA = {"conflictos_por_region": "region",
                   "conflictos_por_autoridad": "tipo",
                   "conflictos_por_tipo": "tipo",
                   "socioambientales_por_actividad": "actividad",
                   "muertos_heridos_por_caso": "lugar_caso"}

NUMERO = r"(?:-|\d+(?:[.,]\d+)?%?)"
FILA = re.compile(rf"^(?P<etiqueta>.*?[^\d\s.%-])\s+(?P<valores>{NUMERO}(?:\s+{NUMERO})*)$")


def a_numero(token):
    """'-' -> 0, '12.8%' -> 12.8, '25' -> 25."""
    if token == "-":
        return 0
    token = token.rstrip("%").replace(",", ".")
    return float(token) if "." in token else int(token)


def bloques_de_cuadros(lineas):
    """Devuelve {id_cuadro: (numero, lineas_del_cuadro)} para una página."""
    encontrados = {}
    for i, linea in enumerate(lineas):
        m = re.match(r"Cuadro N\.?\s*°\s*(\d+)", linea)
        if not m:
            continue
        titulo = lineas[i + 1] if i + 1 < len(lineas) else ""
        id_cuadro = next((k for k, (clave, _, _) in CUADROS.items()
                          if clave in titulo.upper()), None)
        if id_cuadro is None:
            continue
        cuerpo = []
        for siguiente in lineas[i + 2:]:
            if siguiente.startswith("Fuente"):
                break
            cuerpo.append(siguiente)
        encontrados[id_cuadro] = (int(m.group(1)), titulo, cuerpo)
    return encontrados


def leer_tabla(id_cuadro, cuerpo, mes, avisos):
    columnas = CUADROS[id_cuadro][2]
    filas, total = [], None
    for linea in cuerpo:
        m = FILA.match(linea)
        if not m:
            continue  # títulos de columnas, "(Número de casos)", etc.
        valores = m.group("valores").split()
        if len(valores) != len(columnas):
            avisos.append(f"{mes} {id_cuadro}: fila '{linea}' tiene {len(valores)} "
                          f"valores, se esperaban {len(columnas)}")
            continue
        registro = dict(zip(columnas, map(a_numero, valores)))
        if m.group("etiqueta").upper() == "TOTAL":
            total = registro
        else:
            filas.append({PRIMERA_COLUMNA[id_cuadro]: m.group("etiqueta"), **registro})
    # Comprobar que las filas suman el TOTAL
    if total is None:
        avisos.append(f"{mes} {id_cuadro}: no se encontró la fila TOTAL")
    else:
        for col in columnas:
            if col == "porcentaje":
                continue
            suma = sum(f[col] for f in filas)
            if suma != total[col]:
                avisos.append(f"{mes} {id_cuadro}: la columna '{col}' suma {suma} "
                              f"pero el TOTAL dice {total[col]}")
    return filas


def leer_serie(id_cuadro, cuerpo, mes, avisos):
    """Series mensuales: una fila de años, una de meses y una de valores
    (a veces el OCR intercala meses y valores en la misma línea)."""
    meses, valores, anios = [], [], []
    for linea in cuerpo:
        for token in linea.split():
            if re.fullmatch(r"20\d\d", token):
                anios.append(int(token))
            elif token in MESES:
                meses.append(token)
            elif re.fullmatch(NUMERO, token):
                valores.append(a_numero(token))
    if not meses or not anios:
        avisos.append(f"{mes} {id_cuadro}: no se encontraron los meses")
        return []
    if len(valores) == len(meses) - 1:
        # El mes del reporte va resaltado en oscuro y el OCR suele perder su "-"
        valores.append(None)
        avisos.append(f"{mes} {id_cuadro}: falta el valor del último mes "
                      f"({meses[-1]}); queda vacío")
    elif len(valores) != len(meses):
        avisos.append(f"{mes} {id_cuadro}: {len(meses)} meses y {len(valores)} "
                      f"valores; no se pueden emparejar")
        valores = [None] * len(meses)
    # Asignar año: empieza en el primer año y avanza al pasar de Dic a Ene
    filas, anio, anterior = [], anios[0], 0
    for nombre, valor in zip(meses, valores):
        numero = MESES[nombre]
        if numero < anterior:
            anio += 1
        anterior = numero
        filas.append({"periodo": f"{anio}-{numero:02d}", "casos": valor})
    return filas


def leer_casos(id_cuadro, cuerpo, mes, avisos):
    """Muertos y heridos por caso. Muchas celdas son '-' y el OCR las pierde."""
    columnas = CUADROS[id_cuadro][2]
    texto = " ".join(cuerpo)
    filas = []
    for m in re.finditer(r"Caso:\s*(.+?\))\.?\s*((?:" + NUMERO + r"\s*)*)(?=Caso:|$)", texto):
        valores = m.group(2).split()
        registro = {"lugar_caso": m.group(1).strip()}
        if len(valores) == len(columnas):
            registro.update(zip(columnas, map(a_numero, valores)))
        else:
            registro.update({c: None for c in columnas})
            avisos.append(f"{mes} {id_cuadro}: el caso '{m.group(1)}' tiene "
                          f"{len(valores)} valores legibles de {len(columnas)}; queda vacío")
        filas.append(registro)
    return filas


LECTORES = {"tabla": leer_tabla, "serie": leer_serie, "casos": leer_casos}


def aplicar_correcciones(tablas, avisos):
    if not CORRECCIONES.exists():
        return
    with CORRECCIONES.open(encoding="utf-8") as f:
        for c in csv.DictReader(f):
            filas = tablas.get(c["cuadro"], [])
            clave = PRIMERA_COLUMNA.get(c["cuadro"], "periodo")
            objetivo = [r for r in filas if r["mes"] == c["mes"] and r[clave] == c["fila"]]
            if not objetivo:
                avisos.append(f"Corrección sin destino: {dict(c)}")
                continue
            for r in objetivo:
                r[c["columna"]] = a_numero(c["valor"])
    # Marcar como resueltos los avisos de celdas que ya no están vacías
    for i, aviso in enumerate(avisos):
        if "queda vacío" in aviso:
            mes, id_cuadro = aviso.split(":")[0].split()
            if all(v is not None for r in tablas.get(id_cuadro, []) if r["mes"] == mes
                   for v in r.values()):
                avisos[i] = aviso.replace("queda vacío", "corregido a mano "
                                          "(ver correcciones_manuales.csv)")


def main():
    tablas = {k: [] for k in CUADROS}
    avisos = []
    inventario = []
    for carpeta in sorted(p for p in CARPETA_OCR.iterdir() if p.is_dir()):
        m = re.search(r"(\d{4})-(\d{2})", carpeta.name)
        mes = f"{m.group(1)}-{m.group(2)}"
        vistos = set()
        for pagina in sorted(carpeta.glob("pagina-*.txt")):
            lineas = pagina.read_text(encoding="utf-8").splitlines()
            for id_cuadro, (numero, titulo, cuerpo) in bloques_de_cuadros(lineas).items():
                vistos.add(id_cuadro)
                inventario.append((carpeta.name, pagina.stem, numero, titulo))
                tipo = CUADROS[id_cuadro][1]
                for fila in LECTORES[tipo](id_cuadro, cuerpo, mes, avisos):
                    tablas[id_cuadro].append({"mes": mes, **fila})
        for faltante in sorted(set(CUADROS) - vistos):
            avisos.append(f"{mes}: no se encontró el cuadro '{faltante}'")

    aplicar_correcciones(tablas, avisos)

    for id_cuadro, filas in tablas.items():
        if not filas:
            continue
        ruta = CARPETA_DATOS / f"{id_cuadro}.csv"
        with ruta.open("w", newline="", encoding="utf-8-sig") as f:  # -sig: Excel lee bien las tildes
            escritor = csv.DictWriter(f, fieldnames=list(filas[0]))
            escritor.writeheader()
            escritor.writerows(filas)

    print("Cuadros encontrados:")
    for pdf, pagina, numero, titulo in inventario:
        print(f"  {pdf} {pagina}  Cuadro {numero}: {titulo}")
    print("\nFilas por CSV y mes:")
    for id_cuadro, filas in tablas.items():
        conteo = {}
        for f in filas:
            conteo[f["mes"]] = conteo.get(f["mes"], 0) + 1
        vacias = sum(1 for f in filas for v in f.values() if v is None)
        print(f"  {id_cuadro}.csv: " + ", ".join(f"{m} = {n}" for m, n in conteo.items())
              + (f"  ({vacias} celdas vacías)" if vacias else ""))

    (CARPETA_DATOS / "revisar.txt").write_text(
        "\n".join(avisos) + "\n" if avisos else "Sin avisos.\n", encoding="utf-8")
    print(f"\n{len(avisos)} aviso(s) en datos/revisar.txt:")
    for a in avisos:
        print("  - " + a)


if __name__ == "__main__":
    main()
