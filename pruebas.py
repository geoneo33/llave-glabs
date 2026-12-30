"""Pruebas de la Llave SIN iPhone:  python pruebas.py

Usan un iPhone de mentira y el servidor de verdad en un puerto libre. Todas las series son inventadas.
"""
import ast
import asyncio
import http.client
import json
import socket
import threading
import time
import unittest
from concurrent.futures import Future
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import uvicorn
from pymobiledevice3.exceptions import InvalidHostIDError, PasswordRequiredError

import iphone
import lecturas
import ventana
from iphone import NoListo, Vigia
from servidor import Llave, crear_app

AQUI = Path(__file__).resolve().parent
SERIE, IMEI, UDID = "F2LZK0AAPRUE", "350000000000017", "00008110-000A1B2C3D4E5F60"
WEB = "https://glabs-academy.com"
PANIC = "panic-full-2026-12-26-074142.0002.ips"


def ips(panic="panic(cpu 2 caller 0xfff): DCP PANIC - prueba"):
    return (json.dumps({"os_version": "iPhone OS 26.5 (23F77)", "timestamp": "2026-12-26 07:41:42"}) + "\n"
            + json.dumps({"product": "iPhone14,2", "date": "2026-12-26 07:41:42.10 -0600", "panicString": panic})).encode()


class Falso:
    """iPhone 13 Pro de mentira, con la forma de las respuestas reales."""

    def __init__(self, **cambios):
        self.nombre_comercial = "iPhone 13 Pro"
        self.valores = {"ProductType": "iPhone14,2", "ProductVersion": "26.5", "BuildVersion": "23F77",
                        "SerialNumber": SERIE, "InternationalMobileEquipmentIdentity": IMEI, "UniqueDeviceID": UDID,
                        "MLBSerialNumber": "F3X00000PLACA0001", "DeviceName": "iPhone de Juan Cliente",
                        "PhoneNumber": "+502 5555 0000", "DeviceEnclosureColor": "1"}
        self.respuestas = {
            "AppleSmartBattery": {
                "BatteryInstalled": True, "Serial": "F8Y000BATERIA01", "CycleCount": 2249, "IsCharging": False,
                "Temperature": 2969, "Voltage": 3941, "Amperage": 2**64 - 393, "ExternalConnected": True,
                "BatteryData": {"DesignCapacity": 3076, "AppleRawMaxCapacity": 2320,
                                "NominalChargeCapacity": 2269, "MfgData": b"SERIEBINARIA01\x01",
                                "Texto": f"equipo {SERIE} {IMEI}", "Enorme": 2**60, "Raro": float("nan")},
                "AdapterDetails": {"Description": "usb host", "Watts": 3, "SerialString": "CARG0000ADOR1"},
                "IOReportLegend": [{"IOReportGroupName": "etiqueta"}]},
            "AppleH13CamIn": {"BackCameraModuleSerialNumString": "DNL000CAMARA1",
                              "FrontCameraModuleSerialNumString": ""},
            "product": {"raw-panel-serial-number": b"\xff" * 173, "coverglass-serial-number": b"GH3000CRISTAL\x00\x00",
                        "rosaline-serial-num": b"ROS0000ALINA1", "serial-number": SERIE.encode()},
            "Port-Lightning": {"IOAccessoryDetect": True, "IOAccessoryAccessorySerialNumber": "CABLE000SERIE1"},
        }
        self.discos = {"com.apple.disk_usage": {"TotalDiskCapacity": 128_000_000_000},
                       "com.apple.mobile.battery": {"HasBattery": True}}
        self.archivos = {"/Retired/viejo.ips": b"x", f"/{PANIC}": ips(),
                         "/panic-full-2026-12-18-185849.0002.ips": ips(), "/JetsamEvent-2026-12-28-104352.ips": b"x"}
        self.conectado = True
        self.__dict__.update(cambios)

    async def releer(self):
        self.releidas = getattr(self, "releidas", 0) + 1
        if self.releidas >= getattr(self, "imei_al_intento", 99):
            self.valores["InternationalMobileEquipmentIdentity"] = IMEI
        return self.valores

    async def ioreg(self, **filtro):
        r = self.respuestas.get(next(iter(filtro.values())))
        if isinstance(r, Exception):
            raise r
        if r == "colgado":
            await asyncio.sleep(3600)
        return r

    async def medidor(self):
        return {"GasGauge": {"CycleCount": 2249}}

    async def dominio(self, nombre):
        return self.discos.get(nombre)

    async def reportes(self):
        return list(self.archivos)

    async def reporte(self, ruta, maximo):
        return self.archivos[ruta]

    async def sigue_conectado(self):
        return self.conectado


