"""Conexión con el iPhone por USB. SOLO LECTURA.

Reglas de este archivo (pruebas.py las revisa):
- Nunca empareja: autopair=False siempre. Si el iPhone no confía en la PC, se avisa y ya.
- Nunca borra, reinicia, apaga ni escribe nada en el iPhone.
- Nunca guarda ni imprime la serie, el IMEI ni el UDID.
"""
import asyncio
import plistlib
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from pymobiledevice3 import usbmux
from pymobiledevice3.exceptions import (
    ConnectionFailedToUsbmuxdError,
    PairingError,
    PasswordRequiredError,
)
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.crash_reports import CrashReportsManager
from pymobiledevice3.services.diagnostics import DiagnosticsService

ESPERA_LISTA = 5      # segundos para preguntar qué hay conectado
ESPERA_CONEXION = 15  # segundos para abrir la conexión con el iPhone

MENSAJES = {
    "LISTO": "iPhone listo para leer.",
    "SIN_CONTROLADOR": "Windows no tiene el controlador de Apple, o no está abierto. Instala Dispositivos de Apple desde "
                       "Microsoft Store (es la aplicación oficial de Apple) y después desconecta y vuelve a conectar "
                       "el iPhone. Si ya la tienes, o usas iTunes o 3uTools, ábrela.",
    "SIN_IPHONE": "No hay ningún iPhone conectado por USB.",
    "VARIOS": "Hay más de un equipo conectado. Deja solo el iPhone que vas a leer.",
    "BLOQUEADO": "El iPhone está bloqueado. Desbloquéalo con su código y vuelve a intentar.",
    "NO_CONFIA": "Este iPhone todavía no confía en esta PC. Desbloquéalo, ábrelo con Dispositivos de Apple, "
                 "iTunes o 3uTools y toca Confiar.",
    "NO_ES_IPHONE": "El equipo conectado no es un iPhone.",
    "NO_RESPONDE": "El iPhone está conectado, pero no respondió. Si se está reiniciando, espera e intenta de nuevo.",
    "DESCONECTADO": "El iPhone se desconectó o se reinició durante la lectura.",
}


class NoListo(Exception):
    """El iPhone no se puede leer ahora. Lleva un estado claro, nunca datos del equipo."""

    def __init__(self, estado):
        super().__init__(estado)
        self.estado = estado
        self.mensaje = MENSAJES[estado]


@dataclass
class Conexion:
    """Un iPhone desde que se conecta hasta que se desconecta."""
    udid: str = field(repr=False)
    numero: int  # número que le da Windows; cambia cada vez que se vuelve a conectar
    ya_estaba: bool  # estaba conectado antes de abrir la Llave: no se sabe desde cuándo
    # Código al azar para que la página sepa que todas las partes son del mismo iPhone (no es el UDID)
    id: str = field(default_factory=lambda: secrets.token_hex(8))
    vista: float = field(default_factory=time.monotonic)

    def segundos(self):
        return int(time.monotonic() - self.vista)


async def equipos_usb():
    try:
        equipos = await asyncio.wait_for(usbmux.list_devices(), ESPERA_LISTA)
    except (ConnectionFailedToUsbmuxdError, OSError, TimeoutError):
        raise NoListo("SIN_CONTROLADOR") from None
    return [e for e in equipos if e.is_usb]


class Vigia:
    """Sabe qué iPhone está conectado y desde hace cuánto."""

    def __init__(self, listar=equipos_usb):
        self._listar = listar
        self._actual = None
        self._faltas = 0
        self._primera = True

    async def mirar(self):
        """Devuelve la Conexion actual o lanza NoListo."""
        try:
            equipos = await self._listar()
        except NoListo:
            self._actual, self._primera = None, False
            raise
        primera, self._primera = self._primera, False
        if len(equipos) > 1:
            self._actual = None
            raise NoListo("VARIOS")
        if not equipos:
            # Una sola lista vacía puede ser un tropiezo de Windows: se olvida a la segunda
            self._faltas += 1
            if self._faltas >= 2:
                self._actual = None
            raise NoListo("SIN_IPHONE")
        self._faltas = 0
        e = equipos[0]
        if not self._actual or (self._actual.udid, self._actual.numero) != (e.serial, e.devid):
            self._actual = Conexion(e.serial, e.devid, ya_estaba=primera)
        return self._actual

    async def vigilar(self, cada=2):
        while True:
            try:
                await self.mirar()
            except Exception:  # el vigía nunca tumba el programa
                pass
            await asyncio.sleep(cada)


async def _conectar(udid):
    """Abre la conexión con los permisos que ya existan. Nunca empareja."""
    archivo = Path.home() / ".pymobiledevice3" / f"{udid}.plist"
    permisos = [None]  # None: el permiso que ya tenga Windows (iTunes, 3uTools)
    try:
        # Puede haber un permiso de iTunes viejo que ya no sirve: el propio va primero si existe
        permisos.insert(0, plistlib.loads(archivo.read_bytes()))
    except (OSError, ValueError, plistlib.InvalidFileException):
        pass

    estado = "NO_CONFIA"
    for permiso in permisos:
        try:
            ld = await asyncio.wait_for(
                create_using_usbmux(serial=udid, autopair=False, pair_record=permiso), ESPERA_CONEXION)
        except PasswordRequiredError:
            estado = "BLOQUEADO"
            continue
        except PairingError:
            continue
        except Exception:  # se está reiniciando, se desconectó, tardó demasiado...
            estado = "NO_RESPONDE"
            continue
        if ld.paired:
            return ld
        await _cerrar(ld)
        estado = "NO_CONFIA"
    raise NoListo(estado)


async def _cerrar(ld):
    try:
        await asyncio.wait_for(ld.close(), 5)
    except Exception:  # ya estaba desconectado
        pass


class Fuente:
    """Lo único que se le puede pedir al iPhone. Todo es de lectura."""

    def __init__(self, ld):
        self._ld = ld
        self.valores = dict(ld.all_values or {})
        self.nombre_comercial = ld.display_name

    async def releer(self):
        """Los mismos valores generales, pedidos otra vez."""
        self.valores = dict(await self._ld.get_value() or self.valores)
        return self.valores

    async def ioreg(self, **filtro):
        # Conexión nueva por consulta: si una falla, no arrastra a las demás
        async with DiagnosticsService(self._ld) as d:
            return await d.ioregistry(**filtro)

    async def medidor(self):
        async with DiagnosticsService(self._ld) as d:
            return await d.info("GasGauge")

    async def dominio(self, nombre):
        return await self._ld.get_value(domain=nombre)

    async def reportes(self):
        async with CrashReportsManager(self._ld) as c:
            return await c.ls("/", depth=-1)

    async def reporte(self, ruta, maximo):
        """Contenido de un reporte, leído a memoria. El archivo se queda en el iPhone."""
        async with CrashReportsManager(self._ld) as c:
            if (await c.afc.stat(ruta))["st_size"] > maximo:
                raise ValueError("reporte demasiado grande")
            return await c.afc.get_file_contents(ruta)

    async def sigue_conectado(self):
        try:
            return any(e.serial == self._ld.identifier for e in await equipos_usb())
        except NoListo:
            return False


@asynccontextmanager
async def abrir(conexion):
    ld = await _conectar(conexion.udid)
    try:
        fuente = Fuente(ld)
        if not str(fuente.valores.get("ProductType", "")).startswith("iPhone"):
            raise NoListo("NO_ES_IPHONE")
        yield fuente
    finally:
        await _cerrar(ld)
