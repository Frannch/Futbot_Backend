# Mini contrato de API: usuarios

## Consultar perfil privado

- **Método:** `GET`
- **Ruta:** `/api/users/{id}`
- **Autenticación:** JWT Bearer.
- **Acceso:** solo el usuario autenticado puede consultar su propio perfil.

La respuesta incluye `id`, `username`, `email` y `club_photo`. Este último es la
ruta pública del escudo del club, por ejemplo `/static/uploads/escudo.jpg`; vale
`null` si el usuario todavía no tiene club. Para mostrar la imagen, el frontend
debe resolver esa ruta contra el origen del backend.
