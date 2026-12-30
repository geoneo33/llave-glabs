"""Convierte lo que responde el iPhone en datos pequeños y claros. No abre conexiones.

Cada consulta va aislada y con tiempo límite: si una falla, se anota y se sigue con las demás.
"""
import asyncio
import json
import math
import re
import time

ESPERA_CONSULTA = 20  # segundos máximos por consulta
ESPERA_LECTURA = 60   # segundos máximos por parte (equipo, batería, piezas...)
INTENTOS_IMEI = 3     # veces que se pide el IMEI, contando la primera
PAUSA_IMEI = 3        # segundos entre un intento y otro
MAX_PANICS = 50
MAX_PANIC_STRING = 60_000
MAX_REPORTE = 10 * 1024 * 1024
ENTERO_JS = 2**53 - 1  # un entero mayor pierde cifras en el navegador

IDENTIDAD = ("SerialNumber", "InternationalMobileEquipmentIdentity", "InternationalMobileEquipmentIdentity2",
             "MobileEquipmentIdentifier", "UniqueDeviceID", "UniqueChipID", "MLBSerialNumber",
             "IntegratedCircuitCardIdentity", "IntegratedCircuitCardIdentity2", "PhoneNumber", "WiFiAddress",
             "BluetoothAddress", "EthernetAddress", "DeviceName", "WirelessBoardSerialNumber")
CLAVE_SECRETA = re.compile(
    r"serial|idsn|nonce|signature|barcode|imei|meid|iccid|udid|ecid|uniquedevice|mlb|macaddress|manufacturerdata"
    r"|uuid|devicename|phonenumber|(^|[^a-z])sn$", re.I)
TEXTO_SERIE = re.compile(r"(?<![A-Za-z0-9])(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{10,}(?![A-Za-z0-9])"
                         r"|(?<![A-Za-z0-9])[0-9a-fA-F]{20,}(?![A-Za-z0-9])|(?<!\d)\d{14,}(?!\d)")
OCULTO = "(oculto)"


class Consultas:
    """Pide cosas al iPhone, una por una, y anota cómo le fue a cada una en `fuentes`."""

    def __init__(self, fuente, total=ESPERA_LECTURA, cada=ESPERA_CONSULTA):
        self.fuente = fuente
        self.fuentes = {}
        self._cada = cada
        self._fin = time.monotonic() + total
        self._desconectado = False

    async def pedir(self, nombre, consulta):
        """Devuelve el dato o None. `consulta` es una función sin argumentos que devuelve la corrutina."""
        queda = self._fin - time.monotonic()
        if self._desconectado:
            self.fuentes[nombre] = "DESCONECTADO"
        elif queda <= 0:
            self.fuentes[nombre] = "SIN_TIEMPO"
        else:
            try:
                dato = await asyncio.wait_for(consulta(), min(self._cada, queda))
                self.fuentes[nombre] = "OK" if dato else "VACIO"
                return dato or None
            except Exception as e:
                # Solo el tipo de error: el mensaje puede traer datos del equipo
                self.fuentes[nombre] = "SIN_TIEMPO" if isinstance(e, TimeoutError) else f"ERROR {type(e).__name__}"
                if not await self.fuente.sigue_conectado():
                    self._desconectado = True
                    self.fuentes[nombre] = "DESCONECTADO"
        return None

    @property
    def desconectado(self):
        return self._desconectado

    @property
    def completa(self):
        return all(r in ("OK", "VACIO") for r in self.fuentes.values())

    @property
    def algo(self):
        return any(r in ("OK", "VACIO") for r in self.fuentes.values())


# ── Valores ──────────────────────────────────────────────────────────────────

def numero(v):
    """Número apto para JSON y para el navegador. Los negativos pueden llegar como 64 bits sin signo."""
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        if 2**63 <= v < 2**64:
            v -= 2**64
        return v if abs(v) <= ENTERO_JS else str(v)
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    return None


def simple(v):
    """Número, sí/no o texto corto; lo demás es None."""
    if isinstance(v, (bool, int, float)):
        return numero(v)
    if isinstance(v, str):
        return v.replace("\x00", "").strip()[:120] or None
    return None


