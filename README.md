# CRM de hospitalidad · MM Jamonería

App web (PWA) para que el equipo conozca a cada cliente: fichas, reservas del día, notas de lo que se escucha en la mesa, leyendas y briefing del servicio.

Se usa desde las estaciones de comandeo (Salón y Afuera) y desde celulares. Cada dispositivo se habilita una vez con la clave del restaurante, y cada persona entra con su PIN.

Qué datos se guardan y quién ve qué: [SECURITY.md](SECURITY.md).

## Qué hace

- **Hoy (briefing):** reservas del día con hora, mesa y ficha resumida. Muestra alertas de alergia, VIP, cumpleaños o aniversario en los próximos 7 días, primera visita, cliente que vuelve después de 30 días y falta de consentimiento de datos. Lista las leyendas a preparar y los cumpleaños de la semana. Tiene los botones "Llegó" y "No vino".
- **Clientes:** búsqueda por nombre, teléfono o empresa, sin importar acentos ni mayúsculas ("perez" encuentra a "José Pérez"). El teléfono se normaliza, así que "0264 15 400 1122" y "+54 9 264 400-1122" son el mismo número y no puede haber dos fichas con el mismo teléfono.
- **Nota rápida:** "Lo que escuchamos en la mesa", en texto libre. Queda a nombre de quien está logueado.
- **Reservas:** al escribir nombre o teléfono, la app sugiere la ficha existente. Con teléfono nuevo, crea la ficha sola. Sin teléfono, pregunta: usar una ficha parecida, crear una nueva o guardar sin ficha.
- **Llegó:** registra la visita en el historial del cliente.
- **Encuesta de los 3 minutos:** apenas se sirven los platos, el encargado de la mesa pregunta y la carga desde la tarjeta de la reserva ("Encuesta 3 min") o, si la mesa no tenía reserva, desde la visita en la ficha. Son cuatro preguntas (temperatura del plato, punto de la carne, sabor y sazón, presentación) con "Todo perfecto" en un toque. Si algo falló, se anota qué plato, qué se hizo (se corrigió, se cambió el plato, se invitó o el cliente no quiso cambio) y, si se invitó, qué y cuánto costó. Queda en la visita, y en la próxima reserva del cliente el briefing avisa "La última vez falló: …". El gerente ve en **Hoy** cuántas se hicieron, lo que falló y el total invitado del día.
- **Encuesta por WhatsApp del día siguiente:** a los clientes que vinieron y aceptaron recibir WhatsApp les llega un link a una encuesta de 30 segundos: su experiencia, vinos y maridaje, ambiente, si volvería, qué le gustó más y qué mejorar (misma escala que la encuesta en papel). Se responde sin login, queda en la visita del cliente y ofrece dejar una reseña en Google. En **Hoy** aparecen "Encuestas por WhatsApp para enviar" (un toque abre WhatsApp con el mensaje listo) y, para el gerente, "Para llamar": las mesas con un problema en la encuesta de los 3 minutos (a esas no se les manda) y quienes respondieron Regular, Mala o que no volverían. Ver [Encuesta por WhatsApp](#encuesta-por-whatsapp).
- **Leyendas:** disparador, gesto, responsable, fecha, costo y estado (idea, preparada o hecha), más la reacción del cliente.
- **Fusionar fichas:** junta dos fichas duplicadas. Notas, visitas, leyendas y reservas pasan a la que queda y las alergias se suman.
- **Borrar ficha y exportar datos:** derecho de supresión y de acceso de la Ley 25.326.
- **Equipo (solo dueño):** personas y PIN, dispositivos habilitados y registro de auditoría.

Si se corta la red al guardar, lo escrito queda en el formulario con un botón "Reintentar", y el reintento no duplica nada.

## Roles

| Puede…                                                | Mozo | Gerente | Dueño |
|-------------------------------------------------------|:----:|:-------:|:-----:|
| Ver fichas, briefing y reservas                       |  ✓   |    ✓    |   ✓   |
| Crear fichas, cargar notas, visitas y reservas, "Llegó" | ✓  |    ✓    |   ✓   |
| Borrar sus propias notas                              |  ✓   |    ✓    |   ✓   |
| Hacer la encuesta de los 3 minutos y borrar la suya   |  ✓   |    ✓    |   ✓   |
| Ver el resumen de encuestas del día, borrar cualquiera |     |    ✓    |   ✓   |
| Mandar u omitir la encuesta por WhatsApp              |  ✓   |    ✓    |   ✓   |
| Ver "Para llamar" (con teléfono) y marcarlo           |      |    ✓    |   ✓   |
| Editar fichas y reservas, "No vino", borrar cualquier nota |  |   ✓    |   ✓   |
| Crear y editar leyendas                               |      |    ✓    |   ✓   |
| Fusionar y borrar fichas                              |      |    ✓    |   ✓   |
| Exportar una ficha                                    |      |         |   ✓   |
| Administrar personas y dispositivos, ver la auditoría |      |         |   ✓   |

## Despliegue en un VPS (Ubuntu, 1 GB de RAM alcanza)

1. Apuntá un subdominio (por ejemplo `crm.tudominio.com.ar`) a la IP del VPS con un registro A.
2. Instalá Docker y bajá el proyecto:
   ```bash
   curl -fsSL https://get.docker.com | sh
   git clone https://github.com/mmruvinsky/crm_jamoneria.git /opt/crm_jamoneria
   cd /opt/crm_jamoneria
   cp .env.example .env && chmod 600 .env
   ```
3. Completá `.env`. Todas las variables están explicadas en [.env.example](.env.example). Las obligatorias son:
   ```bash
   DOMINIO=crm.tudominio.com.ar
   DB_PASSWORD=$(openssl rand -hex 24)      # pegá el resultado
   ACCESS_KEY=una-clave-larga-para-el-equipo
   SECRET_KEY=$(openssl rand -hex 32)       # pegá el resultado
   ```
   Si falta alguna, la app no arranca. Es a propósito: no hay claves por defecto.
4. Levantá todo:
   ```bash
   docker compose up -d --build
   ```
   El contenedor aplica las migraciones de la base antes de arrancar. Caddy saca el certificado HTTPS solo, en un minuto aproximadamente.
5. Creá el primer dueño. No hay usuarios por defecto:
   ```bash
   docker compose exec app python -m app.cli crear-dueno --nombre "Miguel"
   ```
   Pide el PIN dos veces: de 4 a 6 números, sin repetidos (1111) ni secuencias (1234).
6. En cada estación abrí la URL en Chrome, poné un nombre para el dispositivo ("Salón") y la clave del restaurante (`ACCESS_KEY`). Después elegí "Instalar app" o "Agregar a pantalla de inicio".
7. Entrá como dueño y cargá al equipo en **Equipo → Agregar persona**, con nombre, rol y PIN inicial.

### Personas del equipo

En **Equipo**, el dueño agrega personas, cambia su rol o su PIN, y puede desactivarlas por un tiempo o eliminarlas.

Al **eliminar** a alguien, no puede entrar más, su PIN se borra y desaparece de la lista. Lo que cargó (notas, visitas, leyendas) y la auditoría siguen mostrando su nombre, para saber siempre quién hizo cada cosa. Su nombre se puede volver a usar para otra persona.

Nadie puede eliminarse a sí mismo, y tiene que quedar al menos un dueño.

**Actualizar:** `git pull && docker compose up -d --build`. Las migraciones nuevas se aplican solas al arrancar.

### Dispositivos y sesiones

- La clave del restaurante se pone una sola vez por dispositivo. En la base se guarda solo el hash del token del dispositivo.
- Cada dispositivo nuevo es **compartido**: la sesión se cierra a los 10 minutos sin uso. El dueño puede marcar un celular como **personal** desde **Equipo**: en ese caso se cierra a las 8 horas. Los dos tiempos se configuran en `.env`.
- Cuando alguien entra en una estación, se cierra la sesión de la persona anterior.
- Después de 5 intentos fallidos de clave o de PIN, hay un bloqueo de 15 minutos. Los dos valores se configuran.
- Si se pierde un celular o una estación, el dueño la **revoca** en **Equipo** y deja de funcionar al instante.
- Cambiar `ACCESS_KEY` no deshabilita los dispositivos que ya estaban habilitados. Para eso hay que revocarlos.
- No cambies `SECRET_KEY`: si cambia, todos los PIN dejan de funcionar y hay que volver a cargarlos.

## Encuesta por WhatsApp

**A quién le llega:** clientes con ficha, celular argentino y consentimiento de WhatsApp, que vinieron en los últimos 3 días. Como mucho una cada 30 días por cliente (para no cansar a los habituales) y una sola si vino dos veces en esos días. Si en la encuesta de los 3 minutos su mesa tuvo un problema, no se le manda: aparece en "Para llamar".

**El link** vence a los 7 días, se responde una sola vez y no muestra ningún dato del cliente. Al pie tiene "No quiero recibir más mensajes", que le quita el consentimiento de WhatsApp en la ficha.

**Reseña en Google:** poné en `.env` el link para escribir una reseña (`GOOGLE_RESENA_URL`, sale del Perfil de Empresa de Google → "Pedir reseñas"). Se ofrece a todos los que responden: Google no permite pedírsela solo a los contentos.

### Envío con un toque (funciona desde el primer día)

En **Hoy**, "Enviar por WhatsApp" abre WhatsApp (en el celular o WhatsApp Web en la estación) con el mensaje y el link listos: solo falta tocar Enviar. Conviene usar el WhatsApp del restaurante. "No enviar" la saca de la lista.

### Envío automático (API oficial de WhatsApp)

Cuando Meta lo apruebe, las encuestas salen solas y el equipo no hace nada. Las que fallan quedan en Hoy para mandarlas con un toque.

1. En [Meta Business](https://business.facebook.com) verificá el negocio y creá una app con el producto **WhatsApp**. Dá de alta el número del restaurante.
2. Creá una plantilla de mensaje llamada `encuesta_visita`, idioma **Español (Argentina)**:
   - Cuerpo: `Hola {{1}}, gracias por visitarnos en MM Jamonería. ¿Nos regala 30 segundos para contarnos cómo le fue?`
   - Botón de tipo URL, dinámico: `https://crm.tudominio.com.ar/e/{{1}}`, con el texto "Responder encuesta".
3. Cuando la aprueben, completá en `.env` `WHATSAPP_TOKEN` (token permanente de un usuario del sistema) y `WHATSAPP_PHONE_ID`, y reiniciá con `docker compose up -d`.
4. Programá el envío diario con `crontab -e` (el VPS suele estar en UTC: 15:00 UTC son las 12 en San Juan):
   ```
   0 15 * * * cd /opt/crm_jamoneria && docker compose exec -T app python -m app.cli enviar-encuestas >> backups/encuestas.log 2>&1
   ```

Meta cobra cada mensaje según la categoría que le asigne a la plantilla (unos centavos de dólar).

## Backups y restauración

Los backups salen cifrados con [age](https://age-encryption.org) y se copian fuera del VPS con [rclone](https://rclone.org). En el VPS nunca queda un dump sin cifrar.

**Preparación (una sola vez):**

1. En **tu** computadora, no en el VPS, generá el par de claves y guardá la privada en un lugar seguro (por ejemplo un gestor de contraseñas). Sin ella, los backups no se pueden abrir.
   ```bash
   age-keygen -o crm-backup.key     # muestra la clave pública: age1...
   ```
2. En el VPS:
   ```bash
   apt install age
   curl https://rclone.org/install.sh | bash
   rclone config                    # por ejemplo, un remoto "drive" de Google Drive
   ```
3. En `.env`: `BACKUP_AGE_RECIPIENT=age1...` (la clave pública) y `BACKUP_RCLONE_DEST=drive:backups/crm`.
4. Programá el backup diario con `crontab -e`:
   ```
   30 4 * * * cd /opt/crm_jamoneria && ./backup.sh >> backups/backup.log 2>&1
   ```
   Se guardan 30 días (`BACKUP_DIAS`) en el VPS y en el destino remoto. Si no hay destino remoto configurado, el script falla en lugar de dejar el backup solo en el VPS.

**Restaurar:**

```bash
rclone copy drive:backups/crm/crm-2026-12-07-0430.dump.age backups/   # si no está en el VPS
./restore.sh backups/crm-2026-12-07-0430.dump.age /ruta/a/crm-backup.key
```

El script verifica que la clave abra el backup, pide escribir `RESTAURAR`, frena la app, reemplaza la base en una sola transacción y vuelve a arrancar. Después de restaurar, borrá la clave privada del VPS.

Conviene probar una restauración cada tanto en otra máquina, con un `docker compose up` limpio.

## Migraciones de la base (Alembic)

El esquema lo define [app/models.py](app/models.py) y lo crean las migraciones de [alembic/versions/](alembic/versions/). La app nunca crea tablas sola.

- **Aplicar:** el contenedor corre `alembic upgrade head` cada vez que arranca. En local: `alembic upgrade head`.
- **Crear una migración** después de cambiar los modelos:
  ```bash
  alembic revision --autogenerate -m "agrega tal campo"
  ```
  Revisá el archivo generado antes de commitearlo: Alembic no detecta todo, por ejemplo cambios de nombre de columnas o extensiones de PostgreSQL. El test `test_migraciones_coinciden_con_los_modelos` falla si los modelos y las migraciones no coinciden.
- **Volver atrás:** `alembic downgrade -1`.

## Desarrollo local

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt

export APP_ENV=development ACCESS_KEY=clave-local-larga SECRET_KEY=$(openssl rand -hex 32)
alembic upgrade head                                  # SQLite en crm.db si no hay DATABASE_URL
python -m app.cli crear-dueno --nombre "Prueba"
uvicorn app.main:app --reload
```

Las cookies son `Secure`. Chrome y Firefox las aceptan en `http://localhost`, pero no en una IP de la red local.

Para levantar el stack completo en local, poné en `.env` `APP_ENV=development` y `DOMINIO=http://localhost`, y corré `docker compose up -d --build`.

**Tests y lint:**

```bash
pytest                                                # contra SQLite
docker compose -f docker-compose.test.yml up -d       # PostgreSQL efímero
TEST_DATABASE_URL=postgresql+psycopg://crm:crm@127.0.0.1:55432/crm_test pytest
docker compose -f docker-compose.test.yml down
ruff check . && ruff format --check .
pip-audit -r requirements.txt -r requirements-dev.txt
```

GitHub Actions corre todo esto en cada PR: lint, tests contra SQLite y contra PostgreSQL, `pip-audit` y el build de la imagen.

## Stack

FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 17, Caddy y una PWA en JavaScript sin dependencias ni build. La identidad visual (logo, carbón #231f20, bordó #8e181d e IBM Plex Sans) sale de la carta 2026.

## Pendiente (siguientes pasos del plan)

- Incidentes, recordatorios de clientes que no vienen hace más de 30 días y tablero para el dueño.
- Importar contactos de WhatsApp como prospectos sin consentimiento.
- Integración con Fudo (API v1alpha1).
- Acceso restringido a alergias por rol.
