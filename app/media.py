def url_imagen_publica(ruta: str) -> str:
    if ruta.startswith(("http://", "https://")):
        return ruta
    return "/" + ruta.replace("\\", "/").lstrip("/")
