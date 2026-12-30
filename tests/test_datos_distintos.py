"""Comprueba que cada template cargue datos de imagen REALMENTE distintos."""
import sys, time, hashlib
from pathlib import Path
RAIZ=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(RAIZ))
src=open(RAIZ/'netplotbrain_gui_v9.py').read().replace('raiz.mainloop()','pass')
ns={'__name__':'__main__','__file__':str(RAIZ/'netplotbrain_gui_v9.py')}
exec(compile(src,'app','exec'),ns)
import tkinter as tk
raiz=tk.Tk(); ns['configurar_estilos'](raiz,'TkDefaultFont')
app=ns['AplicacionNetPlotBrain'](raiz); raiz.update()
def bombear(s=0.5):
    f=time.time()+s
    while time.time()<f: raiz.update(); time.sleep(0.02)
vp=app.vista_previa
fallos=[]
def chk(c,m):
    print(("  ok    " if c else "  FALLA ")+m); 
    if not c: fallos.append(m)

visto={}
for tpl,clave in [('MNI152NLin2009cAsym','MNI152NLin2009cAsym'),
                  ('MNIInfant_cohort-3','MNIInfant_cohort-3'),
                  ('WHS (rata)','WHS')]:
    app.var_template.set(tpl); app._al_cambiar_template(); bombear()
    img = vp.fondo['Sagital']['imagen']
    h = hashlib.sha256(img.tobytes()).hexdigest()[:12]
    lim = vp.fondo['Sagital']
    visto[clave]=(h,img.size,(lim['h_min'],lim['h_max']))
    print(f"  {clave:22s} imagen={img.size}  hash={h}  h=[{lim['h_min']:8.2f},{lim['h_max']:8.2f}]")

hashes=[v[0] for v in visto.values()]
chk(len(set(hashes))==len(hashes), 'cada template carga pixeles distintos')
tam=[v[1] for v in visto.values()]
chk(len(set(tam))==len(tam), 'cada template tiene su propio tamano de imagen')
lims=[v[2] for v in visto.values()]
chk(len(set(lims))==len(lims), 'cada template tiene sus propios limites en mm')
chk(visto['WHS'][2][1]-visto['WHS'][2][0] < 60, 'la rata usa una escala mucho menor')

print("\n"+"="*58)
print(f"{len(fallos)} fallos" if fallos else "Cada template dibuja sus propios datos.")
raiz.destroy(); sys.exit(1 if fallos else 0)