def serie(v):
    """(estado, texto) de un número de serie. Solo OK trae texto."""
    if v is None:
        return "NO_APARECE", None
    if isinstance(v, str):
        try:
            v = v.encode("latin-1")  # un panel vacío puede llegar como texto 'ÿÿÿÿ'
        except UnicodeEncodeError:
            return "ILEGIBLE", None
    elif not isinstance(v, bytes):
        v = str(v).encode()
    limpio = v.strip(b"\x00\xff \t\r\n")
    if not limpio or set(limpio) <= {0x00, 0xFF, 0x20, 0x30}:
        return "VACIA", None
    if len(limpio) > 300 or not all(32 <= b < 127 for b in limpio):
        return "ILEGIBLE", None
    return "OK", limpio.decode("ascii")


def conocidos(valores):
    """Números que identifican al equipo o al cliente, del más largo al más corto."""
    return sorted({str(valores[k]) for k in IDENTIDAD if len(str(valores.get(k) or "")) >= 4}, key=len, reverse=True)


def quitar(texto, secretos):
    for s in secretos:
        texto = re.sub(re.escape(s), OCULTO, texto, flags=re.I)
    return texto


def _crudo(clave, v, secretos):
    if isinstance(v, bool) or v is None:
        return v
    if CLAVE_SECRETA.search(clave):
        # Interesa saber si traía dato, no cuál
        return "(sin dato)" if serie(v)[0] == "VACIA" else OCULTO
    if isinstance(v, bytes):
        if v and (set(v) <= {0xFF} or set(v) <= {0}):
            return "(sin dato)"
        return f"(binario, {len(v)} bytes)"  # puede llevar series dentro: nunca se manda
    if isinstance(v, (int, float)):
        return OCULTO if str(v) in secretos else numero(v)
    texto = str(v).replace("\x00", "")
    return TEXTO_SERIE.sub(OCULTO, quitar(texto, secretos))[:200]


def aplanar(obj, secretos, ruta="", clave=""):
    """Diccionario anidado -> {ruta: valor}, sin series. Si el padre es secreto, el hijo también."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "IOReportLegend":  # etiquetas internas, no lecturas
                continue
            hija = f"{clave}.{k}" if CLAVE_SECRETA.search(clave) else str(k)
            out.update(aplanar(v, secretos, f"{ruta}/{k}" if ruta else str(k), hija))
        return out or ({ruta: "(vacio)"} if ruta else {})
    if isinstance(obj, (list, tuple)):
        if not obj:
            return {ruta: "(vacio)"}
        if all(isinstance(x, (int, float)) for x in obj):
            return {ruta: [_crudo(clave, x, secretos) for x in obj[:64]]}
        out = {}
        for i, v in enumerate(obj[:32]):
            out.update(aplanar(v, secretos, f"{ruta}[{i}]", clave))
        return out
    return {ruta: _crudo(clave, obj, secretos)}


def buscar_todo(obj, prueba):
    """(clave, valor) de todos los campos, a cualquier nivel, cuya clave cumple `prueba`."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (dict, list, tuple)):
                yield from buscar_todo(v, prueba)
            elif prueba(str(k)):
                yield str(k), v
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from buscar_todo(v, prueba)


# ── Equipo ───────────────────────────────────────────────────────────────────

CAPACIDADES = (16, 32, 64, 128, 256, 512, 1024, 2048, 4096)


def capacidad_gb(total_bytes):
    if not isinstance(total_bytes, int) or total_bytes <= 0:
        return None
    gb = total_bytes / 1e9
    # 1 TB se reporta como 1000 GB: se acepta un margen de 10 %
    return next((c for c in CAPACIDADES if gb <= c * 1.1), None)


def _identificador(v):
    estado, texto = serie(v)
    return texto if estado == "OK" else None


async def _esperar_imei(fuente, c):
    """A veces el iPhone responde todo menos el IMEI (visto en un 12 Pro Max) y al rato sí lo da: se vuelve a pedir.

    Devuelve en qué intento llegó (1 = venía al conectar), 0 si no llegó o None si el iPhone se desconectó.
    """
    for intento in range(1, INTENTOS_IMEI + 1):
        if intento > 1:
            await asyncio.sleep(PAUSA_IMEI)
            await c.pedir("IMEI", fuente.releer)
        if _identificador(fuente.valores.get("InternationalMobileEquipmentIdentity")):
            return intento
        if c.desconectado:
            return None
    c.fuentes["IMEI"] = "NO_LLEGO"
    return 0


