"""Servidor local de la Llave: solo 127.0.0.1, solo GET y solo para la página de GLABS Academy."""
import asyncio
import json
import time
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

import iphone
import lecturas
from iphone import MENSAJES, NoListo

VERSION = "0.3.0"
PUERTO = 47653
ORIGENES = ("https://glabs-academy.com", "https://www.glabs-academy.com")
ORIGEN_DEV = "http://localhost:3000"
RECUERDO_LISTO = 30  # segundos que /estado confía en la última comprobación buena


def respuesta(datos, codigo=200):
    return Response(json.dumps(datos, ensure_ascii=False, allow_nan=False), codigo, media_type="application/json")


class Guardia:
    """Revisa cada petición antes de que llegue a las rutas.

    - Host: evita que otra página use un nombre de dominio que apunte a 127.0.0.1 (DNS rebinding).
    - Origin: solo las páginas permitidas. Sin Origin también se rechaza.
    - Método: solo GET.
    """

    def __init__(self, app, puerto, origenes):
        self.app = app
        self.hosts = {f"127.0.0.1:{puerto}", f"localhost:{puerto}"}
        self.origenes = set(origenes)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":
            return  # WebSocket y demás: uvicorn cierra la conexión
        cabeceras = {}
        for k, v in scope["headers"]:
            cabeceras.setdefault(k.lower(), []).append(v.decode("latin-1"))
        host, origen = cabeceras.get(b"host", []), cabeceras.get(b"origin", [])

        if len(host) != 1 or host[0].lower() not in self.hosts:
            return await respuesta({"ok": False, "error": "Host no permitido."}, 403)(scope, receive, send)
        if len(origen) != 1 or origen[0] not in self.origenes:
            return await respuesta({"ok": False, "error": "Origen no permitido."}, 403)(scope, receive, send)

        async def enviar(mensaje):
            if mensaje["type"] == "http.response.start":
                mensaje = {**mensaje, "headers": [
                    *mensaje.get("headers", []),
                    (b"access-control-allow-origin", origen[0].encode("latin-1")),
                    (b"vary", b"Origin"),
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                ]}
            await send(mensaje)

        if scope["method"] != "GET":
            return await respuesta({"ok": False, "error": "Solo lectura."}, 405)(scope, receive, enviar)
        await self.app(scope, receive, enviar)


class Llave:
    """Una lectura a la vez. Un fallo del iPhone nunca llega a tumbar el programa."""

    def __init__(self, vigia=None, abrir=iphone.abrir):
        self.vigia = vigia or iphone.Vigia()
        self._abrir = abrir
        self._turno = asyncio.Lock()
        self._listo = None  # (id de conexión, hora, modelo) de la última comprobación buena
        self._sin_imei = (None, 0)  # (id de conexión, lecturas en las que no llegó el IMEI)

    async def leer(self, funcion, *args, total=lecturas.ESPERA_LECTURA):
        async with self._turno:
            conexion = await self.vigia.mirar()
            async with self._abrir(conexion) as fuente:
                consultas = lecturas.Consultas(fuente, total)
                datos = await funcion(fuente, consultas, *args)
            if consultas.fuentes and not consultas.algo:
                raise NoListo("DESCONECTADO" if consultas.desconectado else "NO_RESPONDE")
            return {
                "ok": True,
                "conexion": conexion.id,
                "conectado_hace_s": conexion.segundos(),
                "ya_estaba_conectado": conexion.ya_estaba,
                "completa": consultas.completa,
                "fuentes": consultas.fuentes,
                **datos,
            }

    async def equipo(self):
        """Agrega cuántas lecturas anteriores de esta misma conexión se quedaron sin IMEI."""
        r = await self.leer(lecturas.leer_equipo)
        previas = self._sin_imei[1] if self._sin_imei[0] == r["conexion"] else 0
        self._sin_imei = (r["conexion"], previas + (r["imei_intentos"] == 0))
        return {**r, "imei_lecturas_sin": previas}

    async def estado(self):
        base = {"ok": True, "version": VERSION, "leyendo": self._turno.locked()}
        try:
            conexion = await self.vigia.mirar()
            reciente = self._listo and self._listo[0] == conexion.id and (
                self._turno.locked() or time.monotonic() - self._listo[1] < RECUERDO_LISTO)
            if not reciente:
                self._listo = None
                async with self._turno:
                    async with self._abrir(conexion) as fuente:
                        modelo = {"modelo": lecturas.simple(fuente.valores.get("ProductType")),
                                  "nombre_comercial": lecturas.simple(fuente.nombre_comercial)}
                self._listo = (conexion.id, time.monotonic(), modelo)
            return {**base, "estado": "LISTO", "mensaje": MENSAJES["LISTO"], "conexion": conexion.id,
                    "conectado_hace_s": conexion.segundos(), "ya_estaba_conectado": conexion.ya_estaba,
                    **self._listo[2]}
        except NoListo as e:
            return {**base, "estado": e.estado, "mensaje": e.mensaje}


def crear_app(puerto=PUERTO, dev=False, llave=None):
    llave = llave or Llave()

    def ruta(hacer):
        async def atender(request):
            try:
                return respuesta(await hacer(request))
            except NoListo as e:
                return respuesta({"ok": False, "estado": e.estado, "mensaje": e.mensaje}, 409)
            except Exception as e:
                # Solo el tipo de error: el mensaje puede traer datos del equipo
                return respuesta({"ok": False, "estado": "ERROR", "mensaje": f"Error de la Llave ({type(e).__name__})."}, 500)
        return atender

    async def panic(request):
        nombre = request.query_params.get("nombre", "")
        if not lecturas.NOMBRE_PANIC.fullmatch(nombre):
            return {"ok": False, "estado": "NOMBRE_INVALIDO", "mensaje": "Nombre de panic inválido."}
        return await llave.leer(lecturas.leer_panic, nombre)

    @asynccontextmanager
    async def vida(_app):
        vigilante = asyncio.create_task(llave.vigia.vigilar())
        try:
            yield
        finally:
            vigilante.cancel()

    app = Starlette(lifespan=vida, routes=[
        Route("/estado", ruta(lambda r: llave.estado())),
        Route("/equipo", ruta(lambda r: llave.equipo())),
        Route("/bateria", ruta(lambda r: llave.leer(lecturas.leer_bateria))),
        Route("/piezas", ruta(lambda r: llave.leer(lecturas.leer_piezas))),
        Route("/panics", ruta(lambda r: llave.leer(lecturas.leer_panics))),
        Route("/panic", ruta(panic)),
    ])
    return Guardia(app, puerto, (*ORIGENES, ORIGEN_DEV) if dev else ORIGENES)
