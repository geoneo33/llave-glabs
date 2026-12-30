"""Licencias de lo que de verdad quedó dentro del .exe. Se corre después de compilar:

python licencias.py            escribe dist/LICENCIAS-DE-TERCEROS.txt (lista y textos completos)
python licencias.py --tabla    además actualiza DEPENDENCIAS.md
"""
import ast
import re
import sys
from importlib.metadata import distributions
from pathlib import Path

AQUI = Path(__file__).resolve().parent
COMPILADO = AQUI / "build" / "llave-glabs"
# Paquetes cuya ficha no dice la licencia, o la dice de forma confusa. Revisado a mano: si aparece otro, el programa falla.
A_MANO = {
    "symbolicator-server": "MIT",  # su ficha no la trae; está en su repositorio de GitHub
    "pyimg4": "MIT",  # trae el texto completo en vez del nombre
    "pyinstaller": "GPL-2.0-or-later con excepción para el cargador",  # la excepción permite incluirlo en cualquier programa
    "pyinstaller-hooks-contrib": "Apache-2.0",  # los archivos que van dentro del .exe
}
ES_LICENCIA = re.compile(r"(licen[cs]e|copying|notice)", re.I)


def normal(nombre):
    return re.sub(r"[-_.]+", "-", nombre).lower()


def archivos_incluidos():
    """Rutas de todo lo que PyInstaller metió, según sus propias listas (.toc)."""
    rutas = set()

    def buscar(x):
        if isinstance(x, tuple) and len(x) == 3 and all(isinstance(y, str) for y in x):
            rutas.add(Path(x[1]))
        elif isinstance(x, (list, tuple)):
            for y in x:
                buscar(y)
    listas = [COMPILADO / "PYZ-00.toc", COMPILADO / "PKG-00.toc"]
    for lista in listas:
        buscar(ast.literal_eval(lista.read_text(encoding="utf-8")))
    return rutas


def licencia_de(d):
    m = d.metadata
    if normal(m["Name"]) in A_MANO:
        return A_MANO[normal(m["Name"])]
    if m.get("License-Expression"):
        return m["License-Expression"]
    clases = [c.split(" :: ")[-1] for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
    clases = [c for c in clases if c != "OSI Approved"]
    if clases:
        return ", ".join(clases)
    corta = (m.get("License") or "").strip()
    if corta and "\n" not in corta and len(corta) < 60:
        return corta
    sys.exit(f"Falta la licencia de {m['Name']}: revísala y agrégala en A_MANO.")


def incluidos():
    rutas = {str(r).lower() for r in archivos_incluidos()}
    lista = [d for d in distributions()
             if any(str(d.locate_file(f).resolve()).lower() in rutas for f in d.files or [])
             or normal(d.metadata["Name"]) == "pyinstaller"]  # su cargador va al inicio del .exe
    return sorted({normal(d.metadata["Name"]): d for d in lista}.values(), key=lambda d: normal(d.metadata["Name"]))


def fuente(d):
    return f"https://pypi.org/project/{d.metadata['Name']}/{d.version}/#files"


def main():
    paquetes = incluidos()
    if not any(normal(d.metadata["Name"]) == "pymobiledevice3" for d in paquetes):
        sys.exit("No aparece pymobiledevice3: algo falló al leer la compilación.")
    partes = [
        "PROGRAMAS DE TERCEROS INCLUIDOS EN LLAVE GLABS",
        "Cada uno conserva su autor y su licencia. Código fuente: el enlace de cada uno, en la versión exacta indicada.",
        "",
        *(f"- {d.metadata['Name']} {d.version} | {licencia_de(d)} | {fuente(d)}" for d in paquetes),
        f"- Python {sys.version.split()[0]} (con OpenSSL, SQLite, libffi, zlib, Tcl/Tk y otros) | PSF-2.0 y las de cada uno"
        " | https://www.python.org/downloads/source/",
    ]
    textos = [("Python " + sys.version.split()[0], Path(sys.base_prefix, "LICENSE.txt"))]
    for d in paquetes:
        textos += [(f"{d.metadata['Name']} {d.version}: {f.name}", Path(d.locate_file(f))) for f in d.files or []
                   if ".dist-info" in str(f) and ES_LICENCIA.search(f.name)]
    for titulo, ruta in textos:
        partes += ["", "=" * 100, titulo, "=" * 100, ruta.read_text(encoding="utf-8", errors="replace").strip()]
    salida = AQUI / "dist" / "LICENCIAS-DE-TERCEROS.txt"
    salida.write_text("\n".join(partes) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(paquetes)} paquetes en {salida.name}")

    if "--tabla" in sys.argv:
        doc = AQUI / "DEPENDENCIAS.md"
        inicio, resto = doc.read_text(encoding="utf-8").split("<!-- tabla -->")[:2]
        filas = "\n".join(f"| {d.metadata['Name']} | {d.version} | {licencia_de(d)} | [PyPI]({fuente(d)}) |" for d in paquetes)
        doc.write_text(f"{inicio}<!-- tabla -->\n| Programa | Versión | Licencia | Código fuente |\n|---|---|---|---|\n{filas}\n<!-- tabla -->"
                       + doc.read_text(encoding="utf-8").split("<!-- tabla -->")[2], encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
