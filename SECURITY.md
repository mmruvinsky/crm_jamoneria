# Seguridad y datos personales

El CRM guarda datos personales de clientes, incluidas alergias, que son **datos de salud** (dato sensible según la Ley 25.326). Este documento resume qué se guarda, quién lo ve y cómo se borra.

## Qué datos se guardan

| Dato | Para qué |
|---|---|
| Nombre, teléfono, email, empresa y cargo | Reconocer al cliente y vincular sus reservas |
| Cumpleaños, aniversario, familia y acompañantes | Preparar el servicio y los gestos ("leyendas") |
| Gustos: platos, vinos, punto de la carne, mesa, preferencias, lo que no le gusta | Personalizar el servicio |
| **Alergias y restricciones** (dato de salud) | Solo para el servicio, para evitar riesgos |
| Notas del equipo, visitas (fecha, mesa, total, satisfacción) y leyendas | Historial del cliente |
| Encuesta por WhatsApp del día siguiente: estado del envío, quién la mandó, las respuestas del cliente y si el gerente lo llamó | Saber cómo le fue después de la visita y recuperar a quien quedó disconforme |
| Encuesta de los 3 minutos: cómo salió cada punto, qué plato falló, qué se hizo, qué se invitó y su costo, y un comentario opcional | Arreglar a tiempo lo que salió mal y avisar en la próxima visita |
| Consentimiento de datos (con fecha y quién lo registró) y consentimiento para WhatsApp | Registro de la base legal. Son independientes |

Del equipo se guarda nombre, rol y el PIN (solo su hash: argon2 con un secreto del servidor). Si el dueño elimina a una persona, se borra su PIN y no puede entrar más, pero su nombre queda en lo que cargó y en la auditoría.

## Quién ve qué

- **Nadie sin dispositivo habilitado:** sin la clave del restaurante no se ve ni la pantalla de ingreso.
- **Nadie sin PIN:** cada persona entra con su PIN, y la sesión se cierra sola por inactividad (10 minutos en estaciones compartidas).
- **Mozo:** ve fichas, briefing y reservas. Carga notas, visitas y reservas.
- **Gerente:** además edita, fusiona y borra fichas, y gestiona leyendas.
- **Dueño:** además administra personas y dispositivos, exporta fichas y ve la auditoría.
- **Encuesta por WhatsApp:** solo se manda a quien aceptó recibir WhatsApp. El link es la única llave: 128 bits al azar, se guarda solo su hash, vence a los 7 días, se responde una vez y no queda en los logs. La página no muestra ningún dato del cliente. "No quiero recibir más mensajes" le quita el consentimiento de WhatsApp al instante y queda en la auditoría. El teléfono en "Para llamar" lo ve solo el gerente o el dueño.
- **Alergias:** aparecen completas solo en la ficha y en el briefing del servicio. En búsquedas y listados solo se indica que el cliente "tiene alergias".
- **Auditoría:** queda registrado quién creó, editó, borró, fusionó o exportó cada ficha, más los ingresos y los intentos fallidos. Guarda solo ids, nunca datos del cliente. Solo la ve el dueño.

## Cómo se borra una ficha (derecho de supresión)

Un gerente o el dueño usa **Borrar ficha** en la ficha del cliente. En ese momento:

1. Se borran la ficha, sus notas, visitas, leyendas y las encuestas de esas visitas (la de los 3 minutos y la de WhatsApp).
2. Se borran sus reservas pendientes.
3. Sus reservas pasadas quedan como "Cliente eliminado", sin teléfono, notas ni ocasión. Así no cambian los cubiertos de los días anteriores. Si alguna tenía encuesta (mesa que llegó sin ficha), se le borra el comentario.
4. La auditoría registra "borrar cliente #id", sin ningún dato personal.

Los backups cifrados conservan los datos borrados hasta que vencen: 30 días por defecto (`BACKUP_DIAS`). Si se restaura un backup, hay que volver a borrar las fichas que se habían borrado después de la fecha de ese backup.

Para un pedido de **acceso** a sus datos, el dueño usa **Exportar datos** en la ficha. Descarga un JSON con todo lo que hay de esa persona, y la exportación queda auditada.

## Medidas técnicas

- Solo HTTPS, con HSTS. Cookies `__Host-`, `HttpOnly`, `Secure` y `SameSite`. CSRF en todos los envíos.
- CSP estricta, sin scripts ni estilos inline. Sin iframes (`frame-ancestors 'none'`).
- Límite de intentos con bloqueo temporal en la clave del restaurante y en el PIN.
- La app no arranca si falta un secreto obligatorio. No hay usuarios ni claves por defecto.
- Los logs no tienen nombres, teléfonos ni búsquedas: se registra la ruta sin parámetros y, en los errores, solo el tipo de error. Caddy no guarda logs de acceso.
- La PWA no guarda datos de clientes en el dispositivo: el service worker solo cachea la app, nunca las respuestas de `/api/`.
- Backups diarios cifrados con age y copiados fuera del servidor. La clave privada no está en el servidor.

## Reportar un problema

Si encontrás una falla de seguridad, avisale directamente al dueño del proyecto. No abras un issue público.
