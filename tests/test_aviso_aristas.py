"""El aviso de aristas-con-atlas debe salir solo cuando toca."""
import sys, time
from pathlib import Path
RAIZ=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(RAIZ))
src=open(RAIZ/'netplotbrain_gui_v9.py',encoding='utf-8').read().replace('raiz.mainloop()','pass')
ns={'__name__':'__main__','__file__':str(RAIZ/'netplotbrain_gui_v9.py')}
exec(compile(src,'app','exec'),ns)
import tkinter as tk
raiz=tk.Tk(); ns['configurar_estilos'](raiz,'TkDefaultFont')
app=ns['AplicacionNetPlotBrain'](raiz); raiz.update()
fallos=[]
def chk(c,m):
    print(("  ok    " if c else "  FALLA ")+m)
    if not c: fallos.append(m)

preguntas=[]
ns['messagebox'].askyesno=lambda t,m: (preguntas.append(t), True)[1]
ns['messagebox'].showerror=lambda t,m: None

def probar(modo_nodos, modo_aristas, etq):
    preguntas.clear()
    app.modo_nodos.set(modo_nodos); app.modo_aristas.set(modo_aristas)
    if modo_nodos=="atlas": app.var_atlas.set(list(ns['ATLAS_TEMPLATEFLOW'])[0])
    if modo_nodos=="nifti": app.ruta_nodos_nifti="/tmp/falso.nii.gz"
    app.var_tipo_nodo.set("circles")
    app.construir_argumentos()
    return len([p for p in preguntas if "aristas no corresponden" in p.lower()])

chk(probar("atlas","tabla","")==1, "atlas + aristas de tabla -> avisa")
chk(probar("nifti","tabla","")==1, "NIfTI + aristas de tabla -> avisa")
chk(probar("tabla","tabla","")==0, "tabla + tabla -> NO avisa (es lo normal)")
app.matriz_activa=None
chk(probar("atlas","matriz","")==0, "atlas + matriz -> NO avisa (es lo correcto)")
# sin aristas en la tabla tampoco debe molestar
app.editor_aristas.limpiar()
chk(probar("atlas","tabla","")==0, "atlas + tabla VACIA -> NO avisa")
print("="*58)
print(f"{len(fallos)} fallos" if fallos else "El aviso de aristas sale solo cuando toca.")
raiz.destroy(); sys.exit(1 if fallos else 0)
