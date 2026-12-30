"""El aviso de RAM no debe contradecirse ni dispararse por centesimas."""
import sys, re
from pathlib import Path
RAIZ=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(RAIZ))
src=open(RAIZ/'netplotbrain_gui_v9.py').read().replace('raiz.mainloop()','pass')
ns={'__name__':'__main__','__file__':str(RAIZ/'netplotbrain_gui_v9.py')}
exec(compile(src,'app','exec'),ns)
R=ns['Recursos']
fallos=[]
def chk(c,m):
    print(("  ok    " if c else "  FALLA ")+m)
    if not c: fallos.append(m)

def diag(libre, total=15.0):
    return {"ram_total":total,"ram_libre":libre,"tipo_gpu":"dedicada","cpu":8}

# El caso de la captura: 2.49 GB libres, parcels + surface + voxel 2 = moderado
mot,_ = R.problemas(diag(2.49), "surface", 2, "L", None, "parcels")
ram = [m for m in mot if "RAM" in m]
chk(not ram, f"con 2.49 GB y umbral 2.5 ya no avisa por centesimas -> {ram}")

# Si de verdad falta memoria, si debe avisar y con numeros coherentes
mot,_ = R.problemas(diag(1.2), "surface", 2, "L", None, "parcels")
ram = [m for m in mot if "RAM" in m]
chk(bool(ram), "con 1.2 GB si avisa")
if ram:
    t = ram[0]; print(f"      «{t}»")
    nums = [float(x) for x in re.findall(r'([\d.]+) GB', t)]
    chk(len(nums)==2 and nums[0] > nums[1],
        f"el numero que pide es mayor que el disponible -> pide {nums[0]}, hay {nums[1]}")
    chk("2.5" in t, "muestra 2.5, no 2 (el bug de :.0f)")

# Caso pesado
mot,_ = R.problemas(diag(3.0), "filled", 2, "preset-4", None, "circles")
ram=[m for m in mot if "RAM" in m]
chk(bool(ram) and "5.0" in ram[0], f"pesado pide 5.0 GB -> {ram[0] if ram else 'sin aviso'}")

# --- el estimador debe contar los paneles ---
print("\n  Paneles:")
E=R.estimar_tarea
casos = [
  ("parcels, 4 vistas  (medido: ~2 min)", ("surface",2,"preset-4",None,"parcels"), "pesado"),
  ("parcels, 1 vista   (medido: ~30 s)",  ("surface",2,"L",None,"parcels"),        "moderado"),
  ("parcels, 6 vistas",                   ("surface",2,"preset-6",None,"parcels"), "pesado"),
  ("circles, 4 vistas  (segundos)",       ("surface",2,"preset-4",None,"circles"), "ligero"),
  ("circles, 1 vista",                    ("surface",2,"L",None,"circles"),        "ligero"),
  ("filled, 1 vista",                     ("filled",3,"L",None,"circles"),         "pesado"),
]
for etq, args, esperado in casos:
    nivel, pts = E(*args)
    chk(nivel==esperado, f"{etq:38s} -> {nivel} ({pts} pts), esperado {esperado}")

print("="*58)
print(f"{len(fallos)} fallos" if fallos else "Estimador y aviso de RAM coherentes.")
sys.exit(1 if fallos else 0)
