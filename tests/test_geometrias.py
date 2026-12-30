"""
Comprueba que los cortes salgan con límites sensatos para la geometría REAL de
cada template, usando los zooms y el origen que publica TemplateFlow. Importa
sobre todo WHS: es un cerebro de rata a 0.1 mm, con un campo de visión
diminuto, donde un error de escala no se notaría en el MNI.
"""
import json, sys, tempfile
from pathlib import Path
import numpy as np, nibabel as nib
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import generar_vista_previa as gvp
from templateflow import conf

fallos = []
def chk(c, m):
    print(("  ok    " if c else "  FALLA ") + m)
    if not c: fallos.append(m)

def geom(template):
    d = Path(conf.TF_HOME)/f'tpl-{template}'/'template_description.json'
    j = json.loads(d.read_text())
    return j.get('res') or j.get('resolution') or {}

# (template, res, forma tipica del volumen a esa resolucion)
CASOS = [
    ('MNI152NLin2009cAsym','02',(97,115,98)),
    ('MNI152NLin6Asym','02',(91,109,91)),
    ('OASIS30ANTs','01',(176,208,176)),
    ('MNIInfant','2',(97,114,96)),
    ('WHS','2',(192,512,192)),
]

for template,res,forma in CASOS:
    g = geom(template)
    if res not in g:
        chk(False, f'{template}: no existe res-{res} en template_description'); continue
    zooms = g[res]['zooms']; origen = g[res]['origin']
    aff = np.eye(4)
    for e in range(3):
        aff[e,e] = zooms[e]; aff[e,3] = origen[e]
    # elipsoide dentro del volumen
    a,b,c = np.meshgrid(*[np.arange(s) for s in forma], indexing='ij')
    ctr = [(s-1)/2 for s in forma]
    vol = ((((a-ctr[0])/(forma[0]*0.42))**2 + ((b-ctr[1])/(forma[1]*0.42))**2 +
            ((c-ctr[2])/(forma[2]*0.42))**2) < 1.0).astype(np.float32)
    tmp = Path(tempfile.mkdtemp())
    ruta = tmp/'v.nii.gz'
    nib.save(nib.Nifti1Image(vol, aff), ruta)

    dest = tmp/'assets'
    meta = gvp.generar(template, ruta_nifti=str(ruta), destino=dest)

    # El ancho en mm debe coincidir con forma*zoom (mas medio voxel por lado)
    esperado_x = forma[0]*abs(zooms[0])
    m = meta['Coronal']
    ancho = m['h_max'] - m['h_min']
    chk(abs(ancho-esperado_x) < 0.01,
        f'{template:22s} ancho x = {ancho:8.2f} mm (esperado {esperado_x:8.2f})')
    # Las 3 imagenes deben existir y no estar vacias
    ok_img = all((dest/gvp.NOMBRE_ARCHIVO[n]).stat().st_size > 100 for n in gvp.NOMBRE_ARCHIVO)
    chk(ok_img, f'{template:22s} las 3 imagenes se escribieron')
    # Los limites deben estar ordenados
    ordenados = all(meta[n]['h_min'] < meta[n]['h_max'] and meta[n]['v_min'] < meta[n]['v_max']
                    for n in ('Sagital','Coronal','Transversal'))
    chk(ordenados, f'{template:22s} limites min<max en los 3 cortes')

print("\n"+"="*62)
print(f"{len(fallos)} fallos" if fallos else "Todas las geometrias reales pasaron.")
sys.exit(1 if fallos else 0)
