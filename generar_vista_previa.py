#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Genera las imágenes de fondo de la vista previa esquemática
===========================================================

Descarga el volumen más ligero disponible de un template y guarda tres cortes
en `assets/<clave>/`, junto con un `preview_meta.json` que dice qué rango de
milímetros cubre cada imagen. La aplicación los usa como fondo para que, al
escribir coordenadas, se vean sobre el cerebro del template elegido y no sobre
un dibujo aproximado.

Si algo falla, la aplicación sigue funcionando con su dibujo esquemático: este
script es una mejora opcional, nunca un requisito.

Uso:
    python generar_vista_previa.py                      # el template por omisión
    python generar_vista_previa.py MNI152NLin6Asym      # uno concreto
    python generar_vista_previa.py MNIInfant_cohort-6   # con cohorte
    python generar_vista_previa.py WHS
    python generar_vista_previa.py --todos              # todos los de la app
    python generar_vista_previa.py --nifti ruta.nii.gz --clave mi_template

Convenio de ejes (el mismo que usa la aplicación):

    Sagital      horizontal = y (post -> ant)    vertical = z (inf -> sup)
    Coronal      horizontal = x (izq -> der)     vertical = z (inf -> sup)
    Transversal  horizontal = x (izq -> der)     vertical = y (post -> ant)

En las tres imágenes la fila 0 es el valor vertical MÁXIMO y la columna 0 es
el valor horizontal MÍNIMO, que es como la aplicación las dibuja.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parent
ASSETS = RAIZ / "assets"

POR_OMISION = "MNI152NLin2009cAsym"

# Sube cuando cambia el aspecto de las imágenes, para que las ya generadas con
# el formato anterior se vuelvan a crear en vez de reutilizarse. La 1 eran
# cortes por la mitad (anatomía interna, fondo negro); la 2 es la proyección
# de la superficie, que se parece al render.
FORMATO = 2

# Los mismos que ofrece la aplicación. Los cohortes infantiles van del 1 al 11:
# TemplateFlow no publica un cohorte 0.
COHORTES_INFANTILES = list(range(1, 12))


def claves_de_la_app():
    claves = ["MNI152NLin2009cAsym", "MNI152NLin6Asym", "OASIS30ANTs"]
    claves += [f"MNIInfant_cohort-{i}" for i in COHORTES_INFANTILES]
    claves += ["WHS"]
    return claves


# Cada corte: (nombre, eje que se fija, eje horizontal, eje vertical)
# Los ejes se nombran por su índice en el volumen ya reorientado a RAS:
#   0 -> x (derecha),  1 -> y (anterior),  2 -> z (superior)
CORTES = [
    ("Sagital", 0, 1, 2),
    ("Coronal", 1, 0, 2),
    ("Transversal", 2, 0, 1),
]

NOMBRE_ARCHIVO = {
    "Sagital": "preview_sagital.png",
    "Coronal": "preview_coronal.png",
    "Transversal": "preview_transversal.png",
}


# ──────────────────────────────────────────────────────────────────────
# Elegir qué archivo bajar
# ──────────────────────────────────────────────────────────────────────
def partir_clave(clave):
    """'MNIInfant_cohort-6' -> ('MNIInfant', 6).  'WHS' -> ('WHS', None)."""
    m = re.match(r"^(.*?)_cohort-(\d+)$", clave)
    if m:
        return m.group(1), int(m.group(2))
    return clave, None


def milimetros_por_resolucion(template):
    """
    {'02': 2.0, '01': 1.0, ...} leyendo template_description.json.

    Es necesario mirar los milímetros reales porque el número de `res` es un
    índice arbitrario, no una medida: en MNI152NLin6Asym, por ejemplo, res-02
    son 2 mm pero res-05 son 0.8 mm. Ordenar por el número daría justo el
    archivo más pesado.
    """
    try:
        from templateflow import conf
        desc = Path(conf.TF_HOME) / f"tpl-{template}" / "template_description.json"
        datos = json.loads(desc.read_text(encoding="utf-8"))
    except Exception:
        return {}
    bloque = datos.get("res") or datos.get("resolution") or {}
    salida = {}
    for clave, valor in bloque.items():
        zooms = valor.get("zooms") if isinstance(valor, dict) else None
        if zooms:
            try:
                salida[str(clave)] = float(max(zooms))
            except (TypeError, ValueError):
                pass
    return salida


