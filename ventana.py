"""Ventana de la Llave GLABS: es lo que abre el .exe. Solo glabs-academy.com, solo esta PC, solo lectura.

Nunca muestra la serie ni el IMEI. Al cerrar la ventana se cierra la Llave.
"""
import asyncio
import ctypes
import logging
import os
import sys
import threading
import tkinter as tk
from concurrent.futures import Future
from tkinter import messagebox

import uvicorn

from llave import tomar_puerto
from servidor import VERSION, Llave, crear_app

TITULO = "Llave GLABS"
PAGINA = "https://glabs-academy.com/diagnostico/llave"
CODIGO = "https://github.com/geoneo33/llave-glabs"
TIENDA_APPLE = "https://apps.microsoft.com/detail/9NP83LWLPZ9K"  # Dispositivos de Apple, de Apple Inc.
CADA = 3000  # milisegundos entre una revisión del iPhone y otra
FONDO, TEXTO, TENUE = "#FFFFFF", "#132C63", "#4A5A78"
BIEN, AVISO, MAL = "#1B7A3D", "#B45309", "#B91C1C"
NEUTROS = ("SIN_IPHONE",)  # no es un problema: solo falta conectarlo


def linea_estado(e):
    """(texto, color) para la ventana, a partir de la respuesta de /estado."""
    if e["leyendo"]:
        return "Leyendo el iPhone… no lo desconectes.", TEXTO
    if e["estado"] == "LISTO":
        return f"{e.get('nombre_comercial') or 'iPhone'} listo para leer.", BIEN
    return e["mensaje"], TENUE if e["estado"] in NEUTROS else AVISO


class Servicio(threading.Thread):
    """El servidor local, en su propio hilo para que la ventana no se congele."""

    def __init__(self, enchufe, llave=None):
        super().__init__(daemon=True)
        self._enchufe = enchufe
        self.llave = llave or Llave()
        config = uvicorn.Config(crear_app(enchufe.getsockname()[1], llave=self.llave), access_log=False, log_config=None,
                                server_header=False, ws="none", timeout_graceful_shutdown=2)
        self._servidor = uvicorn.Server(config)
        self._bucle = None

    def run(self):
        async def correr():
            self._bucle = asyncio.get_running_loop()
            await self._servidor.serve(sockets=[self._enchufe])
        try:
            asyncio.run(correr())
        except BaseException:  # la ventana lo nota porque el hilo termina
            pass

    @property
    def abierto(self):
        return self.is_alive() and self._servidor.started

    def pedir_estado(self) -> Future:
        return asyncio.run_coroutine_threadsafe(self.llave.estado(), self._bucle)

    def cerrar(self):
        self._servidor.should_exit = True
        self.join(8)


class Ventana:
    def __init__(self, raiz, servicio):
        self.raiz, self.servicio = raiz, servicio
        self._pedido = None
        self._abrio = False
        raiz.title(TITULO)
        raiz.configure(bg=FONDO, padx=28, pady=22)
        raiz.resizable(False, False)
        raiz.protocol("WM_DELETE_WINDOW", self.cerrar)

        def texto(contenido, tamano, color, negrita=False, arriba=0):
            t = tk.Label(raiz, text=contenido, bg=FONDO, fg=color, justify="left", anchor="w", wraplength=raiz.winfo_fpixels("4.6i"),
                         font=("Segoe UI", tamano, "bold" if negrita else "normal"))
            t.pack(fill="x", pady=(arriba, 0))
            return t

        self.titulo = texto("Abriendo la Llave GLABS…", 15, TEXTO, negrita=True)
        self.aviso = texto("", 11, TEXTO)
        self.estado = texto("Buscando el iPhone…", 12, TENUE, negrita=True, arriba=16)
        # Solo se ve cuando falta el controlador de Apple
        self.tienda = self._enlace("Instalar Dispositivos de Apple (Microsoft Store)", TIENDA_APPLE, 11)
        self.abrir = tk.Button(raiz, text="Abrir glabs-academy.com", command=lambda: os.startfile(PAGINA), bg="#1E56C8", fg="white",
                               activebackground=TEXTO, activeforeground="white", relief="flat", padx=16, pady=8,
                               font=("Segoe UI", 11, "bold"), cursor="hand2")
        self.abrir.pack(anchor="w", pady=(18, 0))
        texto(f"Versión {VERSION} · Solo lee: no cambia nada en el iPhone.", 9, TENUE, arriba=18)
        self._enlace("Programa libre (GPL-3.0), sin garantía. Ver el código", CODIGO, 9).pack(anchor="w")
        self.revisar()

    def _enlace(self, contenido, direccion, tamano):
        return tk.Button(self.raiz, text=contenido, command=lambda: os.startfile(direccion), bg=FONDO, fg="#1E56C8",
                         activebackground=FONDO, activeforeground=TEXTO, relief="flat", bd=0, padx=0, pady=0,
                         font=("Segoe UI", tamano, "underline"), cursor="hand2")

    def revisar(self):
        espera = 200
        if self.servicio.abierto:
            if not self._abrio:
                self._abrio = True
                self.titulo.config(text="Llave GLABS abierta")
                self.aviso.config(text="No cierres esta ventana mientras la usas.")
            if self._pedido is None:
                self._pedido = self.servicio.pedir_estado()
            elif self._pedido.done():
                self._mostrar(self._pedido)
                self._pedido = None
                espera = CADA
        elif not self.servicio.is_alive():
            self.titulo.config(text="La Llave se detuvo", fg=MAL)
            self.aviso.config(text="Cierra esta ventana y ábrela de nuevo.")
            self.estado.config(text="")
            return
        self.raiz.after(espera, self.revisar)

    def _mostrar(self, pedido):
        sin_controlador = False
        try:
            e = pedido.result()
            contenido, color = linea_estado(e)
            sin_controlador = e["estado"] == "SIN_CONTROLADOR"
        except Exception:
            contenido, color = "No se pudo revisar el iPhone. Se intentará otra vez.", AVISO
        self.estado.config(text=contenido, fg=color)
        if sin_controlador:
            self.tienda.pack(anchor="w", pady=(8, 0), before=self.abrir)
        else:
            self.tienda.pack_forget()

    def cerrar(self):
        self.raiz.withdraw()
        self.servicio.cerrar()
        self.raiz.destroy()


def main():
    # Las librerías pueden escribir datos del equipo en sus registros: se apagan todos
    logging.disable(logging.CRITICAL)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # letra nítida en pantallas con zoom
    except (AttributeError, OSError):
        pass
    raiz = tk.Tk()
    enchufe = tomar_puerto()
    if not enchufe:
        raiz.withdraw()
        messagebox.showwarning(TITULO, "Ya hay una Llave GLABS abierta en esta PC.\n\nUsa esa ventana, o ciérrala y vuelve a abrir esta.")
        return 1
    servicio = Servicio(enchufe)
    servicio.start()
    Ventana(raiz, servicio)
    raiz.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
