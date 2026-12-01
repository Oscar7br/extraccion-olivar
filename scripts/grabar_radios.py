"""Graba varias radios en vivo a la vez, cada una en su propio hilo.

Toma del catálogo insumos-clase2/radios.csv las radios que respondieron
(respondio_30nov = si), guarda el audio tal como llega (mp3/aac) en audio/ y
anota el resultado de cada una en audio/grabaciones.csv.

Uso (desde la carpeta del repositorio, con el entorno activado):

    python scripts/grabar_radios.py                     # 2 radios, 5 minutos
    python scripts/grabar_radios.py --max 8 --departamento Puno
    python scripts/grabar_radios.py --minutos 1

No necesita ffmpeg: guarda el flujo de bytes directamente. Por eso se saltan
las radios con listas de reproducción (.m3u8).
"""

import argparse
import csv
import re
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import truststore
truststore.inject_into_ssl()  # certificados de confianza de Windows

import pandas as pd
import requests

RAIZ = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ / "insumos-clase2" / "radios.csv"
CARPETA_AUDIO = RAIZ / "audio"

EXTENSIONES = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/aac": ".aac",
               "audio/aacp": ".aac", "audio/x-aac": ".aac", "audio/ogg": ".ogg",
               "application/ogg": ".ogg"}
CABECERAS = {"User-Agent": "Mozilla/5.0 (grabador de radios para investigación)"}


def nombre_archivo(texto):
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")[:50] or "radio"


def grabar(radio, fin, resultado):
    """Graba hasta la hora `fin`; si la señal se corta, reintenta y sigue
    escribiendo en el mismo archivo."""
    resultado.update(bytes=0, reconexiones=0, error="", archivo="")
    archivo = None
    try:
        while time.time() < fin:
            try:
                with requests.get(radio["stream"], stream=True, headers=CABECERAS,
                                  timeout=(10, 20)) as r:
                    r.raise_for_status()
                    tipo = r.headers.get("Content-Type", "").split(";")[0].strip().lower()
                    if archivo is None:
                        if tipo not in EXTENSIONES:
                            raise ValueError(f"no es un flujo de audio (Content-Type: {tipo or '?'})")
                        ruta = CARPETA_AUDIO / (f"{radio['inicio']}_{nombre_archivo(radio['medio'])}"
                                                + EXTENSIONES[tipo])
                        archivo = ruta.open("wb")
                        resultado["archivo"] = ruta.name
                        resultado["formato"] = tipo
                        resultado["kbps_declarado"] = r.headers.get("icy-br", "")
                    for bloque in r.iter_content(chunk_size=16384):
                        if bloque:
                            archivo.write(bloque)
                            resultado["bytes"] += len(bloque)
                        if time.time() >= fin:
                            break
            except (requests.RequestException, ValueError) as e:
                resultado["error"] = f"{type(e).__name__}: {e}"[:200]
                if archivo is None or isinstance(e, ValueError):
                    return  # nunca conectó o no es audio: no insistir
                resultado["reconexiones"] += 1
                time.sleep(3)
    finally:
        if archivo:
            archivo.close()


def duracion_real(ruta):
    """Duración del audio decodificándolo con PyAV (viene con faster-whisper)."""
    try:
        import av
        with av.open(str(ruta)) as contenedor:
            pista = contenedor.streams.audio[0]
            segundos = 0.0
            for paquete in contenedor.demux(pista):
                if paquete.duration and paquete.time_base:
                    segundos += float(paquete.duration * paquete.time_base)
            return segundos
    except Exception:
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--max", type=int, default=2, help="cuántas radios (por defecto 2)")
    parser.add_argument("--minutos", type=float, default=5)
    parser.add_argument("--departamento", help="solo radios de este departamento")
    args = parser.parse_args()

    catalogo = pd.read_csv(CATALOGO)
    radios = catalogo[(catalogo["respondio_30nov"] == "si")
                      & ~catalogo["stream"].str.contains(r"\.m3u8", na=False)]
    if args.departamento:
        radios = radios[radios["departamento"].str.lower() == args.departamento.lower()]
    radios = radios.head(args.max)
    if radios.empty:
        raise SystemExit("No hay radios que cumplan esas condiciones.")

    CARPETA_AUDIO.mkdir(exist_ok=True)
    inicio = datetime.now().strftime("%Y%m%d-%H%M")
    fin = time.time() + args.minutos * 60
    print(f"Grabando {len(radios)} radio(s) durante {args.minutos:g} min...")

    hilos, resultados = [], []
    for _, fila in radios.iterrows():
        radio = {**fila.to_dict(), "inicio": inicio}
        resultado = {"medio": fila["medio"], "departamento": fila["departamento"],
                     "stream": fila["stream"]}
        hilo = threading.Thread(target=grabar, args=(radio, fin, resultado), daemon=True)
        hilo.start()
        hilos.append(hilo)
        resultados.append(resultado)
    for hilo in hilos:
        hilo.join(timeout=args.minutos * 60 + 60)

    # Resultado de cada radio
    objetivo = args.minutos * 60
    for r in resultados:
        ruta = CARPETA_AUDIO / r["archivo"] if r.get("archivo") else None
        r["segundos_audio"] = round(duracion_real(ruta), 1) if ruta and r["bytes"] else 0
        r["grabo"] = "si" if r["segundos_audio"] >= 0.9 * objetivo else (
            "parcial" if r["segundos_audio"] > 0 else "no")

    registro = CARPETA_AUDIO / "grabaciones.csv"
    nuevo = not registro.exists()
    campos = ["fecha", "medio", "departamento", "stream", "grabo", "segundos_audio",
              "bytes", "formato", "kbps_declarado", "reconexiones", "archivo", "error"]
    with registro.open("a", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=campos, extrasaction="ignore")
        if nuevo:
            escritor.writeheader()
        for r in resultados:
            escritor.writerow({"fecha": inicio, **r})

    print()
    for r in resultados:
        detalle = (f"{r['segundos_audio'] / 60:.1f} min, {r['bytes'] / 1e6:.1f} MB -> {r['archivo']}"
                   if r["bytes"] else r["error"])
        print(f"[{r['grabo'].upper():7}] {r['medio']} ({r['departamento']}): {detalle}")
    print(f"\nRegistro en {registro.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