def leer(funcion, falso, *args, **tiempos):
    async def correr():
        c = lecturas.Consultas(falso, **tiempos)
        return await funcion(falso, c, *args), c
    return asyncio.run(correr())


class Lecturas(unittest.TestCase):
    def test_equipo(self):
        r, _ = leer(lecturas.leer_equipo, Falso())
        self.assertEqual((r["modelo"], r["serie"], r["imei"], r["imei2"]), ("iPhone14,2", SERIE, IMEI, None))
        self.assertEqual((r["ios"], r["capacidad_gb"]), ("26.5 (23F77)", 128))

    def test_imei_que_tarda(self):
        with mock.patch.object(lecturas, "PAUSA_IMEI", 0):
            for al_intento, imei, como, veces in ((1, IMEI, "OK", 1), (2, IMEI, "OK", 2), (99, None, "NO_LLEGO", 2)):
                f = Falso(imei_al_intento=al_intento)
                del f.valores["InternationalMobileEquipmentIdentity"]
                r, c = leer(lecturas.leer_equipo, f)
                self.assertEqual((r["imei"], c.fuentes["IMEI"], f.releidas), (imei, como, veces))
                self.assertEqual(r["imei_intentos"], veces + 1 if imei else 0)
                self.assertEqual((r["serie"], r["capacidad_gb"]), (SERIE, 128))
        f = Falso()  # si ya vino, no se vuelve a pedir
        _, c = leer(lecturas.leer_equipo, f)
        self.assertNotIn("IMEI", c.fuentes)

    def test_modem(self):
        f = Falso()
        r, _ = leer(lecturas.leer_equipo, f)  # sin respuesta del módem
        self.assertEqual((r["modem_firmware"], r["modem_estado"], r["meid"], r["imei_intentos"]), (None, None, None, 1))
        f.valores.update(BasebandVersion="8.10.01", BasebandStatus="BBInfoAvailable", MobileEquipmentIdentifier=IMEI[:14])
        r, _ = leer(lecturas.leer_equipo, f)
        self.assertEqual((r["modem_firmware"], r["modem_estado"], r["meid"]), ("8.10.01", "BBInfoAvailable", IMEI[:14]))

    def test_panel_y_cristal_con_partes(self):
        # Forma real del 12 Pro Max: panel + ceros + cristal + relleno
        panel = "G9P0000PANEL00001+A0000000000000000000+GH3000CRISTAL0001+" + "0" * 26
        cristal = "GH3000CRISTAL0001+" + "0" * 26
        f = Falso()
        f.respuestas["product"] = {"raw-panel-serial-number": panel.encode(), "coverglass-serial-number": cristal.encode()}
        r, _ = leer(lecturas.leer_piezas, f)
        p = {x["campo"]: (x["estado"], x["serie"]) for x in r["piezas"]}
        self.assertEqual(p["raw-panel-serial-number"], ("OK", "G9P0000PANEL00001"))
        self.assertEqual(p["coverglass-serial-number"], ("OK", "GH3000CRISTAL0001"))
        self.assertEqual((r["crudo"]["raw-panel-serial-number"], r["crudo"]["coverglass-serial-number"]), (panel, cristal))
        f.respuestas["product"]["raw-panel-serial-number"] = ("0" * 17 + "+" + cristal).encode()
        r, _ = leer(lecturas.leer_piezas, f)  # sin serie propia no se toma la del cristal
        p = {x["campo"]: (x["estado"], x["serie"]) for x in r["piezas"]}
        self.assertEqual(p["raw-panel-serial-number"], ("VACIA", None))

    def test_nunca_sale_lo_del_cliente(self):
        for f in (lecturas.leer_equipo, lecturas.leer_bateria, lecturas.leer_piezas, lecturas.leer_panics):
            texto = json.dumps(leer(f, Falso())[0], ensure_ascii=False)
            for secreto in ("Juan", "5555", UDID):
                self.assertNotIn(secreto, texto, f.__name__)

    def test_bateria(self):
        r, _ = leer(lecturas.leer_bateria, Falso())
        self.assertEqual((r["salud"], r["salud_cruda"]), (73.8, 75.4))  # 2269 y 2320 de 3076
        self.assertEqual(r["carga"], {"estado": "NO_CARGA", "usb_de_pc": True})
        self.assertEqual(r["valores"]["Amperage"], -393)
        self.assertEqual(r["valores"]["DesignCapacity"], 3076)  # estaba dentro de BatteryData
        self.assertEqual(r["serie"], {"estado": "OK", "serie": "F8Y000BATERIA01"})
        self.assertEqual(r["puerto"]["nombre"], "Port-Lightning")

    def test_carga(self):
        base = {"ExternalConnected": True, "IsCharging": True, "Amperage": 300, "FullyCharged": False}
        for cambio, entrada, estado in (
                ({}, 2200, "CARGANDO"),
                ({"Amperage": -12}, 2200, "NO_CARGA"),  # caso real: IsCharging "sí" con -12 mA
                ({"Amperage": 0}, 2200, "NO_CARGA"),
                ({"Amperage": 0, "FullyCharged": True}, 2200, "COMPLETA"),
                ({"IsCharging": False}, 2200, "SIN_CONFIRMAR"),
                ({}, 0, "SIN_CONFIRMAR"),
                ({}, None, "SIN_CONFIRMAR"),
                ({"ExternalConnected": False, "Amperage": -300}, 0, "SIN_CONECTAR"),
                ({"Amperage": None}, 2200, "SIN_DATOS"),
                ({"ExternalConnected": None}, 2200, "SIN_DATOS")):
            r = lecturas.estado_carga({**base, **cambio}, {"Description": "usb host"}, {"SystemPowerIn": entrada})
            self.assertEqual(r["estado"], estado, (cambio, entrada))
            self.assertEqual(r["usb_de_pc"], cambio.get("ExternalConnected", True) is True)
        self.assertFalse(lecturas.estado_carga(base, {"Description": "pd charger"}, {})["usb_de_pc"])

    def test_camaras_repetidas(self):
        f = Falso()
        f.respuestas["AppleH13CamIn"].update(BackCameraSerialNumber=b"\x01\x02\x03\x04", FrontCameraSerialNumber=b"\x01\x02\x03\x04")
        f.respuestas["product"]["ambient-light-sensor-serial-num"] = b"LUZ0000SENSOR1"
        r, _ = leer(lecturas.leer_piezas, f)
        p = {x["campo"]: x for x in r["piezas"]}
        self.assertNotIn("BackCameraSerialNumber", p)  # la trasera ya salió OK
        self.assertEqual(r["crudo"], {"BackCameraSerialNumber": "ILEGIBLE"})
        self.assertEqual(p["FrontCameraSerialNumber"]["pieza"], "Cámara frontal (otra fuente)")  # la frontal no
        self.assertEqual(p["ambient-light-sensor-serial-num"]["pieza"], "Sensor de luz")

    def test_crudo_sin_series(self):
        crudo = leer(lecturas.leer_bateria, Falso())[0]["crudo"]
        texto = json.dumps(crudo, allow_nan=False)
        for secreto in (SERIE, IMEI, "BATERIA01", "CARG0000", "CABLE000", "SERIEBINARIA", "etiqueta"):
            self.assertNotIn(secreto, texto)
        self.assertEqual(crudo["AppleSmartBattery"]["BatteryData/Enorme"], str(2**60))
        self.assertEqual(crudo["AppleSmartBattery"]["CycleCount"], 2249)

    def test_piezas(self):
        r, _ = leer(lecturas.leer_piezas, Falso())
        p = {x["campo"]: x for x in r["piezas"]}
        self.assertEqual(p["raw-panel-serial-number"]["estado"], "VACIA")
        self.assertIsNone(p["raw-panel-serial-number"]["serie"])
        self.assertEqual(p["coverglass-serial-number"]["serie"], "GH3000CRISTAL")
        self.assertEqual(p["FrontCameraModuleSerialNumString"]["estado"], "VACIA")
        self.assertEqual(p["BackTeleCameraModuleSerialNumString"]["estado"], "NO_APARECE")
        self.assertIsNone(p["rosaline-serial-num"]["pieza"])  # sin identificar, pero se informa
        self.assertNotIn("serial-number", p)  # es la serie del equipo

    def test_series(self):
        for valor, estado in ((None, "NO_APARECE"), (b"", "VACIA"), ("ÿÿÿÿ", "VACIA"), ("0000", "VACIA"),
                              (b"\x01\x02\x03\x04", "ILEGIBLE"), ("漢字", "ILEGIBLE"), ("ABC123", "OK")):
            self.assertEqual(lecturas.serie(valor)[0], estado, valor)

    def test_una_falla_no_arrastra(self):
        f = Falso()
        f.respuestas["AppleSmartBattery"] = RuntimeError(f"falló {SERIE}")
        f.respuestas["Port-Lightning"] = "colgado"
        r, c = leer(lecturas.leer_bateria, f, cada=0.1)
        self.assertEqual(c.fuentes["AppleSmartBattery"], "ERROR RuntimeError")
        self.assertEqual(c.fuentes["Port-Lightning"], "SIN_TIEMPO")
        self.assertTrue(r["valores"]["HasBattery"])
        self.assertFalse(c.completa)
        self.assertNotIn(SERIE, json.dumps([r, c.fuentes]))

    def test_desconectado_corta_rapido(self):
        f = Falso(conectado=False)
        f.respuestas["AppleSmartBattery"] = ConnectionError()
        _, c = leer(lecturas.leer_bateria, f)
        self.assertEqual(set(c.fuentes.values()), {"DESCONECTADO"})

    def test_tiempo_total(self):
        f = Falso(respuestas=dict.fromkeys(("AppleSmartBattery", "IOPMPowerSource", "Port-Lightning"), "colgado"))
        inicio = time.monotonic()
        leer(lecturas.leer_bateria, f, total=0.3, cada=0.2)
        self.assertLess(time.monotonic() - inicio, 2)

    def test_panics(self):
        r, _ = leer(lecturas.leer_panics, Falso())
        self.assertEqual([p["nombre"] for p in r["panics"]], [PANIC, "panic-full-2026-12-18-185849.0002.ips"])
        self.assertEqual(r["panics"][0]["fecha"], "2026-12-26 07:41:42")

    def test_un_panic(self):
        r, _ = leer(lecturas.leer_panic, Falso(), PANIC)
        self.assertEqual(r["panic"]["product"], "iPhone14,2")
        self.assertIn("DCP PANIC", r["panic"]["panicString"])
        r, _ = leer(lecturas.leer_panic, Falso(), "panic-full-que-no-existe.ips")
        self.assertIsNone(r["panic"])

    def test_panic_largo_cortado_o_con_serie(self):
        r = lecturas.interpretar_panic(ips(f"{SERIE} " + "a" * 70_000), [SERIE])
        self.assertEqual((len(r["panicString"]), r["recortado"]), (60_000, True))
        self.assertNotIn(SERIE, r["panicString"])
        cortado = b'{"os_version":"x"}\n{"product":"iPhone14,2","panicString":"panic uno\\ndos","proc'
        self.assertEqual(lecturas.interpretar_panic(cortado, [])["panicString"], "panic uno\ndos")
        self.assertIsNone(lecturas.interpretar_panic(b"basura", []))


