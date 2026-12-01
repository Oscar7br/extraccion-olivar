import time
import truststore
truststore.inject_into_ssl()  # usar los certificados de confianza de Windows

# Importar faster_whisper ANTES que paddle (si no, chocan sus DLL en Windows)
t = time.time()
from faster_whisper import WhisperModel
model = WhisperModel("small", device="cpu", compute_type="int8")
print(f"faster-whisper OK (modelo small, int8, CPU) en {time.time()-t:.1f}s")

t = time.time()
import paddle
from paddleocr import PaddleOCR
ocr = PaddleOCR(lang="es", use_doc_orientation_classify=False,
                use_doc_unwarping=False, use_textline_orientation=False)
print(f"PaddleOCR OK (paddle {paddle.__version__}) en {time.time()-t:.1f}s")
