# Cómo abrir y comprobar que funciona

1. Instalar:   pip install -r requirements.txt     (y opcional: sudo apt install tesseract-ocr tesseract-ocr-spa)
2. Iniciar:    python main.py
3. Abrir en el navegador:  http://127.0.0.1:8000     (NO abrir index.html con doble clic)
4. Verificar:  http://127.0.0.1:8000/health  debe responder {"status":"ok"}

## Medir la eficacia
Con datos sintéticos (personas ficticias, 3 niveles de deterioro):
    python tools/make_samples.py -n 10 --out data/samples
    python tools/benchmark.py data/samples/limpio
    python tools/benchmark.py data/samples/medio
    python tools/benchmark.py data/samples/dificil

Con documentos REALES: ponga las fotos en una carpeta con un labels.json con los datos correctos:
    {"foto1.jpg": {"curp": "...", "nombre": "...", "apellido_paterno": "...", "apellido_materno": "...",
                   "fecha_nacimiento": "DD/MM/AAAA", "clave_elector": "...", "sexo": "H"}}
    python tools/benchmark.py mi_carpeta
Use OCR_ENGINE=paddle para forzar PaddleOCR y comparar contra OCR_ENGINE=tesseract.
Métrica clave: "error silencioso" (campo mal leído marcado como OK). Debe ser 0%.