class Conexiones(unittest.TestCase):
    def test_vigia(self):
        lista = []

        async def listar():
            return lista

        async def correr():
            v = Vigia(listar)
            with self.assertRaises(NoListo) as e:
                await v.mirar()
            self.assertEqual(e.exception.estado, "SIN_IPHONE")
            uno = SimpleNamespace(serial=UDID, devid=7)
            lista.append(uno)
            a = await v.mirar()
            self.assertFalse(a.ya_estaba)
            self.assertIs(await v.mirar(), a)
            uno.devid = 8  # se desconectó y volvió, o se reinició
            self.assertNotEqual((await v.mirar()).id, a.id)
            self.assertNotIn(UDID, repr(a))
            lista.append(SimpleNamespace(serial="otro", devid=9))
            with self.assertRaises(NoListo) as e:
                await v.mirar()
            self.assertEqual(e.exception.estado, "VARIOS")
        asyncio.run(correr())

    def test_estados_al_conectar(self):
        sin_permiso = SimpleNamespace(paired=False, close=mock.AsyncMock())
        for efecto, estado in ((PasswordRequiredError(), "BLOQUEADO"), (InvalidHostIDError(), "NO_CONFIA"),
                               (ConnectionResetError(), "NO_RESPONDE"), ([sin_permiso] * 2, "NO_CONFIA")):
            with mock.patch.object(iphone, "create_using_usbmux", mock.AsyncMock(side_effect=efecto)) as crear:
                with self.assertRaises(NoListo) as e:
                    asyncio.run(iphone._conectar("no-existe"))
                self.assertEqual(e.exception.estado, estado)
                self.assertIs(crear.call_args.kwargs["autopair"], False)


