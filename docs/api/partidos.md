# Mini contrato de API: partidos

## Observar un partido en vivo

- **Transporte:** WebSocket
- **Ruta:** `/websocket/partidos/{id_partido}`
- **Autenticación:** JWT vigente en el parámetro de consulta `token`.
- **Acceso:** cualquier usuario con un JWT válido puede observar un partido activo.
- **Mensajes iniciales:** primero `PARTIDO_INICIAL` con el contexto de cancha,
  clubes, formaciones y alineaciones; luego `PARTIDO_ESTADO`. A continuación se
  reciben eventos del partido hasta su finalización o desconexión.

`PARTIDO_INICIAL` incluye `puede_dirigir` (booleano). Es `true` si el usuario
autenticado es dueño de alguno de los clubes que disputa el partido; en caso
contrario, es `false`. El frontend puede usarlo para mostrar u ocultar los
controles del DT.

Este campo es informativo para la interfaz, no una autorización. Las acciones
de dirección deben seguir verificando los permisos del usuario en el backend.
