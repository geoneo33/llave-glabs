# Llave GLABS

Programa para Windows que lee un iPhone conectado por USB y le entrega los datos a la página de [GLABS Academy](https://glabs-academy.com). Es para técnicos de reparación: ayuda a ver el estado de la batería, la carga, las piezas y los reportes de fallas (*panic*).

**Solo lectura:** no empareja, no borra, no reinicia y no cambia nada en el iPhone.

> **In English:** Windows tool for repair technicians. It reads diagnostics from a USB-connected iPhone that already trusts the PC (battery, charging, part serial numbers, panic logs) and serves them, read-only, on `127.0.0.1:47653` to the GLABS Academy website. It never pairs, writes, erases or restarts the device, and it does not bypass any security feature. GPL-3.0.

## Descargar

En [Releases](https://github.com/geoneo33/llave-glabs/releases). Es un solo archivo `.exe` para Windows 10 y 11 de 64 bits: se abre con doble clic, sin instalar nada y sin permisos de administrador. Descárgalo solo de ahí y compara su huella con la que publica la Release:

```powershell
Get-FileHash .\LlaveGLABS-0.3.0.exe
```

La página que muestra y guarda las lecturas (`glabs-academy.com/diagnostico/llave`) pide una cuenta gratuita de GLABS Academy, que se activa cuando la aprobamos. Guardar las lecturas está en beta: el acceso se solicita en esa misma página.

### Avisos de Windows

- **"Windows protegió su PC" (SmartScreen):** sale con programas nuevos o sin firma. Primero compara la huella; si coincide, toca "Más información" y "Ejecutar de todas formas".
- **Control Inteligente de Aplicaciones (Smart App Control), en Windows 11:** si está activado, **bloquea las versiones sin firma digital** y no da opción de abrirlas. **No lo desactives por este programa:** espera una versión firmada. Cada Release dice si está firmada. Ver [Code signing policy](CODE_SIGNING.md).

## Antes de usarla: el controlador de Apple

Windows necesita el controlador de Apple para ver el iPhone. Si la Llave dice que falta:

1. Instala **[Dispositivos de Apple](https://apps.microsoft.com/detail/9NP83LWLPZ9K)** desde Microsoft Store. Es la opción recomendada: es la aplicación oficial de Apple, viene firmada y Control Inteligente de Aplicaciones no la bloquea.
2. **Desconecta y vuelve a conectar el iPhone.** Sin este paso puede seguir sin aparecer.
3. Desbloquea el iPhone, ábrelo con Dispositivos de Apple y toca **Confiar**. La Llave nunca empareja por su cuenta.

También sirve el controlador que instalan iTunes o 3uTools, si ya los usas.

## Qué lee

| Parte | Datos |
|---|---|
| Equipo | Modelo, versión de iOS, número de serie, IMEI, MEID, firmware y estado del módem, capacidad y código de color |
| Batería y carga | Salud, ciclos, temperatura, voltaje, corriente, cargador y puerto |
| Piezas | Números de serie de batería, panel, cristal, cámaras, sensores y otras piezas, si el iPhone los da |
| Panic | Lista de reportes `panic-full` y el texto del que se elija |

No entrega el nombre del iPhone, el número de teléfono, el UDID, el ICCID ni las direcciones MAC. No lee fotos, mensajes, contactos ni aplicaciones. Más en [PRIVACIDAD.md](PRIVACIDAD.md).

## Cómo funciona

Mientras la ventana está abierta, la Llave atiende en `http://127.0.0.1:47653`:

- Escucha **solo en esta PC**: nadie de la red ni de internet puede conectarse.
- Acepta **solo peticiones GET** que vengan de `https://glabs-academy.com` o `https://www.glabs-academy.com`. Por eso, abrir la dirección directo en el navegador da "Origen no permitido": es lo correcto.
- No envía nada a internet por su cuenta y no guarda archivos ni registros. Al cerrar la ventana, se cierra.

| Ruta | Qué da |
|---|---|
| `/estado` | Versión y estado: `LISTO`, `SIN_CONTROLADOR`, `SIN_IPHONE`, `VARIOS`, `BLOQUEADO`, `NO_CONFIA`, `NO_ES_IPHONE`, `NO_RESPONDE` |
| `/equipo`, `/bateria`, `/piezas`, `/panics` | Cada parte de la lectura |
| `/panic?nombre=…` | Un reporte panic |

Si el iPhone no se puede leer, responde 409 con `estado` y `mensaje`.

### Cómo se calculan la salud y la carga

- **Salud** = `NominalChargeCapacity` ÷ `DesignCapacity`. Dato secundario: `AppleRawMaxCapacity` ÷ `DesignCapacity`.
- **Cargando** solo si `IsCharging` es sí, y `Amperage` y `SystemPowerIn` son mayores que 0. `IsCharging` solo no basta.
- Recién conectado, el iPhone puede decir que no carga aunque sí lo haga: espera 2 minutos.
- Que una pieza tenga serie no prueba que sea la original.

## Quitarla

No se instala ni toca el registro de Windows. Cierra la ventana y borra el `.exe`. Si existe la carpeta `C:\Users\<tu usuario>\.pymobiledevice3` y ningún otro programa la usa, también puedes borrarla.

## Compilar

Con Windows de 64 bits y Python 3.14.7, en PowerShell:

```powershell
git clone https://github.com/geoneo33/llave-glabs
cd llave-glabs
python -m venv venv
.\venv\Scripts\python.exe -m pip install --require-hashes -r requirements-bloqueo.txt
.\venv\Scripts\python.exe pruebas.py                                              # sin iPhone
.\venv\Scripts\python.exe -m PyInstaller --clean --noconfirm llave-glabs.spec     # queda en dist\
.\venv\Scripts\python.exe comprobar_exe.py dist\LlaveGLABS-0.3.0.exe              # lo abre y lo cierra
```

Tu `.exe` no tendrá la misma huella que el oficial: la compilación guarda fechas y rutas. Los oficiales los compila [GitHub Actions](.github/workflows/version.yml) desde este código.

Sin compilar:

```powershell
.\venv\Scripts\python.exe ventana.py            # la ventana
.\venv\Scripts\python.exe llave.py --probar     # resumen en la consola, con las series tapadas
.\venv\Scripts\python.exe llave.py --dev        # acepta también http://localhost:3000, para desarrollo
```

### Cambiar una librería

Cambia la versión en `requirements.txt` o `requirements-compilar.txt`, vuelve a generar `requirements-bloqueo.txt` con la huella de cada librería (`pip install --dry-run --ignore-installed --report reporte.json -r requirements-compilar.txt` las da), corre las pruebas, compila, abre el `.exe` y lee un iPhone de verdad. Luego actualiza la lista con `python licencias.py --tabla`.

### Sacar una versión

1. Cambia `VERSION` en `servidor.py`, agrega la sección de esa versión en [NOVEDADES.md](NOVEDADES.md) y sube los cambios a `main`.
2. Crea la etiqueta con ese número (`v0.3.0`). GitHub prueba, compila y deja una Release **en borrador**, con el texto y la huella ya puestos.
3. Descarga ese `.exe`, pruébalo con un iPhone y publica el borrador.

## Code signing policy

Planeamos solicitar la firma gratuita de SignPath Foundation. Las versiones actuales no están firmadas. Ver [CODE_SIGNING.md](CODE_SIGNING.md).

## Licencia

[GPL-3.0](LICENSE), sin garantía. Copyright © 2026 GLABS Academy. Usa [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) (GPL-3.0) y otras librerías: lista, licencias y código fuente en [DEPENDENCIAS.md](DEPENDENCIAS.md).

Este proyecto no está afiliado a Apple Inc. ni a Microsoft. iPhone, iTunes y Windows son marcas de sus dueños.