class SoloLectura(unittest.TestCase):
    PROHIBIDO = {"pair", "pair_supervised", "pair_cu", "unpair", "save_pair_record", "set_value", "remove_value",
                 "clear", "flush", "pull", "restart", "shutdown", "action", "rm", "_rm", "rm_single", "remove",
                 "unlink", "rename", "push", "fwrite", "set_file_contents", "makedirs", "mkdir", "write_text",
                 "write_bytes", "open", "retry_create_using_usbmux"}

    def test_codigo(self):
        for nombre in ("iphone.py", "lecturas.py", "servidor.py", "llave.py", "ventana.py"):
            for nodo in ast.walk(ast.parse((AQUI / nombre).read_text(encoding="utf-8"))):
                if not isinstance(nodo, ast.Call):
                    continue
                f = nodo.func
                llamada = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
                donde = f"{nombre}:{nodo.lineno} {llamada}"
                self.assertNotIn(llamada, self.PROHIBIDO, donde)
                claves = {k.arg: k.value for k in nodo.keywords}
                self.assertNotIn("erase", claves, donde)
                if llamada == "sleep":  # DiagnosticsService.sleep dormiría el iPhone
                    self.assertEqual(getattr(f.value, "id", ""), "asyncio", donde)
                if llamada == "info":
                    self.assertEqual([a.value for a in nodo.args], ["GasGauge"], donde)
                if llamada == "create_using_usbmux":
                    self.assertIs(claves["autopair"].value, False, donde)


