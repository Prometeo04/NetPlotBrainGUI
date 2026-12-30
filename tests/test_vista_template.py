"""
Arranca la aplicación de verdad y comprueba que al cambiar de template cambien
los cortes de fondo de la vista previa.
"""
import sys, time
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

src = open(RAIZ/'netplotbrain_gui_v9.py').read().replace('raiz.mainloop()', 'pass')
ns = {'__name__': '__main__', '__file__': str(RAIZ/'netplotbrain_gui_v9.py')}
exec(compile(src, 'app', 'exec'), ns)

import tkinter as tk
raiz = tk.Tk()
ns['configurar_estilos'](raiz, 'TkDefaultFont')
app = ns['AplicacionNetPlotBrain'](raiz)
raiz.update()

vp = app.vista_previa
fallos = []
def chk(c, m):
    print(("  ok    " if c else "  FALLA ") + m)
    if not c: fallos.append(m)

def bombear(seg=0.4):
    fin = time.time()+seg
    while time.time() < fin:
        raiz.update(); time.sleep(0.02)

# 1. Al abrir, carga el template por omision
chk(vp.clave_template == 'MNI152NLin2009cAsym', f'al abrir usa MNI152NLin2009cAsym -> {vp.clave_template}')
chk(vp.fondo is not None, 'al abrir ya tiene cortes reales')
ancho_mni = vp.fondo['Coronal']['h_max'] - vp.fondo['Coronal']['h_min']

# 2. Cambiar a un cohorte infantil cambia el fondo
app.var_template.set('MNIInfant_cohort-3')
app._al_cambiar_template(); bombear()
chk(vp.clave_template == 'MNIInfant_cohort-3', f'cambia a MNIInfant_cohort-3 -> {vp.clave_template}')
chk(vp.fondo is not None, 'carga los cortes del cohorte infantil')
if vp.fondo:
    sag = vp.fondo['Sagital']
    chk(abs((sag['h_max']-sag['h_min']) - 228.0) < 1.0,
        f"usa los limites del infantil (ancho y = {sag['h_max']-sag['h_min']:.1f}, esperado 228.0)")

# 3. Cambiar a la rata: limites completamente distintos
app.var_template.set('WHS (rata)')
app._al_cambiar_template(); bombear()
chk(vp.clave_template == 'WHS', f'cambia a WHS -> {vp.clave_template}')
if vp.fondo:
    ancho = vp.fondo['Coronal']['h_max'] - vp.fondo['Coronal']['h_min']
    chk(ancho < 25, f'la rata usa su propia escala (ancho x = {ancho:.1f} mm, no {ancho_mni:.0f})')

# 4. Un template sin cortes generados no rompe nada (intenta generar y cae al esquema)
app.var_template.set('OASIS30ANTs')
app._al_cambiar_template(); bombear(0.6)
chk(vp.clave_template == 'OASIS30ANTs', 'cambia a OASIS30ANTs sin romperse')
chk(vp.fondo is None or isinstance(vp.fondo, dict), 'sin cortes cae al esquema sin lanzar')
chk('OASIS30ANTs' in vp._generando or 'OASIS30ANTs' in vp._sin_fondo,
    'lanza la generacion en segundo plano o la marca como fallida')

# 5. La ventana sigue respondiendo mientras genera
try:
    raiz.update(); chk(True, 'la ventana sigue respondiendo durante la generacion')
except Exception as e:
    chk(False, f'la ventana se rompio: {e}')

# 6. Volver a MNI usa la cache, sin regenerar
app.var_template.set('MNI152NLin2009cAsym')
app._al_cambiar_template(); bombear(0.2)
chk(vp.fondo is not None and 'MNI152NLin2009cAsym' in vp.fondos, 'al volver reutiliza la cache')

# 7. El cohorte 0 ya no se ofrece
items = app._lista_templates()
chk('MNIInfant_cohort-0' not in items, 'ya no ofrece el cohorte 0 inexistente')
chk('MNIInfant_cohort-11' in items, 'sigue ofreciendo el cohorte 11')

# 8. El pie de texto dice que template se esta viendo
pie = vp.etq_pie.cget('text')
chk('MNI152NLin2009cAsym' in pie, f'el pie nombra el template -> "{pie[:60]}"')

print("\n"+"="*60)
print(f"{len(fallos)} fallos" if fallos else "Todas las pruebas de la vista previa pasaron.")
raiz.destroy()
sys.exit(1 if fallos else 0)
