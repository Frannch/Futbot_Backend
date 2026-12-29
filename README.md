# ⚽ Futbot — Backend (API del juego de gestión de clubes)

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white)
![SQLite](https://img.shields.io/badge/Base_de_datos-SQLite-003B57?logo=sqlite&logoColor=white)
![WebSockets](https://img.shields.io/badge/Tiempo_real-WebSockets-333333)

## 📖 Descripción general

API de **Futbot**, una aplicación multijugador en la que cada usuario administra
un club de fútbol, configura su táctica y participa en amistosos y ligas. El
backend ofrece endpoints REST para las operaciones del juego y WebSockets para
actualizar partidos y ligas en tiempo real.

## ✨ Funcionalidades principales

* **Cuentas y autenticación:** registro e inicio de sesión con JWT, verificación
  de correo electrónico y recuperación de contraseña.
* **Gestión de clubes:** creación de clubes, administración de jugadores y
  configuración de comportamientos tácticos.
* **Amistosos:** solicitudes, convocatorias y seguimiento de partidos.
* **Ligas:** creación de ligas públicas o privadas, inscripción de clubes,
  convocatorias, fixture y tabla de posiciones.
* **Partidos en vivo:** actualizaciones mediante WebSockets para el listado de
  partidos y el detalle de cada partido.

## 🛠️ Stack tecnológico

* **API:** Python, FastAPI y Pydantic
* **Persistencia:** SQLAlchemy y SQLite (`usuarios.db`)
* **Autenticación:** JWT y contraseñas con hash
* **Tiempo real:** WebSockets
* **Correo electrónico:** FastAPI-Mail y SMTP
* **Pruebas:** pytest y pytest-cov

## 🚀 Cómo ejecutarlo localmente

### Requisitos previos

* Python 3.12 o superior
* Git

### Windows (PowerShell)

Desde la raíz del proyecto, prepara el entorno e instala las dependencias:

```powershell
.\setup.ps1
```

Configura las variables en `.env` si necesitás cambiar los valores de desarrollo
o habilitar el envío real de correos. Luego inicia la API:

```powershell
.\start.ps1
```

El script de inicio también ejecuta la preparación del entorno si hace falta.

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
python -m fastapi dev app/main.py
```

La API queda disponible en `http://127.0.0.1:8000`. La documentación
interactiva de endpoints está en `http://127.0.0.1:8000/docs`.

## ⚙️ Configuración

`setup.ps1` crea `.venv`, instala `requirements.txt` y copia `.env.example` a
`.env` si todavía no existe. Las variables principales para correo y enlaces
son:

| Variable | Descripción |
| --- | --- |
| `MAIL_USERNAME` | Cuenta SMTP utilizada para enviar correos. |
| `MAIL_PASSWORD` | Contraseña o contraseña de aplicación SMTP. |
| `MAIL_FROM` | Dirección que figura como remitente. |
| `MAIL_SERVER` | Servidor SMTP; el ejemplo usa Gmail. |
| `MAIL_PORT` | Puerto SMTP; el ejemplo usa `587`. |
| `MAIL_SUPPRESS_SEND` | Con valor `1`, no se envían correos reales. |
| `VERIFICACION_EMAIL_ACTIVA` | Con valor `1`, se requiere verificar el correo para iniciar sesión. |
| `BACKEND_URL` | URL base del backend usada en enlaces de correo. |
| `FRONTEND_URL` | URL del frontend a la que apuntan los enlaces de correo. |

El ejemplo está preparado para desarrollo: suprime el envío de correos y
requiere verificación de cuenta. Para probar sin verificar cuentas, se puede
poner `VERIFICACION_EMAIL_ACTIVA=0` en `.env`.

La base de datos SQLite se crea en `usuarios.db`. Al iniciar, la aplicación crea
las tablas que falten; no elimina las tablas existentes.

Las imágenes de los escudos se sirven desde `/static/uploads/`. El backend
devuelve esa ruta en el campo `escudo` de los clubes enviados por WebSocket;
el frontend debe combinarla con el origen del backend al mostrarla.

## 🔌 WebSockets

Entre los canales disponibles están:

* `/websocket/partidos-en-vivo`: listado de partidos en vivo.
* `/websocket/partidos/{id_partido}`: actualizaciones de un partido.
* `/ws/ligas` y `/ws/ligas/{id_liga}`: eventos de ligas.
* `/ws/{user_id}` y `/ws/mis-partidos-activos`: eventos y partidos activos de
  amistosos.

Consultá la documentación interactiva de FastAPI y el frontend para los detalles
de conexión, autenticación y formato de los mensajes.

El contrato incremental del canal de observación de partidos está en
[`docs/api/partidos.md`](docs/api/partidos.md).
El perfil de usuario y el campo `club_photo` se describen en
[`docs/api/usuarios.md`](docs/api/usuarios.md).

El plan paso a paso para reorganizar la arquitectura está en
[`docs/refactor-checklist.md`](docs/refactor-checklist.md).

## 🧪 Tests

Con el entorno virtual activado, ejecutá la suite con cobertura:

```bash
python -m pytest --cov=app
```
