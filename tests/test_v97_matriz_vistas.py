"""Prueba los cambios de la v9.7 con la aplicacion corriendo."""
import sys, time, tempfile, traceback
from pathlib import Path
import numpy as np
RAIZ = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(RAIZ))
src = open(RAIZ/'netplotbrain_gui_v9.py').read().replace('raiz.mainloop()','pass')
ns = {'__name__':'__main__','__file__':str(RAIZ/'netplotbrain_gui_v9.py')}
exec(compile(src,'app','exec'), ns)
import tkinter as tk
raiz = tk.Tk(); ns['configurar_estilos'](raiz,'TkDefaultFont')
app = ns['AplicacionNetPlotBrain'](raiz); raiz.update()

errs=[]; raiz.report_callback_exception = lambda t,v,tb: errs.append(''.join(traceback.format_exception(t,v,tb)))
fallos=[]
def chk(c,m):
    print(("  ok    " if c else "  FALLA ")+m)
    if not c: fallos.append(m)
def bombear(s=0.3):
    f=time.time()+s
    while time.time()<f: raiz.update(); time.sleep(0.02)

# ---------- punto 8: vistas con nombre completo ----------
print("\n[8] Vistas")
vistas = ns['VISTAS']
chk(all(len(v)>3 for v in vistas), f"ninguna vista es una inicial suelta -> {vistas[:3]}")
chk(any('Sagital' in v for v in vistas) and any('Coronal' in v for v in vistas)
    and any('Transversal' in v for v in vistas), "estan Sagital, Coronal y Transversal")
app.var_vista.set('Sagital izquierdo')
chk(app._codigo_vista()=='L', f"'Sagital izquierdo' -> codigo '{app._codigo_vista()}'")
app.var_vista.set('Giro de 360°')
chk(app._codigo_vista()=='360', f"'Giro de 360' -> '{app._codigo_vista()}'")
app.var_vista.set('Cuatro vistas')
chk(app._codigo_vista()=='preset-4', f"'Cuatro vistas' -> '{app._codigo_vista()}'")

# ---------- puntos 3, 6, 7: matriz ----------
print("\n[3,6,7] Matriz de adyacencia")
chk(app.matriz_activa is None, "al abrir no hay matriz")
chk(app.btn_quitar_matriz.instate(['disabled']), "el boton Quitar empieza deshabilitado")
chk('Ninguna' in app.etq_matriz.cget('text'), "el recuadro dice 'Ninguna'")

d = Path(tempfile.mkdtemp())
m1 = d/'primera.csv'; np.savetxt(m1, (np.random.default_rng(0).random((6,6))>0.6).astype(float), delimiter=',')
m2 = d/'segunda.csv'; np.savetxt(m2, (np.random.default_rng(1).random((6,6))>0.3).astype(float), delimiter=',')

ns['filedialog'].askopenfilename = lambda **k: str(m1)
app._elegir_matriz(); bombear()
chk(app.matriz_activa is not None, "carga la matriz en memoria, no solo la ruta")
chk('primera.csv' in app.etq_matriz.cget('text'), f"el recuadro nombra el archivo -> {app.etq_matriz.cget('text')}")
chk(app.modo_aristas.get()=='matriz', "cambia la fuente de aristas a matriz")
chk(app.btn_quitar_matriz.instate(['!disabled']), "habilita el boton Quitar")
chk('6×6' in app.etq_estado_matriz.cget('text'), f"muestra el tamano -> {app.etq_estado_matriz.cget('text')[:40]}")
chk('matriz' in app.var_fuente.get(), f"la linea de fuente activa se actualizo -> {app.var_fuente.get()[:60]}")
est1 = app.var_estado.get()
chk('cargada' in est1.lower(), f"avisa en la barra de estado -> {est1[:60]}")

# cargar otra la sustituye
ns['filedialog'].askopenfilename = lambda **k: str(m2)
app._elegir_matriz(); bombear()
chk('segunda.csv' in app.etq_matriz.cget('text'), "cargar otra sustituye a la anterior")
chk('primera.csv' in app.var_estado.get() and 'segunda.csv' in app.var_estado.get(),
    f"dice cual sustituyo a cual -> {app.var_estado.get()[:70]}")

# quitar
app.btn_quitar_matriz.invoke(); bombear()   # pulsarlo de verdad, no llamar al metodo
chk(app.matriz_activa is None, "Quitar deja la matriz en None")
chk(app.modo_aristas.get()=='tabla', "al quitar vuelve a la tabla de aristas")
chk(app.btn_quitar_matriz.instate(['disabled']), "el boton se deshabilita otra vez")
chk('Ninguna' in app.etq_matriz.cget('text'), "el recuadro vuelve a 'Ninguna'")

# ---------- punto 10: atlas y parcels ----------
print("\n[10] Parcels")
atlas = ns['ATLAS_TEMPLATEFLOW']
chk(all(v['resolution']==2 for v in atlas.values()), 
    f"los atlas se piden a 2 mm -> {[v['resolution'] for v in atlas.values()]}")

print(f"\n  errores no capturados: {len(errs)}")
if errs: print(errs[0][-500:])
print("="*58)
print(f"{len(fallos)} fallos" if fallos else "Todas las pruebas de la v9.7 pasaron.")
raiz.destroy(); sys.exit(1 if fallos or errs else 0)
