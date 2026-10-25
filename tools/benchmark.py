"""Mide la eficacia del OCR + extractor contra respuestas conocidas.

Uso:  python tools/benchmark.py data/samples/limpio            (carpeta con imágenes y labels.json)
      OCR_ENGINE=paddle python tools/benchmark.py <carpeta>    (forzar motor)

labels.json:  {"foto1.jpg": {"curp": "...", "nombre": "...", "apellido_paterno": "...", ...}, ...}
Para documentos REALES, cree ese archivo a mano con los datos correctos de cada foto.

Métrica clave: ERROR SILENCIOSO = campo mal leído que el sistema marcó "ok" (nadie lo revisaría).
"""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.services.extractor import extract_structured, norm
from app.services.ocr_engine import extract_lines

def main(carpeta):
    labels = json.load(open(os.path.join(carpeta, "labels.json"), encoding="utf-8"))
    campos = sorted({k for v in labels.values() for k in v})
    tot = {c: dict(ok=0, mal_marcado=0, mal_silencioso=0, faltante=0) for c in campos}
    perfectos, tiempos, motor = 0, [], ""
    for nombre, esperado in labels.items():
        t0 = time.time()
        lines, motor = extract_lines(open(os.path.join(carpeta, nombre), "rb").read())
        r = extract_structured(lines, list(esperado), motor); tiempos.append(time.time() - t0)
        todo_ok = True
        for c, v in esperado.items():
            d = r.details[c]
            if d.value is None: tot[c]["faltante"] += 1; todo_ok = False
            elif norm(d.value) == norm(v): tot[c]["ok"] += 1
            else:
                todo_ok = False
                tot[c]["mal_silencioso" if d.status == "ok" else "mal_marcado"] += 1
        perfectos += todo_ok
    n = len(labels)
    print(f"\nMotor: {motor} | Imágenes: {n} | Tiempo medio: {sum(tiempos)/n:.2f} s\n")
    print(f"{'campo':20}{'correcto':>10}{'mal (marcado)':>15}{'mal (SILENCIOSO)':>18}{'no detectado':>14}")
    for c in campos:
        t = tot[c]; print(f"{c:20}{t['ok']/n:>10.0%}{t['mal_marcado']/n:>15.0%}{t['mal_silencioso']/n:>18.0%}{t['faltante']/n:>14.0%}")
    campos_tot = n * len(campos); ok = sum(t["ok"] for t in tot.values()); sil = sum(t["mal_silencioso"] for t in tot.values())
    print(f"\nCampos correctos: {ok/campos_tot:.1%} | Error silencioso: {sil/campos_tot:.1%} | Documentos 100% correctos: {perfectos/n:.0%}")

if __name__ == "__main__":
    main(sys.argv[1]) if len(sys.argv) == 2 else sys.exit(__doc__)