class Servidor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.falso, cls.equipos = Falso(), [SimpleNamespace(serial=UDID, devid=7)]

        async def listar():
            return cls.equipos

        @asynccontextmanager
        async def abrir(_conexion):
            yield cls.falso

        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        cls.puerto = s.getsockname()[1]
        app = crear_app(cls.puerto, llave=Llave(Vigia(listar), abrir))
        cls.server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_config=None, ws="none"))
        cls.hilo = threading.Thread(target=lambda: asyncio.run(cls.server.serve(sockets=[s])), daemon=True)
        cls.hilo.start()
        while not cls.server.started:
            time.sleep(0.02)

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.hilo.join(10)

    def setUp(self):
        type(self).falso = Falso()

    def pedir(self, ruta, metodo="GET", host=None, origen=WEB):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        c.putrequest(metodo, ruta, skip_host=True)
        c.putheader("Host", host or f"127.0.0.1:{self.puerto}")
        if origen:
            c.putheader("Origin", origen)
        c.endheaders()
        r = c.getresponse()
        cuerpo = r.read()
        c.close()
        return r, json.loads(cuerpo) if cuerpo else None

    def test_origen_permitido(self):
        for origen in (WEB, "https://www.glabs-academy.com"):
            r, _ = self.pedir("/estado", origen=origen)
            self.assertEqual((r.status, r.getheader("Access-Control-Allow-Origin")), (200, origen))
            self.assertEqual((r.getheader("Vary"), r.getheader("Cache-Control")), ("Origin", "no-store"))

    def test_origen_rechazado(self):
        for origen in (None, "null", "http://glabs-academy.com", "https://glabs-academy.com.malo.com",
                       "https://malo.com", "http://localhost:3000"):  # localhost:3000 solo con --dev
            r, _ = self.pedir("/equipo", origen=origen)
            self.assertEqual((r.status, r.getheader("Access-Control-Allow-Origin")), (403, None), origen)

    def test_host(self):
        self.assertEqual(self.pedir("/estado", host=f"localhost:{self.puerto}")[0].status, 200)
        for host in ("malo.com", f"malo.com:{self.puerto}", "127.0.0.1", "127.0.0.1:1"):
            self.assertEqual(self.pedir("/estado", host=host)[0].status, 403, host)

    def test_solo_get(self):
        for metodo in ("POST", "PUT", "DELETE", "OPTIONS", "HEAD"):
            self.assertEqual(self.pedir("/estado", metodo)[0].status, 405, metodo)

    def test_estado_no_trae_series(self):
        _, d = self.pedir("/estado")
        self.assertEqual((d["estado"], d["modelo"]), ("LISTO", "iPhone14,2"))
        self.assertNotIn(SERIE, json.dumps(d))

    def test_todas_las_partes(self):
        conexiones = set()
        for ruta in ("/equipo", "/bateria", "/piezas", "/panics", f"/panic?nombre={PANIC}"):
            r, d = self.pedir(ruta)
            self.assertEqual((r.status, d["ok"], d["completa"]), (200, True, True), ruta)
            conexiones.add(d["conexion"])
        self.assertEqual(len(conexiones), 1)

    def test_cuenta_lecturas_sin_imei(self):
        with mock.patch.object(lecturas, "PAUSA_IMEI", 0):
            self.equipos[0].devid += 1  # conexión nueva: la cuenta empieza en cero
            del self.falso.valores["InternationalMobileEquipmentIdentity"]
            for previas in (0, 1):
                d = self.pedir("/equipo")[1]
                self.assertEqual((d["imei_intentos"], d["imei_lecturas_sin"]), (0, previas))
            self.falso.valores["InternationalMobileEquipmentIdentity"] = IMEI
            for _ in range(2):
                d = self.pedir("/equipo")[1]
                self.assertEqual((d["imei_intentos"], d["imei_lecturas_sin"]), (1, 2))
            self.equipos[0].devid += 1
            self.assertEqual(self.pedir("/equipo")[1]["imei_lecturas_sin"], 0)

    def test_nombre_de_panic(self):
        for nombre in ("", "../secreto", "JetsamEvent-2026.ips", "panic-full/../../x.ips", "panic-full%0Ax.ips"):
            self.assertFalse(self.pedir(f"/panic?nombre={nombre}")[1]["ok"], nombre)

    def test_sigue_vivo_despues_de_fallar(self):
        self.falso.conectado = False
        self.falso.respuestas = dict.fromkeys(("AppleSmartBattery", "IOPMPowerSource"), ConnectionError(SERIE))
        r, d = self.pedir("/bateria")
        self.assertEqual((r.status, d["estado"]), (409, "DESCONECTADO"))
        with mock.patch.object(lecturas, "capacidad_gb", side_effect=RuntimeError(SERIE)):
            r, d = self.pedir("/equipo")
        self.assertEqual(r.status, 500)
        self.assertNotIn(SERIE, json.dumps(d))
        type(self).falso = Falso()
        self.assertEqual(self.pedir("/equipo")[0].status, 200)

    def test_sin_iphone(self):
        equipos = self.equipos[:]
        self.equipos[:] = []
        try:
            self.assertEqual(self.pedir("/estado")[1]["estado"], "SIN_IPHONE")
            self.assertEqual(self.pedir("/equipo")[0].status, 409)
        finally:
            self.equipos[:] = equipos


