"""
El instalador crea el acceso directo también en el menú Inicio.

Sin él, quien no tenga el escritorio a la vista (ventanas maximizadas, un
segundo monitor, un escritorio lleno) no tiene forma de abrir la aplicación
con el ratón. En el menú Inicio además la encuentra la búsqueda de Windows.
"""
import ast, os, sys, tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
src = open(RAIZ / 'setup.py', encoding='utf-8').read()
lineas = src.splitlines()
arbol = ast.parse(src)

def traer(nombre):
    fn = next(n for n in arbol.body if isinstance(n, ast.FunctionDef) and n.name == nombre)
    ns = {'os': os, 'Path': Path}
    exec("\n".join(lineas[fn.lineno - 1:fn.end_lineno]), ns)
    return ns[nombre]

menu_inicio_windows = traer('menu_inicio_windows')

fallos = []
def chk(c, m):
    print(("  ok    " if c else "  FALLA ") + m)
    if not c: fallos.append(m)

base = Path(tempfile.mkdtemp())
guardado = dict(os.environ)
def escenario(**env):
    os.environ.clear(); os.environ.update(guardado)
    os.environ.pop("APPDATA", None)
    os.environ.update({k: str(v) for k, v in env.items()})

print("\n[menú Inicio] se encuentra la carpeta del usuario")
appdata = base / "appdata"
programas = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs"
programas.mkdir(parents=True)
escenario(APPDATA=appdata)
r = menu_inicio_windows()
chk(r == str(programas), f"desde APPDATA -> {r}")

print("\n[menú Inicio] no inventa una carpeta que no existe")
escenario(APPDATA=base / "no_existe")
chk(menu_inicio_windows() is None, "con un APPDATA inválido devuelve None")
escenario()
chk(menu_inicio_windows() is None, "sin APPDATA devuelve None")

print("\n[acceso directo] el código contempla los dos sitios")
fn = next(n for n in arbol.body if isinstance(n, ast.FunctionDef)
          and n.name == 'crear_acceso_directo')
cuerpo = "\n".join(lineas[fn.lineno - 1:fn.end_lineno])
chk("escritorio_windows()" in cuerpo, "sigue creándolo en el escritorio")
chk("menu_inicio_windows()" in cuerpo, "y ahora también en el menú Inicio")
chk(cuerpo.count("escribir_atajo(") == 1 and "for etiqueta, carpeta in sitios" in cuerpo,
    "con un solo camino para crearlos, no dos copias del mismo código")

print("\n[acceso directo] que falle uno no cancela el otro")
# Ningún 'return' ni 'break' dentro del bucle: un sitio que falle se salta.
bucle = cuerpo[cuerpo.index("for etiqueta, carpeta in sitios"):cuerpo.index("if creados:")]
chk("return" not in bucle and "break" not in bucle,
    "el bucle no corta cuando un sitio falla")
chk("if creados:" in cuerpo,
    "y solo avisa de fallo si no se creó ninguno")

print("\n" + "=" * 62)
print(f"{len(fallos)} fallos" if fallos else "El acceso directo va al escritorio y al menú Inicio.")
os.environ.clear(); os.environ.update(guardado)
sys.exit(1 if fallos else 0)
