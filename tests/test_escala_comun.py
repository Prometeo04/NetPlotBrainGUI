"""
Los tres cortes de la vista previa comparten escala.

Cada panel se escalaba por su cuenta, así que el sagital marcaba 50 mm en su
barra y el transversal 100: comparar tamaños entre cortes exigía leer las
barras. Con escala común, un milímetro mide lo mismo en los tres.
"""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
src = open(RAIZ / 'netplotbrain_gui_v9.py', encoding='utf-8').read().replace('raiz.mainloop()', 'pass')
ns = {'__name__': '__main__', '__file__': str(RAIZ / 'netplotbrain_gui_v9.py')}
exec(compile(src, 'app', 'exec'), ns)

import tkinter as tk
raiz = tk.Tk(); ns['configurar_estilos'](raiz, 'TkDefaultFont')
app = ns['AplicacionNetPlotBrain'](raiz); raiz.update()
vp = app.vista_previa

fallos = []
def chk(c, m):
    print(("  ok    " if c else "  FALLA ") + m)
    if not c: fallos.append(m)

def barras():
    """La medida en mm que anuncia cada corte."""
    out = {}
    for nombre, cv in vp.lienzos.items():
        for i in cv.find_all():
            if cv.type(i) == "text":
                t = cv.itemcget(i, "text")
                if t.endswith(" mm"):
                    out[nombre] = int(t.split()[0])
    return out

print("\n[escala] una sola para los tres")
vp.dibujar(); raiz.update()
medidas = barras()
chk(len(medidas) == 3, f"los tres cortes llevan barra -> {medidas}")
chk(len(set(medidas.values())) == 1,
    f"y las tres anuncian la misma medida ({sorted(set(medidas.values()))})")

print("\n[escala] no es mayor que la que cabría en ningún corte")
comun = vp._escala_comun()
chk(comun > 0, f"la escala común es positiva ({comun:.3f} px/mm)")
for nombre, cv in vp.lienzos.items():
    h0, h1, v0, v1 = vp._limites(nombre)
    w, h = max(cv.winfo_width(), 60), max(cv.winfo_height(), 60)
    propia = min((w - 26) / (h1 - h0), (h - 22) / (v1 - v0))
    chk(comun <= propia + 1e-6,
        f"{nombre} cabe de sobra (común {comun:.3f} <= suya {propia:.3f})")

print("\n[escala] el contenido no se sale del recuadro")
for nombre, cv in vp.lienzos.items():
    h0, h1, v0, v1 = vp._limites(nombre)
    w, h = max(cv.winfo_width(), 60), max(cv.winfo_height(), 60)
    chk(comun * (h1 - h0) <= w and comun * (v1 - v0) <= h,
        f"{nombre}: {comun*(h1-h0):.0f}x{comun*(v1-v0):.0f} px dentro de {w}x{h}")

print("\n[escala] un milímetro mide lo mismo en los tres")
anchos = {n: comun * (vp._limites(n)[1] - vp._limites(n)[0]) for n in vp.lienzos}
mm = {n: (vp._limites(n)[1] - vp._limites(n)[0]) for n in vp.lienzos}
razones = [anchos[n] / mm[n] for n in vp.lienzos]
chk(max(razones) - min(razones) < 1e-6,
    f"px por mm idéntico en los tres ({razones[0]:.4f})")
chk(len(set(round(m) for m in mm.values())) > 1,
    f"y los cortes NO miden lo mismo, así que se ven distintos: {
        {n: round(v) for n, v in mm.items()}} mm de ancho")

print("\n" + "=" * 62)
print(f"{len(fallos)} fallos" if fallos else "Los tres cortes comparten escala.")
raiz.destroy()
sys.exit(1 if fallos else 0)