def _resoluciones_disponibles(lay, template, cohort, **filtros):
    """Valores de `res` que existen para esa combinación de entidades."""
    kw = dict(template=template, extension=".nii.gz", return_type="file", **filtros)
    if cohort is not None:
        kw["cohort"] = cohort
    try:
        archivos = lay.get(**kw)
    except Exception:
        return []
    salida = []
    for f in archivos:
        nombre = Path(f).name
        # Los archivos de atlas o de una etiqueta suelta no son el volumen base
        if "atlas-" in nombre or "label-" in nombre:
            continue
        m = re.search(r"_res-([0-9A-Za-z]+)_", nombre)
        if m:
            salida.append(m.group(1))
    return sorted(set(salida))


def _mas_gruesa(resoluciones, mm_por_res):
    """La resolución con el vóxel más grande (archivo más ligero)."""
    if not resoluciones:
        return None
    conocidas = [r for r in resoluciones if r in mm_por_res]
    if conocidas:
        return max(conocidas, key=lambda r: mm_por_res[r])
    # Sin template_description.json, el índice más alto suele ser el más grueso
    return max(resoluciones, key=lambda r: int(re.sub(r"\D", "", r) or 0))


def elegir_volumen(clave):
    """
    Decide qué archivo(s) representan mejor a este template, en el formato más
    ligero que exista.

    Devuelve (ruta_volumen, ruta_mascara_o_None, descripcion).

    Hace falta una cadena de respaldo porque los templates no publican lo
    mismo: MNIInfant no tiene un T1w ya recortado al cerebro (hay que
    aplicarle su máscara) y WHS, que es de rata, no tiene T1w en absoluto.
    """
    import templateflow.api as tf
    from templateflow import conf

    template, cohort = partir_clave(clave)
    lay = conf.TF_LAYOUT
    mm = milimetros_por_resolucion(template)

    def traer(res=None, **filtros):
        kw = dict(template=template, extension=".nii.gz", **filtros)
        if cohort is not None:
            kw["cohort"] = cohort
        if res is not None:
            kw["resolution"] = res
        r = tf.get(**kw, raise_empty=False)
        if isinstance(r, list):
            r = [x for x in r if "atlas-" not in Path(x).name and "label-" not in Path(x).name]
            r = r[0] if r else None
        return str(r) if r else None

    # 1. T1w ya recortado al cerebro: lo ideal
    res = _mas_gruesa(_resoluciones_disponibles(lay, template, cohort, suffix="T1w", desc="brain"), mm)
    if res:
        ruta = traer(res=res, suffix="T1w", desc="brain")
        if ruta:
            return ruta, None, f"T1w desc-brain res-{res} ({mm.get(res, '?')} mm)"

    # 2. T1w de cabeza entera + su máscara de cerebro: se recorta aquí
    res = _mas_gruesa(_resoluciones_disponibles(lay, template, cohort, suffix="T1w"), mm)
    if res:
        ruta = traer(res=res, suffix="T1w")
        if ruta:
            res_m = _mas_gruesa(
                _resoluciones_disponibles(lay, template, cohort, suffix="mask", desc="brain"), mm)
            mascara = traer(res=res_m, suffix="mask", desc="brain") if res_m else None
            etiqueta = f"T1w res-{res} ({mm.get(res, '?')} mm)"
            return ruta, mascara, etiqueta + (" recortado con su máscara" if mascara else " (cabeza entera)")

    # 3. Mapa de probabilidad del cerebro (lo que tiene WHS, de rata)
    res = _mas_gruesa(_resoluciones_disponibles(lay, template, cohort, suffix="probseg", desc="brain"), mm)
    if res:
        ruta = traer(res=res, suffix="probseg", desc="brain")
        if ruta:
            return ruta, None, f"probseg desc-brain res-{res} ({mm.get(res, '?')} mm)"

    # 4. Solo la máscara: se ve la silueta, que es mejor que un dibujo inventado
    res = _mas_gruesa(_resoluciones_disponibles(lay, template, cohort, suffix="mask", desc="brain"), mm)
    if res:
        ruta = traer(res=res, suffix="mask", desc="brain")
        if ruta:
            return ruta, None, f"máscara desc-brain res-{res} ({mm.get(res, '?')} mm)"

    raise RuntimeError(f"{clave}: TemplateFlow no publica ningún volumen que sirva de fondo.")


