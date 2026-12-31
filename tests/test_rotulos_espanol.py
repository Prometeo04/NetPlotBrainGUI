"""
Los rótulos de los paneles salen en español.

netplotbrain los escribe en inglés desde plot_title.py, con un repertorio
cerrado. Aquí se comprueba contra los rótulos REALES que produce la librería,
no contra una lista que yo haya escrito de memoria: si una versión futura de
netplotbrain cambia el texto, esta prueba falla y avisa.
"""
import sys, tempfile
from pathlib import Path
import numpy as np, nibabel as nib, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt, netplotbrain
from scipy import ndimage

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
src = open(RAIZ / 'netplotbrain_gui_v9.py', encoding='utf-8').read().replace('raiz.mainloop()', 'pass')
ns = {'__name__': '__main__', '__file__': str(RAIZ / 'netplotbrain_gui_v9.py')}
exec(compile(src, 'app', 'exec'), ns)
rotulo = ns['rotulo_en_espanol']; traducir = ns['traducir_rotulos']

fallos = []
def chk(c, m):
    print(("  ok    " if c else "  FALLA ") + m)
    if not c: fallos.append(m)

print("\n[tabla] cada combinación dice lo que se VE, no desde dónde se mira")
casos = [
    ("Left",                        "Sagital izquierdo"),
    ("Right",                       "Sagital derecho"),
    ("Anterior",                    "Coronal anterior"),
    ("Posterior",                   "Coronal posterior"),
    ("Superior",                    "Transversal superior"),
    ("Inferior",                    "Transversal inferior"),
    ("Left (left hemisphere)",      "Hemisferio izquierdo, cara externa"),
    ("Right (left hemisphere)",     "Hemisferio izquierdo, cara interna"),
    ("Right (right hemisphere)",    "Hemisferio derecho, cara externa"),
    ("Left (right hemisphere)",     "Hemisferio derecho, cara interna"),
    ("Superior (left hemisphere)",  "Transversal superior (hemisferio izquierdo)"),
    ("Anterior (right hemisphere)", "Coronal anterior (hemisferio derecho)"),
]
for ingles, esperado in casos:
    obtenido = rotulo(ingles)
    chk(obtenido == esperado, f"{ingles:30s} -> {obtenido}")

print("\n[respeto] no toca lo que no es suyo")
for intacto in ("", None, "Mi red cerebral", "Figura 1", "Left hemisphere"):
    chk(rotulo(intacto) is None, f"deja en paz {intacto!r}")

print("\n[contra netplotbrain] los rótulos reales que produce la librería")
d = Path(tempfile.mkdtemp()); forma = (97, 115, 98); paso = 2.0
aff = np.eye(4)
for e in range(3): aff[e, e] = paso; aff[e, 3] = -paso * (forma[e] - 1) / 2
a, b, c = np.meshgrid(*[np.arange(s) for s in forma], indexing='ij')
ctr = [(s - 1) / 2 for s in forma]
m = (((a - ctr[0]) / 30) ** 2 + ((b - ctr[1]) / 40) ** 2 + ((c - ctr[2]) / 28) ** 2) < 1.0
pt = d / 't.nii.gz'
nib.save(nib.Nifti1Image(ndimage.gaussian_filter(m.astype(np.float32), 1.0) * 100, aff), pt)
nodos = pd.DataFrame({"x": [20, -20], "y": [30, 30], "z": [20, 20]})

for vista in ("preset-4", "LSR", "L"):
    fig, _ = netplotbrain.plot(nodes=nodos, template=str(pt), template_style='surface',
                               template_voxelsize=2, view=vista, node_type='circles')
    antes = [ax.get_title() for ax in fig.axes if ax.get_title()]
    traducir(fig)
    despues = [ax.get_title() for ax in fig.axes if ax.get_title()]
    plt.close(fig)
    chk(bool(antes), f"vista {vista!r} rotula sus paneles ({len(antes)})")
    sin_traducir = [t for t in despues if 'hemisphere' in t or t in
                    ("Left", "Right", "Anterior", "Posterior", "Superior", "Inferior")]
    chk(not sin_traducir, f"vista {vista!r} queda sin inglés")
    if sin_traducir:
        print(f"          en inglés todavía: {sin_traducir}")
    print(f"          {antes}\n       -> {despues}")

print("\n" + "=" * 62)
print(f"{len(fallos)} fallos" if fallos else "Los rótulos salen en español.")
sys.exit(1 if fallos else 0)
