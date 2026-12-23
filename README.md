# Backend de Futbot

Se necesita Python 3.12 o superior.

## Windows (PowerShell)

La primera vez, desde la raíz del proyecto:

```powershell
.\setup.ps1
```

Para iniciar el backend (también prepara el entorno si hace falta):

```powershell
.\start.ps1
```

La API queda disponible en `http://127.0.0.1:8000` y la documentación en
`http://127.0.0.1:8000/docs`. `setup.ps1` crea `.venv`, instala
`requirements.txt` y crea `.env` desde `.env.example` si todavía no existe.

**Aviso:** al iniciar, `app/main.py` elimina y recrea las tablas de la base de
datos. `start.ps1` pide confirmación antes de hacerlo; no continúes si necesitas
conservar los datos actuales.

## Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
python -m fastapi dev app/main.py
```

## Tests

Con el entorno activado:

```bash
python -m pytest --cov=app
```
