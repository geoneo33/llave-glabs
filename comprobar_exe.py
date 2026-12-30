"""Abre el .exe de verdad y revisa que responda y que cierre bien. Que compile no prueba que abra.

python comprobar_exe.py dist\\LlaveGLABS-0.3.0.exe
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import psutil

from servidor import ORIGENES, PUERTO, VERSION

ESPERA = 90


def pedir(origen):
    peticion = urllib.request.Request(f"http://127.0.0.1:{PUERTO}/estado", headers={"Origin": origen} if origen else {})
    with urllib.request.urlopen(peticion, timeout=10) as r:
        return json.load(r)


def main():
    exe = Path(sys.argv[1]).resolve()
    try:
        pedir(ORIGENES[0])
        sys.exit("Ya hay una Llave abierta en esta PC: ciérrala y repite.")
    except urllib.error.URLError:
        pass
    programa = subprocess.Popen([exe])
    try:
        fin = time.monotonic() + ESPERA
        while True:
            if programa.poll() is not None:
                sys.exit(f"El .exe se cerró solo (código {programa.returncode}).")
            try:
                estado = pedir(ORIGENES[0])
                break
            except urllib.error.URLError:
                if time.monotonic() > fin:
                    sys.exit(f"El .exe no respondió en {ESPERA} segundos.")
                time.sleep(0.5)
        if estado["version"] != VERSION:
            sys.exit(f"Responde la versión {estado['version']} y se esperaba {VERSION}.")
        try:
            pedir("https://otra-pagina.com")
            sys.exit("Aceptó una página que no debía.")
        except urllib.error.HTTPError as e:
            if e.code != 403:
                raise
        print(f"Abre bien: versión {estado['version']}, estado {estado['estado']}.")
        # Solo lo que abrió esta prueba, por su número (nunca por nombre: podría haber otra Llave abierta).
        # Sin /F: le pide a la ventana que se cierre, como al tocar la X
        for hijo in psutil.Process(programa.pid).children(recursive=True):
            subprocess.run(["taskkill", "/PID", str(hijo.pid)], capture_output=True)
        print(f"Cierra bien (código {programa.wait(30)}).")
        if programa.returncode:
            sys.exit(1)
    finally:
        if programa.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(programa.pid)], capture_output=True)


if __name__ == "__main__":
    main()
