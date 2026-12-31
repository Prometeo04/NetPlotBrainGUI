"""
La vista previa debe reflejar el Estilo y el Hemisferio elegidos (puntos 4 y 9).
Se prueban las transformaciones sobre la imagen, sin depender de la pantalla:
capturar la ventana da framebuffers viejos y no sirve para verificar esto.
"""
import sys
import numpy as np
from pathlib import Path
from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
src = open(RAIZ / 'netplotbrain_gui_v9.py', encoding='utf-8').read().replace('raiz.mainloop()', 'pass')
ns = {'__name__': '__main__', '__file__': str(RAIZ / 'netplotbrain_gui_v9.py')}
exec(compile(src, 'app', 'exec'), ns)
VP = ns['VistaPrevia']; PILImage = ns['PILImage']


class Falsa:
    """Solo lo que usan los tres métodos; evita construir toda la ventana."""
    estilo = "surface"; hemisferio = "ambos"
    _aplicar_estilo = VP._aplicar_estilo
    _puntear = VP._puntear
    _recortar_hemisferio = VP._recortar_hemisferio


fallos = []
def chk(c, m):
    print(("  ok    " if c else "  FALLA ") + m)
    if not c: fallos.append(m)


# Imagen de prueba: un disco gris sobre blanco, como una silueta
lado = 97
y, x = np.indices((lado, lado))
disco = ((x - lado/2)**2 + (y - lado/2)**2) < (lado*0.42)**2
base_arr = np.where(disco, 198, 255).astype(np.uint8)
base = Image.fromarray(base_arr, mode="L")
v = Falsa()

def media_cerebro(im):
    a = np.asarray(im); c = a[a < 250]
    return float(c.mean()) if c.size else float('nan')

print("\n[4] El estilo cambia el tono")
tonos = {}
for est in ("surface", "glass", "filled", "cloudy"):
    v.estilo = est
    tonos[est] = media_cerebro(v._aplicar_estilo(base))
    print(f"      {est:8s} media del gris = {tonos[est]:6.1f}")
chk(tonos["glass"] > tonos["surface"] + 20, "glass es claramente mas claro que surface")
chk(tonos["filled"] < tonos["surface"] - 40, "filled es claramente mas oscuro que surface")
chk(len({round(t) for t in tonos.values()}) >= 3, "al menos tres tonos distintos entre los cuatro estilos")

print("\n[4] El punteado de cloudy sobrevive al escalado")
grande = (250, 250)
for est in ("surface", "glass", "cloudy"):
    v.estilo = est
    im = v._aplicar_estilo(base).resize(grande, PILImage.LANCZOS)
    blanco_antes = (np.asarray(im) >= 250).mean()
    blanco_despues = (np.asarray(v._puntear(im)) >= 250).mean()
    if est == "cloudy":
        chk(blanco_despues > blanco_antes + 0.15,
            f"cloudy queda punteado tras escalar ({100*blanco_antes:.0f}% -> {100*blanco_despues:.0f}% blanco)")
    else:
        chk(abs(blanco_despues - blanco_antes) < 1e-9, f"{est} no se puntea")

print("\n[9] El hemisferio recorta el coronal y el transversal")
v.estilo = "surface"
for corte in ("Coronal", "Transversal"):
    for hemi, vacio in (("left", "der"), ("right", "izq")):
        v.hemisferio = hemi
        a = np.asarray(v._recortar_hemisferio(base, corte, -97.0, 97.0))
        mitad = a.shape[1] // 2
        izq = (a[:, :mitad] < 250).mean(); der = (a[:, mitad:] < 250).mean()
        vac, lleno = (der, izq) if vacio == "der" else (izq, der)
        chk(vac == 0 and lleno > 0.1,
            f"{corte} con hemisferio {hemi}: la mitad {vacio} queda vacia ({100*vac:.0f}%)")

v.hemisferio = "left"
chk(np.array_equal(np.asarray(v._recortar_hemisferio(base, "Sagital", -97.0, 97.0)), base_arr),
    "el sagital no se recorta (de lado se ve igual con uno o dos hemisferios)")
v.hemisferio = "ambos"
chk(np.array_equal(np.asarray(v._recortar_hemisferio(base, "Coronal", -97.0, 97.0)), base_arr),
    "con 'ambos' no se recorta nada")

print("\n" + "=" * 62)
print(f"{len(fallos)} fallos" if fallos else "La vista previa refleja el estilo y el hemisferio.")
sys.exit(1 if fallos else 0)