async def leer_equipo(fuente, c):
    imei_intentos = await _esperar_imei(fuente, c)
    v = fuente.valores
    disco = await c.pedir("com.apple.disk_usage", lambda: fuente.dominio("com.apple.disk_usage")) or {}
    version, compilacion = simple(v.get("ProductVersion")), simple(v.get("BuildVersion"))
    return {
        "modelo": simple(v.get("ProductType")),
        "nombre_comercial": simple(fuente.nombre_comercial),
        "numero_modelo": " ".join(x for x in (simple(v.get("ModelNumber")), simple(v.get("RegionInfo"))) if x) or None,
        "ios": f"{version} ({compilacion})" if version and compilacion else version,
        "serie": _identificador(v.get("SerialNumber")),
        "imei": _identificador(v.get("InternationalMobileEquipmentIdentity")),
        "imei2": _identificador(v.get("InternationalMobileEquipmentIdentity2")),
        "meid": _identificador(v.get("MobileEquipmentIdentifier")),
        "imei_intentos": imei_intentos,
        # None = el módem no respondió: también es un dato
        "modem_firmware": simple(v.get("BasebandVersion")),
        "modem_estado": simple(v.get("BasebandStatus")),
        "capacidad_gb": capacidad_gb(disco.get("TotalDiskCapacity")),
        # Solo llega un código: falta una tabla comprobada para traducirlo
        "color_codigo": simple(v.get("DeviceEnclosureColor")) or simple(v.get("DeviceColor")),
    }


# ── Batería ──────────────────────────────────────────────────────────────────

# Se buscan en el nivel principal y, si no están, en BatteryData: cambia según el modelo
CAMPOS_BATERIA = ("BatteryInstalled", "CycleCount", "DesignCapacity", "AppleRawMaxCapacity", "NominalChargeCapacity",
                  "AppleRawCurrentCapacity", "CurrentCapacity", "Temperature", "VirtualTemperature", "Voltage",
                  "AppleRawBatteryVoltage", "Amperage", "InstantAmperage", "IsCharging", "FullyCharged",
                  "ExternalConnected", "AppleRawExternalConnected", "TimeRemaining", "BatteryCellDisconnectCount",
                  "PermanentFailureStatus", "GasGaugeFirmwareVersion", "UpdateTime")
CAMPOS_ADAPTADOR = ("Description", "Watts", "AdapterVoltage", "Current", "FamilyCode", "IsWireless")
CAMPOS_CARGADOR = ("ChargingCurrent", "ChargingVoltage", "NotChargingReason", "ChargerInhibitReason",
                   "SlowChargingReason")
CAMPOS_ENERGIA = ("SystemPowerIn", "SystemVoltageIn", "SystemCurrentIn", "BatteryPower")
CAMPOS_PUERTO = ("ConnectionActive", "ConnectionCount", "IOAccessoryDetect", "IOAccessoryUSBConnectString",
                 "IOAccessoryUSBPower", "IOAccessoryPowerReady", "IOAccessoryUSBChargingVoltage",
                 "IOAccessoryUSBCurrentLimit")


def _dict(v):
    return v if isinstance(v, dict) else {}


def _campos(origen, nombres):
    return {n: simple(origen.get(n)) for n in nombres}


def porcentaje(parte, total):
    validos = all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in (parte, total))
    return round(100 * parte / total, 1) if validos else None


