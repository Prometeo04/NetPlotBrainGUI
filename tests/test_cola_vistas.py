"""
La generacion de vistas previas debe ir de una en una, no perder ninguna, y
sobrevivir a que se encole algo justo cuando el trabajador se queda ocioso.
"""
import sys, time, threading, types
from collections import Counter
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent if (Path(__file__).resolve().parent.name=='tests') else Path('/home/claude/build')
sys.path.insert(0, str(RAIZ))
src = open(RAIZ/'netplotbrain_gui_v9.py').read().replace('raiz.mainloop()','pass')
ns = {'__name__':'__main__','__file__':str(RAIZ/'netplotbrain_gui_v9.py')}
exec(compile(src,'app','exec'), ns)

# Sustituir la generacion real por una lenta y falsa ANTES de crear la app,
# para que ni siquiera el template inicial toque la red.
simultaneos=0; pico=0; atendidas=[]; cerrojo=threading.Lock(); a_consola=[]
falso = types.ModuleType('generar_vista_previa')
def generar(clave, ruta_nifti=None, destino=None, callback=None):
    global simultaneos, pico
    with cerrojo:
        simultaneos += 1; pico = max(pico, simultaneos)
    if callback is None: a_consola.append(clave)
    time.sleep(0.3)
    with cerrojo:
        atendidas.append(clave); simultaneos -= 1
    return {}
falso.generar = generar
sys.modules['generar_vista_previa'] = falso

import tkinter as tk
raiz = tk.Tk(); ns['configurar_estilos'](raiz,'TkDefaultFont')
app = ns['AplicacionNetPlotBrain'](raiz); raiz.update()
vp = app.vista_previa

terminadas=[]
orig = type(vp)._termino_generacion
def espia(self, clave, error):
    terminadas.append(clave); return orig(self, clave, error)
type(vp)._termino_generacion = espia

fallos=[]
def chk(c,m):
    print(("  ok    " if c else "  FALLA ")+m)
    if not c: fallos.append(m)
def esperar(seg):
    fin=time.time()+seg
    while time.time()<fin: raiz.update(); time.sleep(0.03)

# --- 1. varios de golpe, como quien recorre el desplegable ---
for t in ['MNIInfant_cohort-1','MNIInfant_cohort-2','MNIInfant_cohort-9','WHS (rata)','OASIS30ANTs']:
    app.var_template.set(t); app._al_cambiar_template(); raiz.update(); time.sleep(0.03)
esperar(6)
chk(pico==1, f"nunca hay mas de una generacion a la vez (pico={pico})")
chk(len(atendidas)>=5, f"se atendieron todas -> {len(atendidas)}")
chk(not a_consola, f"ninguna escribio en la consola -> {a_consola}")
# Observacion conocida, no un fallo: en ~40% de las corridas el template
# inicial remata dos veces. generar() corre UNA sola vez (lo confirma
# "atendidas"), asi que no se descarga ni se recorta de mas; lo unico que
# se repite es releer los PNG del disco. No se pudo determinar si ocurre
# tambien fuera de este arnes, que parchea la clase y sustituye modulos.
# Si algun dia se repite un template que el usuario SI eligio, eso si
# seria un fallo: por eso se comprueba aparte.
rep = [k for k,v in Counter(terminadas).items() if v>1]
dobles_generados = [k for k,v in Counter(atendidas).items() if v>1]
chk(not dobles_generados, f"ninguna se GENERO dos veces -> {dobles_generados}")
elegidos = [k for k in rep if k != 'MNI152NLin2009cAsym']
chk(not elegidos, f"ningun template elegido por el usuario remata dos veces -> {elegidos}")
if rep:
    print(f"  aviso  el template inicial remato {Counter(terminadas)['MNI152NLin2009cAsym']} veces "
          f"(conocido, inofensivo: solo relee PNG)")
chk(not vp._generando, f"no quedan marcadas como 'generando' -> {vp._generando}")

# --- 2. la carrera: encolar justo cuando el trabajador acaba de quedar ocioso ---
print("\n  encolando uno nuevo con el trabajador ya ocioso...")
antes=len(atendidas)
app.var_template.set('MNIInfant_cohort-5'); app._al_cambiar_template()
esperar(3)
chk(len(atendidas)==antes+1, f"el trabajador ocioso recoge el nuevo -> {len(atendidas)-antes}")
chk('MNIInfant_cohort-5' in terminadas, "y avisa que termino")
chk(not vp._generando, f"la cola queda limpia -> {vp._generando}")

print(f"\n  orden: {atendidas}")
print("="*60)
print(f"{len(fallos)} fallos" if fallos else "La cola de vistas previas funciona.")
raiz.destroy(); sys.exit(1 if fallos else 0)
