# Receta del .exe:   .\venv\Scripts\python.exe -m PyInstaller --clean --noconfirm llave-glabs.spec
# Con la variable LLAVE_CARPETA=1 sale una carpeta en vez de un solo archivo (respaldo si el antivirus lo bloquea).
import os
import re
from pathlib import Path

from PyInstaller.utils.hooks import copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

version = re.search(r'^VERSION = "([\d.]+)"', Path(SPECPATH, "servidor.py").read_text(encoding="utf-8"), re.M)[1]
numeros = (*map(int, version.split(".")), 0)
nombre = f"LlaveGLABS-{version}"
carpeta = os.environ.get("LLAVE_CARPETA") == "1"

datos = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numeros, prodvers=numeros),
    kids=[
        StringFileInfo([StringTable("080a04b0", [
            StringStruct("CompanyName", "GLABS Academy"),
            StringStruct("FileDescription", "Llave GLABS"),
            StringStruct("FileVersion", version),
            StringStruct("LegalCopyright", "© 2026 GLABS Academy. Programa libre bajo la licencia GPL-3.0."),
            StringStruct("OriginalFilename", f"{nombre}.exe"),
            StringStruct("ProductName", "Llave GLABS"),
            StringStruct("ProductVersion", version),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x080A, 1200])]),
    ])

a = Analysis(
    ["ventana.py"],
    pathex=[SPECPATH],
    # Librerías que piden su propia ficha de versión: sin ella, el .exe no abre
    datas=[ficha for paquete in ("pyimg4", "prompt_toolkit", "hyperframe", "opentelemetry-api") for ficha in copy_metadata(paquete)] + [("LICENSE", ".")],
    # Lo que pymobiledevice3 trae para otras funciones y la Llave no usa
    excludes=["av", "PIL", "IPython", "jedi", "parso", "matplotlib", "numpy", "fastapi", "pydantic", "pydantic_core",
              "qh3", "pykdebugparser", "pytest", "setuptools", "pip"],
)
pyz = PYZ(a.pure)
comun = dict(name=nombre, version=datos, icon="NONE", console=False, upx=False, uac_admin=False,
             disable_windowed_traceback=True)  # un error nunca muestra datos del equipo
if carpeta:
    exe = EXE(pyz, a.scripts, exclude_binaries=True, **comun)
    COLLECT(exe, a.binaries, a.datas, name=nombre, upx=False)
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, **comun)