# ──────────────────────────────────────────────────────────────────────
# Cortes
# ──────────────────────────────────────────────────────────────────────
def cargar_volumen(ruta, ruta_mascara=None):
    """
    Carga el NIfTI y lo reorienta a RAS.

    `as_closest_canonical` es la parte importante: distintos archivos guardan
    los ejes en distinto orden (LAS, RPI, etc.). Sin reorientar, los cortes
    saldrían espejeados o rotados según el archivo. Después de esto, el eje 0
    siempre crece hacia la derecha, el 1 hacia adelante y el 2 hacia arriba.
    """
    import nibabel as nib

    img = nib.as_closest_canonical(nib.load(ruta))
    datos = np.asarray(img.dataobj, dtype=np.float32)

    if ruta_mascara:
        try:
            m = nib.as_closest_canonical(nib.load(ruta_mascara))
            mascara = np.asarray(m.dataobj, dtype=np.float32)
            if mascara.shape == datos.shape:
                datos = datos * (mascara > 0)
        except Exception:
            pass  # sin máscara se ve la cabeza entera, que sigue sirviendo

    return datos, img.affine


def bordes_mm(affine, forma, eje):
    """
    Rango en milímetros que cubre un eje del volumen, de borde a borde.

    El affine da el centro de cada vóxel, así que se añade medio vóxel a cada
    extremo: la imagen que se genera cubre el volumen completo, no solo la
    línea que une los centros de los vóxeles de los extremos.
    """
    paso = affine[eje, eje]
    origen = affine[eje, 3]
    primero = origen
    ultimo = origen + paso * (forma[eje] - 1)
    bajo, alto = min(primero, ultimo), max(primero, ultimo)
    medio = abs(paso) / 2.0
    return bajo - medio, alto + medio


def proyectar(datos, eje_fijo, eje_h, eje_v):
    """
    Proyecta el volumen a lo largo del eje de visión, en vez de rebanarlo.

    Un corte por la mitad enseña la anatomía interna (cuerpo calloso,
    ventrículos), que no se parece en nada al render: netplotbrain dibuja la
    superficie exterior del cerebro, translúcida. Proyectar da justo eso —
    la silueta que se ve desde esa dirección— y el valor de cada píxel es
    cuánto cerebro hay a lo largo de ese rayo, que es lo que produce el
    degradado de una superficie semitransparente.
    """
    # Máscara del cerebro. Los volúmenes desc-brain ya vienen recortados, así
    # que basta con separar del fondo; el umbral relativo también sirve para
    # un probseg (0 a 1) o para un T1w crudo.
    finitos = datos[np.isfinite(datos)]
    if finitos.size == 0:
        mascara = np.zeros(datos.shape, dtype=bool)
    else:
        alto = float(np.percentile(finitos, 99))
        mascara = datos > (alto * 0.08 if alto > 0 else 0)

    grosor = mascara.mean(axis=eje_fijo)

    # Tras promediar, los dos ejes que quedan conservan su orden relativo.
    ejes_restantes = [e for e in (0, 1, 2) if e != eje_fijo]
    pos_h = ejes_restantes.index(eje_h)
    pos_v = ejes_restantes.index(eje_v)
    grosor = np.transpose(grosor, (pos_v, pos_h))
    # La fila 0 debe ser el valor vertical máximo, y en el volumen el índice
    # crece hacia el valor positivo, así que se invierte.
    return np.flipud(grosor)


def a_imagen(grosor):
    """
    Pasa el mapa de grosor a una imagen que imite el render.

    netplotbrain dibuja el cerebro en gris claro sobre fondo blanco, así que
    aquí el fondo es blanco y el cerebro gris: cuanto más grueso, más oscuro.
    Al revés que un corte de resonancia, donde el fondo es negro.
    """
    from PIL import Image

    v = grosor.astype(np.float32)
    alto = float(v.max())
    if alto > 0:
        v = v / alto

    # El render pinta la superficie casi plana y muy clara, con un borde
    # nítido. Un degradado suave del grosor se vería como una nube y no se
    # parecería: por eso el relleno arranca ya en un 35% de intensidad en
    # cuanto hay algo de cerebro, y sube poco con el grosor.
    hay = v > 0.02
    relleno = np.where(hay, 0.35 + 0.65 * v, 0.0)
    gris = 255.0 - relleno * 72.0   # fondo blanco; lo más grueso ~183

    return Image.fromarray(gris.astype(np.uint8), mode="L")


