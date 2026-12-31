"""
Barra de escala y sagital alineado con la vista elegida.

Se comprueba sobre el lienzo y sobre el estado, no con capturas de pantalla:
en un entorno sin pantalla el framebuffer que devuelve la captura va retrasado
y muestra el dibujo anterior.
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

def x_nodos(corte="Sagital"):
    cv = vp.lienzos[corte]
    return sorted(round((c[0] + c[2]) / 2) for i in cv.find_all()
                  if cv.type(i) == "oval" for c in [cv.coords(i)])

print("\n[sagital] sigue a la vista elegida")
chk(vp.vista_sagital_invertida is False, "al abrir no esta invertido")
for codigo, esperado in [("L", True), ("R", False), ("preset-4", False),
                         ("L", True), ("360", False)]:
    vp.fijar_vista(codigo)
    chk(vp.vista_sagital_invertida is esperado,
        f"vista {codigo!r:9s} -> invertida={vp.vista_sagital_invertida}")

print("\n[sagital] el combo lo dispara")
app.var_vista.set("Sagital izquierdo")
chk(app._codigo_vista() == "L", "'Sagital izquierdo' se traduce a 'L'")
vp.fijar_vista(app._codigo_vista())
chk(vp.vista_sagital_invertida is True, "y deja el sagital invertido")

print("\n[sagital] los nodos se espejean, no solo la imagen")
vp.fijar_vista("R"); vp.dibujar(); raiz.update()
normal = x_nodos()
vp.fijar_vista("L"); vp.dibujar(); raiz.update()
invertido = x_nodos()
chk(len(normal) == len(invertido) and len(normal) > 1, f"hay nodos que comparar ({len(normal)})")
if len(normal) > 1:
    # El espejo gira sobre el centro del cerebro, no sobre el de los nodos,
    # así que no se puede dar por hecho dónde cae el eje: la propiedad que sí
    # define un espejo es que el mayor de un lado se empareje con el menor del
    # otro y que TODAS las parejas sumen lo mismo (el doble del eje).
    sumas = [a + b for a, b in zip(normal, sorted(invertido, reverse=True))]
    chk(max(sumas) - min(sumas) <= 2,
        f"cada nodo tiene su reflejo (las parejas suman {sorted(set(sumas))})"
        f"\n          normal   = {normal}\n          invertido= {invertido}")
    chk(normal != invertido, "y no son iguales")

print("\n[otros cortes] el coronal y el transversal NUNCA se invierten")
for corte in ("Coronal", "Transversal"):
    vp.fijar_vista("R"); vp.dibujar(); raiz.update(); a = x_nodos(corte)
    vp.fijar_vista("L"); vp.dibujar(); raiz.update(); b = x_nodos(corte)
    chk(a == b, f"{corte} no cambia con la vista")

print("\n[barra de escala] se dibuja con una medida redonda")
vp.dibujar(); raiz.update()
cv = vp.lienzos["Sagital"]
textos = [cv.itemcget(i, "text") for i in cv.find_all() if cv.type(i) == "text"]
barras = [t for t in textos if t.endswith(" mm")]
chk(len(barras) == 1, f"hay exactamente una etiqueta de escala -> {barras}")
if barras:
    valor = int(barras[0].split()[0])
    chk(valor in (1, 2, 5, 10, 20, 50, 100, 200), f"la medida es redonda -> {valor} mm")

print("\n" + "=" * 62)
print(f"{len(fallos)} fallos" if fallos else "Escala y sagital alineado funcionan.")
raiz.destroy()
sys.exit(1 if fallos else 0)
