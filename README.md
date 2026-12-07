# CRM de hospitalidad · MM Jamonería

App web (PWA) para que el equipo conozca a cada cliente: fichas, reservas del día, notas de lo que se escucha en la mesa, leyendas y briefing del servicio.

Versión 1, pensada para usar desde las estaciones de comandeo (Salón y Afuera). Es una sola app, sin login ni roles. Opcionalmente se puede activar una clave compartida que se pone una vez por estación.

## Qué hace hoy

- **Hoy (briefing):** reservas del día con hora, mesa y ficha resumida. Muestra alertas de alergia, VIP, cumpleaños o aniversario en los próximos 7 días, primera visita y cliente que vuelve después de 30 días. Lista las leyendas a preparar y los cumpleaños de la semana. Tiene los botones "Llegó" y "No vino".
- **Clientes:** búsqueda por nombre, teléfono o empresa. El teléfono se normaliza, así que "0264 15 400 1122" y "+54 9 264 400-1122" se reconocen como el mismo número. La ficha completa sigue el modelo del proyecto.
- **Nota rápida:** "Lo que escuchamos en la mesa", en texto libre y en segundos. La estación recuerda el nombre de quien carga.
- **Reservas:** reemplazan al cuaderno. Al escribir nombre o teléfono, la app sugiere la ficha existente. Si es alguien nuevo, crea la ficha sola.
- **Llegó:** registra la visita en el historial del cliente.
- **Leyendas:** disparador, gesto, responsable, fecha, costo y estado (idea, preparada o hecha), más la reacción del cliente.
- **Borrar ficha:** cumple con el derecho de supresión de la Ley 25.326.

## Despliegue en un VPS (Ubuntu, 1 GB de RAM alcanza)

1. Apuntá un subdominio (ej. `crm.tudominio.com.ar`) a la IP del VPS con un registro A.
2. En el VPS:
   ```bash
   curl -fsSL https://get.docker.com | sh
   git clone https://github.com/mmruvinsky/crm_jamoneria.git /opt/crm_jamoneria
   cd /opt/crm_jamoneria
   cp .env.example .env && nano .env   # DOMINIO, DB_PASSWORD y, si querés, ACCESS_KEY
   docker compose up -d --build
   ```
   Caddy saca el certificado HTTPS solo, en un minuto aproximadamente.
3. Backup diario, con `crontab -e`:
   ```
   30 4 * * * cd /opt/crm_jamoneria && ./backup.sh
   ```
   Guarda 30 días en `backups/`. Conviene copiarlos fuera del VPS, por ejemplo a Drive.
4. En cada estación, abrí la URL en Chrome y elegí "Instalar app" o "Agregar a pantalla de inicio".

Actualizar: `git pull && docker compose up -d --build`.

## Desarrollo local

```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload     # usa SQLite (crm.db) si no hay DATABASE_URL
pytest -q
```

## Stack

FastAPI, SQLAlchemy 2, PostgreSQL 17, Caddy y una PWA en JavaScript sin dependencias ni build. La identidad visual (logo, carbón #231f20, bordó #8e181d e IBM Plex Sans) sale de la carta 2026.

## Pendiente (siguientes pasos del plan)

- Incidentes, recordatorios de clientes que no vienen hace más de 30 días y tablero para el dueño.
- Importar contactos de WhatsApp como prospectos sin consentimiento.
- Integración con Fudo (API v1alpha1) y encuesta post visita.
- Roles y permisos, y acceso restringido a alergias.
- Migraciones con Alembic. Hoy las tablas se crean solas al arrancar, así que cualquier cambio de esquema va a necesitar una migración.
