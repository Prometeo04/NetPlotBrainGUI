"""
Detectar si falta descargar un template (punto 11).

TemplateFlow deja archivos de 0 bytes como marcador de «aún no bajado», así
que comprobar solo que el archivo exista da siempre un falso positivo. Y la
carpeta no es ~/.cache en todos los sistemas.
"""
import os
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
src = open(RAIZ / 'netplotbrain_gui_v9.py', encoding='utf-8').read().replace('raiz.mainloop()', 'pass')
ns = {'__name__': '__main__', '__file__': str(RAIZ / 'netplotbrain_gui_v9.py')}
exec(compile(src, 'app', 'exec'), ns)
GT = ns['GestorTemplates']; falta = ns['template_por_descargar']

fallos = []
def chk(c, m):
    print(("  ok    " if c else "  FALLA ") + m)
    if not c: fallos.append(m)

print("\n[carpeta] se le pregunta a templateflow, no se supone ~/.cache")
carpeta = GT.carpeta()
try:
    from templateflow import conf
    chk(str(carpeta) == str(Path(conf.TF_HOME)),
        f"coincide con TF_HOME -> {carpeta}")
except ImportError:
    chk(True, "templateflow no instalado; se usa la ruta de reserva")

print("\n[stubs] los archivos de 0 bytes no cuentan como descargados")
import tempfile
falsa = Path(tempfile.mkdtemp())
(falsa / "tpl-FALSO").mkdir()
vacio = falsa / "tpl-FALSO" / "tpl-FALSO_T1w.nii.gz"
vacio.write_bytes(b"")
orig = GT.carpeta
GT.carpeta = staticmethod(lambda: falsa)
chk(GT.descargado("FALSO") is False, "con solo un archivo de 0 bytes -> NO descargado")
vacio.write_bytes(b"x" * 500)
chk(GT.descargado("FALSO") is True, "con contenido real -> SI descargado")
chk(GT.descargado("NO_EXISTE") is False, "un template inexistente -> NO descargado")
GT.carpeta = orig

print("\n[archivo exacto] mira el que netplotbrain va a pedir")
# MNI152NLin2009cAsym: netplotbrain pide probseg res-1 desc-brain
r = falta("MNI152NLin2009cAsym")
chk(isinstance(r, bool), f"devuelve un booleano para un template real -> {r}")
chk(falta("") is False, "cadena vacia -> False")
chk(falta("NoExisteEsteTemplate") is False, "template desconocido -> False, sin reventar")
chk(falta(None) is False, "None -> False")

print("\n" + "=" * 60)
print(f"{len(fallos)} fallos" if fallos else "La deteccion de descarga funciona.")
sys.exit(1 if fallos else 0)