class DeLaVentana(unittest.TestCase):
    def test_linea_de_estado(self):
        base = {"leyendo": False, "estado": "LISTO", "mensaje": "x", "nombre_comercial": "iPhone 13 Pro"}
        self.assertEqual(ventana.linea_estado(base), ("iPhone 13 Pro listo para leer.", ventana.BIEN))
        self.assertIn("no lo desconectes", ventana.linea_estado({**base, "leyendo": True})[0])
        for estado, mensaje in iphone.MENSAJES.items():
            if estado != "LISTO":
                self.assertEqual(ventana.linea_estado({"leyendo": False, "estado": estado, "mensaje": mensaje})[0], mensaje)

    def test_ayuda_del_controlador(self):
        """El enlace a Microsoft Store sale solo cuando falta el controlador de Apple."""
        raiz = ventana.tk.Tk()
        raiz.withdraw()
        try:
            v = ventana.Ventana(raiz, SimpleNamespace(abierto=False, is_alive=lambda: True))

            def ver(estado):
                r = Future()
                r.set_result({"leyendo": False, "estado": estado, "mensaje": iphone.MENSAJES[estado]})
                v._mostrar(r)
                return v.tienda.winfo_manager() == "pack"
            self.assertEqual([ver(e) for e in ("SIN_IPHONE", "SIN_CONTROLADOR", "SIN_CONTROLADOR", "LISTO")],
                             [False, True, True, False])
        finally:
            raiz.destroy()

    def test_servicio(self):
        async def listar():
            return [SimpleNamespace(serial=UDID, devid=7)]

        @asynccontextmanager
        async def abrir(_conexion):
            yield Falso()

        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        servicio = ventana.Servicio(s, Llave(Vigia(listar), abrir))
        servicio.start()
        while not servicio.abierto:
            time.sleep(0.02)
        self.assertEqual(servicio.pedir_estado().result(10)["estado"], "LISTO")
        self.assertNotIn("http://localhost:3000", servicio._servidor.config.app.origenes)  # el .exe nunca es de desarrollo
        servicio.cerrar()
        self.assertFalse(servicio.is_alive())


class Desarrollo(unittest.TestCase):
    def test_dev(self):
        self.assertIn("http://localhost:3000", crear_app(dev=True).origenes)
        self.assertNotIn("http://localhost:3000", crear_app().origenes)


if __name__ == "__main__":
    unittest.main()
