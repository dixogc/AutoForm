"""Mide la eficacia del OCR + extractor contra respuestas conocidas.

Uso:  .venv\\Scripts\\python.exe tools/benchmark.py data/samples/medio   (una carpeta con labels.json = un tipo)
      .venv\\Scripts\\python.exe tools/benchmark.py data/real           (cada subcarpeta con labels.json = un tipo)
      $env:OCR_MODELOS = "preciso"; $env:OCR_PASOS = "recorte"        (comparar modelos / pasos de preprocesado)

labels.json:  {"foto1.jpg": {"curp": "...", "nombre": "...", "apellido_paterno": "...", ...}, "curp.pdf": {...}}
Se aceptan imágenes y PDF. Para documentos REALES, cree ese archivo a mano con los datos correctos.

ACCURACY = campos correctos / campos esperados (correcto aunque el sistema lo marque "revisar"). Meta: 80%.
ERROR SILENCIOSO = campo mal leído que el sistema marcó "ok" (nadie lo revisaría). Debe tender a 0%.
Los campos mal leídos o no encontrados se guardan en <carpeta>/errores.csv para analizarlos.
"""
import csv, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.services.entrada import leer_documento
from app.services.extractores.comun import norm
from app.services.extractores.registro import DOCUMENTOS, TIPO_DEFECTO, extraer

META = 0.80
TIPO_MIME = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}

def marca(x):
    return "✔" if x >= META else "✘"

def evaluar(carpeta):
    labels = json.load(open(os.path.join(carpeta, "labels.json"), encoding="utf-8"))
    campos = sorted({k for v in labels.values() for k in v})
    # El tipo sale del nombre de la carpeta (data/real/curp -> curp); las muestras sintéticas son INE
    tipo = os.path.basename(os.path.normpath(carpeta)).lower()
    tipo = tipo if tipo in DOCUMENTOS else TIPO_DEFECTO
    tot = {c: dict(n=0, ok=0, mal_marcado=0, mal_silencioso=0, faltante=0) for c in campos}
    perfectos, tiempos, motores, errores = 0, [], set(), []
    for nombre, esperado in labels.items():
        ruta = os.path.join(carpeta, nombre)
        t0 = time.time()
        lines, motor = leer_documento(open(ruta, "rb").read(), TIPO_MIME.get(os.path.splitext(nombre)[1].lower()))
        r = extraer(tipo, lines, list(esperado), motor); tiempos.append(time.time() - t0); motores.add(motor)
        todo_ok = True
        for c, v in esperado.items():
            d, t = r.details[c], tot[c]; t["n"] += 1
            if d.value is not None and norm(d.value) == norm(v):
                t["ok"] += 1; continue
            todo_ok = False
            clase = "faltante" if d.value is None else "mal_silencioso" if d.status == "ok" else "mal_marcado"
            t[clase] += 1
            errores.append([nombre, c, v, d.value or "", d.status, clase, d.note or ""])
        perfectos += todo_ok

    n = len(labels)
    print(f"\n=== {os.path.basename(os.path.normpath(carpeta))} (extractor: {tipo}) ===")
    print(f"Motor: {', '.join(sorted(motores))} | Documentos: {n} | Tiempo medio: {sum(tiempos)/n:.2f} s\n")
    print(f"{'campo':20}{'accuracy':>10}{'mal (marcado)':>15}{'mal (SILENCIOSO)':>18}{'no detectado':>14}")
    for c in campos:
        t = tot[c]; k = t["n"]
        print(f"{c:20}{t['ok']/k:>8.0%} {marca(t['ok']/k)}{t['mal_marcado']/k:>15.0%}{t['mal_silencioso']/k:>18.0%}{t['faltante']/k:>14.0%}")
    esperados = sum(t["n"] for t in tot.values())
    acc = sum(t["ok"] for t in tot.values()) / esperados
    sil = sum(t["mal_silencioso"] for t in tot.values()) / esperados
    print(f"\nACCURACY: {acc:.1%} {marca(acc)} (meta {META:.0%}) | Error silencioso: {sil:.1%} | "
          f"Documentos 100% correctos: {perfectos/n:.0%}")

    with open(os.path.join(carpeta, "errores.csv"), "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([["archivo", "campo", "esperado", "obtenido", "estado", "tipo_error", "nota"]] + errores)
    return acc, sil, sum(tiempos) / n

def main(ruta):
    if os.path.exists(os.path.join(ruta, "labels.json")):
        evaluar(ruta); return
    tipos = sorted(d for d in os.listdir(ruta) if os.path.exists(os.path.join(ruta, d, "labels.json")))
    if not tipos:
        sys.exit(f"No hay labels.json en {ruta} ni en sus subcarpetas.")
    res = {t: evaluar(os.path.join(ruta, t)) for t in tipos}
    print(f"\n=== RESUMEN ===\n{'tipo':15}{'accuracy':>12}{'silencioso':>12}{'tiempo':>9}")
    for t, (acc, sil, tm) in res.items():
        print(f"{t:15}{acc:>10.1%} {marca(acc)}{sil:>12.1%}{tm:>8.1f}s")

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")   # ✔/✘ también al redirigir la salida a un archivo en Windows
    main(sys.argv[1]) if len(sys.argv) == 2 else sys.exit(__doc__)