def _medida(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def estado_carga(valores, adaptador, energia):
    """¿Carga de verdad? IsCharging solo no basta: puede decir "sí" con la corriente en negativo."""
    conectado = valores.get("ExternalConnected")
    corriente, entrada = _medida(valores.get("Amperage")), _medida(energia.get("SystemPowerIn"))
    if conectado is False:
        estado = "SIN_CONECTAR"
    elif conectado is not True or corriente is None:
        estado = "SIN_DATOS"
    elif corriente <= 0:
        estado = "COMPLETA" if valores.get("FullyCharged") is True else "NO_CARGA"
    elif valores.get("IsCharging") is True and entrada is not None and entrada > 0:
        estado = "CARGANDO"
    else:
        estado = "SIN_CONFIRMAR"  # la corriente es positiva, pero los otros datos no lo respaldan
    descripcion = str(adaptador.get("Description") or "").strip().lower()
    return {"estado": estado, "usb_de_pc": conectado is True and descripcion == "usb host"}


async def leer_bateria(fuente, c):
    bat = _dict(await c.pedir("AppleSmartBattery", lambda: fuente.ioreg(ioclass="AppleSmartBattery")))
    if not bat:
        bat = _dict(await c.pedir("IOPMPowerSource", lambda: fuente.ioreg(ioclass="IOPMPowerSource")))
    interno = _dict(bat.get("BatteryData"))
    paquete = {}
    if bat.get("Temperature", interno.get("Temperature")) is None:
        # Los iOS más nuevos mueven la temperatura a otra parte
        paquete = _dict(await c.pedir("AppleSmartBatteryPack", lambda: fuente.ioreg(ioclass="AppleSmartBatteryPack")))
    medidor = _dict(await c.pedir("GasGauge", fuente.medidor))
    dominio = _dict(await c.pedir("com.apple.mobile.battery", lambda: fuente.dominio("com.apple.mobile.battery")))
    autentica = _dict(await c.pedir("AppleBatteryAuth", lambda: fuente.ioreg(ioclass="AppleBatteryAuth")))

    puertos = {"Port-Lightning": _dict(await c.pedir("Port-Lightning", lambda: fuente.ioreg(name="Port-Lightning")))}
    if not puertos["Port-Lightning"]:
        # iPhone 15 en adelante: nombre supuesto, sin comprobar
        puertos["Port-USB-C"] = _dict(await c.pedir("Port-USB-C", lambda: fuente.ioreg(name="Port-USB-C")))
    puertos["Port-Inductive"] = _dict(await c.pedir("Port-Inductive", lambda: fuente.ioreg(name="Port-Inductive")))
    cable = next((n for n in ("Port-Lightning", "Port-USB-C") if puertos.get(n)), None)

    juntos = {**_dict(paquete.get("BatteryData")), **interno, **{k: v for k, v in bat.items() if v is not None}}
    valores = _campos(juntos, CAMPOS_BATERIA)
    valores["HasBattery"] = simple(dominio.get("HasBattery"))
    valores["GasGaugeCapability"] = simple(dominio.get("GasGaugeCapability"))
    estado_serie, texto_serie = serie(juntos.get("Serial"))

    adaptador = _campos(_dict(bat.get("AdapterDetails")), CAMPOS_ADAPTADOR)
    energia = _campos(_dict(bat.get("PowerTelemetryData")), CAMPOS_ENERGIA)
    secretos = conocidos(fuente.valores)
    crudo = {n: aplanar(d, secretos) for n, d in (
        ("AppleSmartBattery", bat), ("AppleSmartBatteryPack", paquete), ("GasGauge", medidor),
        ("com.apple.mobile.battery", dominio), ("AppleBatteryAuth", autentica), *puertos.items()) if d}
    return {
        "serie": {"estado": estado_serie, "serie": texto_serie},
        # Salud = NominalChargeCapacity / DesignCapacity: es la que coincide con 3uTools
        "salud": porcentaje(valores["NominalChargeCapacity"], valores["DesignCapacity"]),
        # Dato secundario = AppleRawMaxCapacity / DesignCapacity
        "salud_cruda": porcentaje(valores["AppleRawMaxCapacity"], valores["DesignCapacity"]),
        "carga": estado_carga(valores, adaptador, energia),
        "valores": valores,
        "adaptador": adaptador,
        "cargador": _campos(_dict(bat.get("ChargerData")), CAMPOS_CARGADOR),
        "energia": energia,
        "puerto": {"nombre": cable, **_campos(puertos.get(cable) or {}, CAMPOS_PUERTO)},
        "crudo": crudo,
    }


# ── Piezas ───────────────────────────────────────────────────────────────────

CAMARAS = {
    "BackCameraModuleSerialNumString": "Cámara trasera principal",
    "BackSuperWideCameraModuleSerialNumString": "Cámara ultra gran angular",
    "BackTeleCameraModuleSerialNumString": "Teleobjetivo",
    "FrontCameraModuleSerialNumString": "Cámara frontal",
    "FrontIRCameraModuleSerialNumString": "Cámara infrarroja (Face ID)",
    "FrontIRStructuredLightProjectorSerialNumString": "Proyector de puntos (Face ID)",
}
PANTALLA = {
    "raw-panel-serial-number": "Panel de pantalla",
    "coverglass-serial-number": "Cristal",
}
# Estos campos traen varias partes unidas por "+": la primera es la serie de la pieza
CON_PARTES = tuple(PANTALLA)
# Piezas que se nombran si aparecen, pero que no se esperan en todos los modelos
OTRAS = {"ambient-light-sensor-serial-num": "Sensor de luz"}
# Las mismas cámaras, de otra fuente: solo se muestran si la principal no se pudo leer
CAMARAS_REPETIDAS = {
    "BackCameraSerialNumber": "BackCameraModuleSerialNumString",
    "BackSuperWideCameraSerialNumber": "BackSuperWideCameraModuleSerialNumString",
    "BackTeleCameraSerialNumber": "BackTeleCameraModuleSerialNumString",
    "FrontCameraSerialNumber": "FrontCameraModuleSerialNumString",
    "FrontIRCameraSerialNumber": "FrontIRCameraModuleSerialNumString",
}
# El nombre cambia según el modelo; H13 respondió en el 12 Pro Max y el 13 Pro
CONTROLADORES_CAMARA = ("AppleH13CamIn", "AppleH16CamIn", "AppleH10CamIn")


def _piezas_de(datos, esperadas, respondio, secretos):
    """Las piezas esperadas (aunque no aparezcan) y cualquier otra serie que traiga la misma fuente.

    Devuelve también {campo: valor completo} de los campos que se mostraron recortados.
    """
    halladas = {}
    for campo, valor in buscar_todo(datos, lambda k: "serial" in k.lower()):
        # Un mismo campo puede repetirse: gana el que sí trae número
        if campo not in halladas or serie(halladas[campo])[0] != "OK":
            halladas[campo] = valor
    piezas, completos = [], {}
    for campo in [*esperadas, *sorted(k for k in halladas if k not in esperadas)]:
        estado, texto = serie(halladas.get(campo)) if respondio else ("NO_RESPONDE", None)
        if campo in CON_PARTES and texto and "+" in texto:
            completos[campo] = texto
            estado, texto = serie(texto.split("+")[0])
        if campo not in esperadas and texto in secretos:
            continue  # es la serie del equipo, no de una pieza
        nombre = esperadas.get(campo) or OTRAS.get(campo)
        if campo in CAMARAS_REPETIDAS:
            nombre = f"{CAMARAS[CAMARAS_REPETIDAS[campo]]} (otra fuente)"
        piezas.append({"pieza": nombre, "campo": campo, "estado": estado, "serie": texto})
    return piezas, completos


async def leer_piezas(fuente, c):
    secretos = conocidos(fuente.valores)
    bat = _dict(await c.pedir("AppleSmartBattery", lambda: fuente.ioreg(ioclass="AppleSmartBattery")))
    camaras = None
    for clase in CONTROLADORES_CAMARA:
        camaras = await c.pedir(clase, lambda clase=clase: fuente.ioreg(ioclass=clase))
        if camaras:
            break
    pantalla = await c.pedir("product", lambda: fuente.ioreg(name="product"))

    estado_bat, serie_bat = serie(bat.get("Serial") or _dict(bat.get("BatteryData")).get("Serial")) \
        if bat else ("NO_RESPONDE", None)
    estado_placa, serie_placa = serie(fuente.valores.get("MLBSerialNumber"))
    de_pantalla, completos = _piezas_de(pantalla, PANTALLA, bool(pantalla), secretos)
    de_camaras, _ = _piezas_de(camaras, CAMARAS, bool(camaras), secretos)
    piezas = [
        {"pieza": "Batería", "campo": "Serial", "estado": estado_bat, "serie": serie_bat},
        {"pieza": "Placa lógica", "campo": "MLBSerialNumber", "estado": estado_placa, "serie": serie_placa},
        *de_pantalla,
        *de_camaras,
    ]
    leidas = {p["campo"] for p in piezas if p["estado"] == "OK"}
    repetidas = [p for p in piezas if CAMARAS_REPETIDAS.get(p["campo"]) in leidas]
    return {
        "piezas": [p for p in piezas if p not in repetidas],
        # Cámaras ocultas: solo cómo venían. Panel y cristal: el valor completo, con todas sus partes
        "crudo": {**completos, **{p["campo"]: p["estado"] for p in repetidas}},
    }


# ── Panics ───────────────────────────────────────────────────────────────────

NOMBRE_PANIC = re.compile(r"panic-full[A-Za-z0-9._+-]{0,120}")
FECHA_NOMBRE = re.compile(r"(\d{4}-\d\d-\d\d)-(\d\d)(\d\d)(\d\d)")


def _solo_panics(rutas):
    """{nombre: ruta}, del más nuevo al más viejo. Un nombre raro no entra."""
    hallados = {}
    for ruta in rutas or []:
        nombre = str(ruta).rsplit("/", 1)[-1]
        if NOMBRE_PANIC.fullmatch(nombre) and ".ips" in nombre:
            hallados.setdefault(nombre, ruta)
    orden = sorted(hallados, key=lambda n: (m.group() if (m := FECHA_NOMBRE.search(n)) else "", n), reverse=True)
    return {n: hallados[n] for n in orden[:MAX_PANICS]}


def _fecha_del_nombre(nombre):
    m = FECHA_NOMBRE.search(nombre)
    return f"{m[1]} {m[2]}:{m[3]}:{m[4]}" if m else None


async def leer_panics(fuente, c):
    rutas = await c.pedir("reportes", fuente.reportes)
    return {"panics": [{"nombre": n, "fecha": _fecha_del_nombre(n)} for n in _solo_panics(rutas)]}


def interpretar_panic(contenido, secretos):
    """product, os_version, fecha y panicString de un .ips. None si no trae panicString."""
    texto = contenido.decode("utf-8", "replace")
    cabecera, _, resto = texto.partition("\n")

    def como_json(t):
        try:
            return _dict(json.loads(t))
        except ValueError:
            return {}

    primero, cuerpo = como_json(cabecera), como_json(resto)
    if not cuerpo:  # archivo cortado (el iPhone se apagó al escribirlo): se rescata lo que se pueda
        for campo in ("product", "date", "panicString"):
            m = re.search(rf'"{campo}"\s*:\s*("(?:\\.|[^"\\])*")', resto)
            if m:
                try:
                    cuerpo[campo] = json.loads(m[1], strict=False)
                except ValueError:
                    pass
    panic = cuerpo.get("panicString")
    if not isinstance(panic, str) or not panic.strip():
        return None
    panic = quitar(panic.replace("\x00", ""), secretos)
    return {
        "product": simple(cuerpo.get("product")),
        "os_version": simple(primero.get("os_version")),
        "fecha": simple(cuerpo.get("date")) or simple(primero.get("timestamp")),
        "panicString": panic[:MAX_PANIC_STRING],
        "recortado": len(panic) > MAX_PANIC_STRING,
    }


async def leer_panic(fuente, c, nombre):
    """Un panic por su nombre. Solo se aceptan nombres que estén en la lista del iPhone."""
    rutas = _solo_panics(await c.pedir("reportes", fuente.reportes))
    if nombre not in rutas:
        return {"panic": None, "motivo": "Ese panic no está en el iPhone."}
    contenido = await c.pedir("reporte", lambda: fuente.reporte(rutas[nombre], MAX_REPORTE))
    if not contenido:
        return {"panic": None, "motivo": "No se pudo leer ese panic."}
    leido = interpretar_panic(contenido, conocidos(fuente.valores))
    if not leido:
        return {"panic": None, "motivo": "El archivo no trae el texto del panic."}
    return {"panic": {"nombre": nombre, **leido}}