def generar(clave=POR_OMISION, ruta_nifti=None, destino=None, callback=None):
    """
    Genera los tres cortes de `clave` en `assets/<clave>/`.

    Devuelve el diccionario de metadatos. Si se pasa `ruta_nifti`, usa ese
    archivo en lugar de buscar en TemplateFlow (sirve para el NIfTI propio
    del usuario).
    """
    carpeta = Path(destino) if destino else (ASSETS / clave)
    carpeta.mkdir(parents=True, exist_ok=True)

    if ruta_nifti:
        volumen, mascara, etiqueta = str(ruta_nifti), None, Path(ruta_nifti).name
    else:
        if callback:
            callback(f"Buscando el volumen más ligero de {clave}…")
        volumen, mascara, etiqueta = elegir_volumen(clave)

    if callback:
        callback(f"{clave}: {etiqueta}")
    else:
        print(f"{clave}: {etiqueta}")
        print(f"  {volumen}")

    datos, affine = cargar_volumen(volumen, mascara)

    meta = {"_formato": FORMATO, "_template": clave, "_origen": etiqueta}
    for nombre, eje_fijo, eje_h, eje_v in CORTES:
        proy = proyectar(datos, eje_fijo, eje_h, eje_v)
        imagen = a_imagen(proy)
        imagen.save(carpeta / NOMBRE_ARCHIVO[nombre], optimize=True)

        h_min, h_max = bordes_mm(affine, datos.shape, eje_h)
        v_min, v_max = bordes_mm(affine, datos.shape, eje_v)
        # Las claves van capitalizadas porque así las busca la aplicación.
        meta[nombre] = {
            "h_min": round(float(h_min), 2),
            "h_max": round(float(h_max), 2),
            "v_min": round(float(v_min), 2),
            "v_max": round(float(v_max), 2),
        }
        if not callback:
            print(f"  {nombre:12s} {imagen.size[0]:3d}x{imagen.size[1]:3d} px   "
                  f"h [{h_min:8.2f}, {h_max:8.2f}]   v [{v_min:8.2f}, {v_max:8.2f}]")

    (carpeta / "preview_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta


def main():
    p = argparse.ArgumentParser(description="Genera los cortes de fondo de la vista previa.")
    p.add_argument("clave", nargs="?", default=POR_OMISION,
                   help="Template, p. ej. MNI152NLin6Asym o MNIInfant_cohort-6")
    p.add_argument("--todos", action="store_true", help="Genera los de todos los templates de la app")
    p.add_argument("--nifti", help="Usa este archivo NIfTI en lugar de TemplateFlow")
    p.add_argument("--clave-nifti", dest="clave_nifti", help="Nombre de carpeta para --nifti")
    args = p.parse_args()

    try:
        if args.nifti:
            generar(args.clave_nifti or "personalizado", ruta_nifti=args.nifti)
        elif args.todos:
            fallos = []
            for clave in claves_de_la_app():
                try:
                    generar(clave)
                except Exception as e:  # noqa: BLE001
                    fallos.append(f"{clave}: {type(e).__name__}: {e}")
                    print(f"{clave}: no se pudo ({type(e).__name__})")
            if fallos:
                print(f"\n{len(fallos)} template(s) sin vista previa:")
                for f in fallos:
                    print(f"  {f}")
        else:
            generar(args.clave)
        print(f"\nListo. Archivos en {ASSETS}")
        return 0
    except ImportError as e:
        print(f"Falta una librería: {e}", file=sys.stderr)
        print("Ejecuta primero el instalador: python setup.py", file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001
        print(f"No se pudieron generar las imágenes: {type(e).__name__}: {e}", file=sys.stderr)
        print("La aplicación seguirá funcionando con su dibujo esquemático.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
