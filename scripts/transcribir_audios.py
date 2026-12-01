"""Transcribe con faster-whisper los audios de audio/.

Para cada audio guarda en datos/transcripciones/:
  <nombre>.csv  un segmento por fila: inicio, fin (en segundos), minuto (mm:ss),
                texto, prob_no_habla y confianza (avg_logprob de Whisper)
  <nombre>.txt  el mismo texto, legible, con la marca de tiempo de cada segmento

Los audios ya transcritos se saltan, salvo que se use --sobrescribir.

Uso (desde la carpeta del repositorio, con el entorno activado):

    python scripts/transcribir_audios.py
    python scripts/transcribir_audios.py --modelo base     # más rápido, menos preciso
"""

import argparse
import csv
import time
from pathlib import Path

import truststore
truststore.inject_into_ssl()  # certificados de Windows (por si baja el modelo)

# Importar faster_whisper ANTES que paddle si algún día se usan juntos
from faster_whisper import WhisperModel

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_AUDIO = RAIZ / "audio"
CARPETA_SALIDA = RAIZ / "datos" / "transcripciones"
EXTENSIONES = {".mp3", ".aac", ".ogg", ".wav", ".m4a"}


def decodificar(ruta, frecuencia=16000):
    """Audio -> numpy float32 mono a 16 kHz, lo que espera Whisper.

    Se hace aquí y no con faster_whisper.decode_audio porque este último usa un
    argumento (metadata_errors) que PyAV 19 ya no acepta.
    """
    import av
    import numpy as np

    remuestreador = av.AudioResampler(format="s16", layout="mono", rate=frecuencia)
    partes = []
    with av.open(str(ruta)) as contenedor:
        for cuadro in contenedor.decode(audio=0):
            for salida in remuestreador.resample(cuadro):
                partes.append(salida.to_ndarray().reshape(-1))
        for salida in remuestreador.resample(None):  # vaciar lo que quedó
            partes.append(salida.to_ndarray().reshape(-1))
    return np.concatenate(partes).astype(np.float32) / 32768.0


def minuto(segundos):
    return f"{int(segundos // 60):02d}:{int(segundos % 60):02d}"


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--modelo", default="small",
                        help="tiny, base, small (por defecto), medium...")
    parser.add_argument("--audio", nargs="*",
                        help="solo los audios cuyo nombre contenga estos textos")
    parser.add_argument("--sin-vad", action="store_true",
                        help="no filtrar por detección de voz (útil si hablan sobre música)")
    parser.add_argument("--minutos", type=float, default=None,
                        help="transcribir solo los primeros N minutos de cada audio")
    parser.add_argument("--sobrescribir", action="store_true")
    args = parser.parse_args()

    audios = sorted(p for p in CARPETA_AUDIO.iterdir() if p.suffix.lower() in EXTENSIONES)
    if args.audio:
        audios = [a for a in audios if any(t in a.name for t in args.audio)]
    pendientes = [a for a in audios
                  if args.sobrescribir or not (CARPETA_SALIDA / f"{a.stem}.csv").exists()]
    if not pendientes:
        print("No hay audios pendientes (usa --sobrescribir para repetir).")
        return

    CARPETA_SALIDA.mkdir(parents=True, exist_ok=True)
    # int8 en CPU: la opción más rápida en una laptop sin tarjeta gráfica
    modelo = WhisperModel(args.modelo, device="cpu", compute_type="int8")

    for audio in pendientes:
        inicio = time.time()
        muestras = decodificar(audio)
        if args.minutos:
            muestras = muestras[: int(args.minutos * 60 * 16000)]
        segmentos, info = modelo.transcribe(
            muestras,
            language="es",
            vad_filter=not args.sin_vad,       # salta tramos sin voz
            condition_on_previous_text=False,  # evita que repita frases en bucle
        )
        filas = []
        for s in segmentos:
            filas.append({"inicio": round(s.start, 1), "fin": round(s.end, 1),
                          "minuto": minuto(s.start), "texto": s.text.strip(),
                          "prob_no_habla": round(s.no_speech_prob, 2),
                          "confianza": round(s.avg_logprob, 2)})
        with (CARPETA_SALIDA / f"{audio.stem}.csv").open("w", newline="",
                                                         encoding="utf-8-sig") as f:
            escritor = csv.DictWriter(f, fieldnames=list(filas[0]) if filas else ["texto"])
            escritor.writeheader()
            escritor.writerows(filas)
        (CARPETA_SALIDA / f"{audio.stem}.txt").write_text(
            "".join(f"[{r['minuto']}] {r['texto']}\n" for r in filas), encoding="utf-8")
        print(f"{audio.name}: {len(filas)} segmentos, {info.duration / 60:.1f} min de "
              f"audio en {(time.time() - inicio) / 60:.1f} min")


if __name__ == "__main__":
    main()
