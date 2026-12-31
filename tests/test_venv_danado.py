"""
El instalador no da por bueno un .venv roto.

Reproduce lo que le pasó a una instalación real: un intento de recreación que
VS Code interrumpió dejó un .venv que arranca pero con el pip destrozado. El
instalador lo reutilizaba y moría tres pasos después culpando a internet.
"""
import importlib.util, sys, tempfile, shutil, subprocess, os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
fallos = []
def chk(c, m):
    print(("  ok    " if c else "  FALLA ") + m)
    if not c: fallos.append(m)

def cargar_setup(carpeta):
    """Carga setup.py con RAIZ apuntando a una carpeta de usar y tirar."""
    spec = importlib.util.spec_from_file_location("setup_bajo_prueba", RAIZ / "setup.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.RAIZ = carpeta
    mod.VENV = carpeta / ".venv"
    mod.RUTA_LOG = carpeta / "setup.log"
    return mod

tmp = Path(tempfile.mkdtemp())

print("\n[sano] un .venv de verdad se reconoce como sano")
real = tmp / "real"; real.mkdir()
subprocess.run([sys.executable, "-m", "venv", str(real / ".venv")], check=True,
               capture_output=True)
m = cargar_setup(real)
chk(m.venv_esta_sano(), "un .venv recién creado pasa la comprobación")
chk(not m.venv_ve_el_sistema(), "y está aislado del sistema")

print("\n[roto] un .venv con el pip destrozado NO se reutiliza")
roto = tmp / "roto"; roto.mkdir()
shutil.copytree(real / ".venv", roto / ".venv")
m2 = cargar_setup(roto)
# Así quedó el suyo: python arranca, pip no.
for sub in ("lib", "Lib"):
    for pip_dir in (roto / ".venv" / sub).glob("*/site-packages/pip"):
        shutil.rmtree(pip_dir)
chk(not m2.venv_esta_sano(), "el .venv sin pip se detecta como dañado")
chk(m2.python_del_venv().exists(), "aunque su python.exe siga ahí (era la trampa)")

print("\n[borrado] se avisa cuando no se pudo borrar")
chk(m2.borrar_venv() is True, "borra un .venv que nadie está usando")
chk(not (roto / ".venv").exists(), "y la carpeta desaparece")

print("\n[pista] el aviso del antivirus solo sale cuando encaja")
casos = [
    ("Error: [Errno 13] Permission denied: ...python.exe", True,  "permiso denegado"),
    ("The process cannot access the file because it is being used by another process", True, "archivo en uso"),
    ("No module named pip.__main__", False, "pip roto"),
    ("Could not find a version that satisfies the requirement", False, "paquete inexistente"),
]
log = tmp / "log"; log.mkdir()
m3 = cargar_setup(log)
for texto, esperado, etiqueta in casos:
    Path(m3.RUTA_LOG).write_text(texto, encoding="utf-8")
    obtenido = m3.parece_cosa_del_antivirus()
    chk(obtenido is esperado,
        f"{etiqueta:22s} -> {'da la pista' if obtenido else 'se la calla'}")

Path(m3.RUTA_LOG).unlink()
chk(m3.parece_cosa_del_antivirus() is True, "sin log, la da por si acaso")

print("\n" + "=" * 62)
print(f"{len(fallos)} fallos" if fallos else "El instalador detecta un .venv dañado.")
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if fallos else 0)
