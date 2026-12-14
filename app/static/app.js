"use strict";
// CRM MM Jamonería — PWA sin dependencias ni build. Rutas por hash.
// Reglas: todo dato que entra al HTML pasa por esc(); nada de estilos ni handlers inline (CSP).

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const vista = $("#vista");

const esc = (v) =>
  v == null ? "" : String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// HTML condicional y listas (el contenido ya viene escapado por quien lo arma)
const si = (cond, html) => (cond ? html : "");
const cada = (lista, fn) => lista.map(fn).join("");

// ---------------------------------------------------------------- Estado de la sesión

const sesion = { csrf: null, usuario: null, dispositivo: null, tz: "America/Argentina/San_Juan", inactividadMin: 10 };
const ROLES = { mozo: 1, gerente: 2, dueno: 3 };
const NOMBRE_ROL = { mozo: "Mozo", gerente: "Gerente", dueno: "Dueño" };
const puede = (rol) => !!sesion.usuario && ROLES[sesion.usuario.rol] >= ROLES[rol];

// ---------------------------------------------------------------- Fechas (zona del restaurante)

const fechaEnZona = (d) =>
  new Intl.DateTimeFormat("en-CA", { timeZone: sesion.tz, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
const hoyISO = () => fechaEnZona(new Date());
const mediodia = (iso) => new Date(iso + "T12:00:00Z"); // fechas sin hora: no se corren de día
function sumarDias(iso, n) {
  const d = mediodia(iso);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
function fechaLarga(iso) {
  const t = mediodia(iso).toLocaleDateString("es-AR", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
  return t.charAt(0).toUpperCase() + t.slice(1);
}
function fechaCorta(v) {
  if (!v) return "";
  const opts = { day: "numeric", month: "short", year: "numeric" };
  return v.length === 10
    ? mediodia(v).toLocaleDateString("es-AR", { ...opts, timeZone: "UTC" })
    : new Date(v).toLocaleDateString("es-AR", { ...opts, timeZone: sesion.tz });
}
const fechaHora = (v) => new Date(v).toLocaleString("es-AR", { timeZone: sesion.tz, dateStyle: "short", timeStyle: "short" });
const hhmm = (t) => (t ? t.slice(0, 5) : "—");

// Montos: llegan como texto decimal ("1234.50") y se muestran sin pasar por float
function plata(v) {
  if (v == null || v === "") return "";
  const [ent, dec = ""] = String(v).split(".");
  const miles = ent.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const centavos = dec.replace(/0+$/, "");
  return "$ " + miles + (centavos ? "," + dec.padEnd(2, "0") : "");
}

// ---------------------------------------------------------------- UI básica

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), 3000);
}

const nuevaClave = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));

// Diálogo propio y accesible (reemplaza a los diálogos nativos del navegador). Devuelve el valor del botón o null.
// `leer(d)` se llama al cerrar, antes de resolver: ahí se leen los campos del diálogo.
function dialogo({ titulo, cuerpo = "", botones, alAbrir, leer }) {
  const d = $("#dialogo");
  d.innerHTML = `
    <form method="dialog" class="dlg" novalidate>
      <h2 id="dlg-titulo">${esc(titulo)}</h2>
      <div class="dlg-cuerpo">${cuerpo}</div>
      <div class="fila dlg-botones">${cada(botones, (b) =>
        `<button value="${esc(b.valor)}" class="${esc(b.clase || "")}">${esc(b.texto)}</button>`)}</div>
    </form>`;
  d.setAttribute("aria-labelledby", "dlg-titulo");
  d.returnValue = "";
  return new Promise((resolver) => {
    d.addEventListener("close", () => {
      if (leer) leer(d);
      resolver(d.returnValue || null);
    }, { once: true });
    d.showModal();
    if (alAbrir) alAbrir(d);
  });
}

async function confirmar(titulo, texto, { si: textoSi = "Sí", peligro = false } = {}) {
  const v = await dialogo({
    titulo,
    cuerpo: `<p>${esc(texto)}</p>`,
    botones: [{ valor: "no", texto: "Cancelar" }, { valor: "si", texto: textoSi, clase: peligro ? "peligro-lleno" : "pri" }],
  });
  return v === "si";
}

async function pedirTexto(titulo, etiqueta, valor = "") {
  let texto = null;
  const v = await dialogo({
    titulo,
    cuerpo: `<label for="dlg-texto">${esc(etiqueta)}</label><textarea id="dlg-texto" maxlength="1000">${esc(valor)}</textarea>`,
    botones: [{ valor: "no", texto: "Cancelar" }, { valor: "ok", texto: "Guardar", clase: "pri" }],
    alAbrir: (d) => $("#dlg-texto", d).focus(),
    leer: (d) => (texto = $("#dlg-texto", d).value.trim()),
  });
  return v === "ok" ? texto : null;
}

// ---------------------------------------------------------------- API

class ErrorRed extends Error {}
class ErrorApi extends Error {
  constructor(status, data) {
    super(typeof data.detail === "string" ? data.detail : "Algo salió mal. Probá de nuevo.");
    this.status = status;
    this.code = data.code;
    this.data = data;
  }
}

async function api(path, { method = "GET", body, idem } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && sesion.csrf) headers["X-CSRF-Token"] = sesion.csrf;
  if (idem) headers["Idempotency-Key"] = idem;
  let r;
  try {
    r = await fetch("/api" + path, {
      method, headers, credentials: "same-origin", cache: "no-store",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ErrorRed("No hay conexión. Lo que escribiste sigue acá: probá de nuevo cuando vuelva la red.");
  }
  if (r.status === 204) return null;
  const data = await r.json().catch(() => ({}));
  if (r.ok) return data;
  const err = new ErrorApi(r.status, data);
  if (r.status === 401 && data.code === "sin_dispositivo") location.href = "/acceso";
  else if (r.status === 401 && data.code === "sin_sesion") pantallaPin("Tu sesión se cerró. Ingresá de nuevo.");
  throw err;
}

function mensajeError(e) {
  if (e instanceof ErrorRed) return e.message;
  if (!(e instanceof ErrorApi)) return "Algo salió mal. Probá de nuevo.";
  if (e.status === 403) return e.code === "csrf" ? "La página quedó vieja: recargala." : "Tu rol no tiene permiso para esto. Pedíselo a un gerente.";
  return e.message;
}

// Aviso dentro del formulario: lo escrito no se pierde y se puede reintentar.
function avisoForm(form, err) {
  let a = $(".aviso", form);
  if (!err) { if (a) a.remove(); return; }
  if (!a) {
    a = document.createElement("div");
    a.className = "aviso";
    a.setAttribute("role", "alert");
    form.append(a);
  }
  const ficha = err instanceof ErrorApi && err.code === "telefono_duplicado" && err.data.cliente_id;
  a.innerHTML = `<span>${esc(mensajeError(err))}</span>
    ${si(ficha, `<a class="btn chico" href="#/cliente/${esc(ficha)}">Ver ficha</a>`)}
    ${si(err instanceof ErrorRed, `<button type="button" class="chico pri" data-reintentar>Reintentar</button>`)}`;
  const b = $("[data-reintentar]", a);
  if (b) b.addEventListener("click", () => form.requestSubmit());
  a.scrollIntoView({ block: "nearest" });
}

// Envío seguro: un envío por vez, misma Idempotency-Key en los reintentos, aviso si falla.
function alEnviar(form, fn) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (form.dataset.enviando) return;
    form.dataset.idem ||= nuevaClave();
    form.dataset.enviando = "1";
    const boton = $("button[type=submit]", form);
    if (boton) boton.disabled = true;
    avisoForm(form, null);
    try {
      await fn(formDatos(form), form.dataset.idem);
      delete form.dataset.idem;
    } catch (err) {
      avisoForm(form, err);
    } finally {
      delete form.dataset.enviando;
      if (boton) boton.disabled = false;
    }
  });
}

// "15.000,50" -> "15000.50"; "15000.5" -> "15000.5"; "15.000" -> "15000". Siempre texto.
function aDecimal(v) {
  v = v.replace(/\s|\$/g, "");
  if (v.includes(",")) return v.replace(/\./g, "").replace(",", ".");
  if (/^\d+\.\d{1,2}$/.test(v)) return v;
  return v.replace(/\./g, "");
}

function formDatos(contenedor) {
  const o = {};
  const campos = contenedor.elements || $$("input, select, textarea", contenedor);
  for (const el of campos) {
    if (!el.name) continue;
    const v = el.value.trim();
    if (el.type === "radio") { if (el.checked) o[el.name] = el.value; }
    else if (el.type === "checkbox") o[el.name] = el.checked;
    else if (el.type === "number") o[el.name] = v === "" ? null : Number(v);
    else if (el.dataset.tipo === "plata") o[el.name] = v === "" ? null : aDecimal(v); // texto, nunca float
    else o[el.name] = v === "" ? null : v;
  }
  return o;
}

// Campos de formulario con label asociado
let _idCampo = 0;
function campo(name, etiqueta, { valor = "", tipo = "text", extra = "" } = {}) {
  const id = "c" + ++_idCampo;
  return `<div><label for="${esc(id)}">${esc(etiqueta)}</label><input id="${esc(id)}" name="${esc(name)}" type="${esc(tipo)}" value="${esc(valor)}" ${extra}></div>`;
}
function area(name, etiqueta, { valor = "", ph = "", max = 2000 } = {}) {
  const id = "c" + ++_idCampo;
  return `<label for="${esc(id)}">${esc(etiqueta)}</label><textarea id="${esc(id)}" name="${esc(name)}" maxlength="${esc(max)}" placeholder="${esc(ph)}">${esc(valor)}</textarea>`;
}
function selector(name, etiqueta, opciones, actual) {
  const id = "c" + ++_idCampo;
  return `<div><label for="${esc(id)}">${esc(etiqueta)}</label><select id="${esc(id)}" name="${esc(name)}">${cada(opciones, ([v, t]) =>
    `<option value="${esc(v)}" ${si(v === actual, "selected")}>${esc(t)}</option>`)}</select></div>`;
}
const CAMPO_PLATA = 'inputmode="decimal" data-tipo="plata" pattern="[0-9.]*([,][0-9]{1,2})?" title="Ej: 15000 o 15.000,50"';

function chipsAlertas(alertas) {
  return cada(alertas, (a) => `<span class="chip ${esc(a.tipo)}">${esc(a.tipo === "alergia" ? "⚠ " + a.texto : a.texto)}</span>`);
}

function alertasResumen(c) {
  const a = [];
  if (c.tiene_alergias) a.push({ tipo: "alergia", texto: "Tiene alergias" });
  if (c.nivel === "vip") a.push({ tipo: "vip", texto: "VIP" });
  if (c.nivel === "frecuente") a.push({ tipo: "frecuente", texto: "Frecuente" });
  if (!c.consentimiento_datos) a.push({ tipo: "consentimiento", texto: "Sin consentimiento de datos" });
  return a;
}

// ---------------------------------------------------------------- Ingreso con PIN

function mostrarApp(visible) {
  $("#tabs").hidden = !visible;
  $("#quien").hidden = !visible;
  $("#tab-admin").hidden = !(visible && puede("dueno"));
  if (visible) $("#quien-nombre").textContent = `${sesion.usuario.nombre} · ${NOMBRE_ROL[sesion.usuario.rol]}`;
}

async function cargarEstado() {
  const e = await api("/estado");
  Object.assign(sesion, { csrf: e.csrf, usuario: e.usuario, dispositivo: e.dispositivo, tz: e.tz, inactividadMin: e.inactividad_min });
  return e;
}

async function pantallaPin(mensaje) {
  sesion.usuario = null;
  mostrarApp(false);
  const d = $("#dialogo");
  if (d.open) d.close();
  vista.innerHTML = `<div class="vacio">Cargando…</div>`; // fuera de la vista todo dato de clientes
  let usuarios;
  try { usuarios = await api("/sesion/usuarios"); }
  catch (e) { vista.innerHTML = `<div class="vacio">${esc(mensajeError(e))}</div>`; return; }
  vista.innerHTML = `
    <section class="ingreso">
      <h1>¿Quién está usando ${esc(sesion.dispositivo ? sesion.dispositivo.nombre : "esta estación")}?</h1>
      ${si(mensaje, `<p class="aviso" role="status">${esc(mensaje)}</p>`)}
      <div class="personas">${cada(usuarios, (u) => `<button type="button" class="persona" data-u="${esc(u.id)}">${esc(u.nombre)}</button>`)}</div>
      ${si(!usuarios.length, `<p class="vacio">Todavía no hay personas cargadas. El dueño se crea por consola.</p>`)}
    </section>`;
  $$("[data-u]", vista).forEach((b) =>
    b.addEventListener("click", () => pantallaPinDe(usuarios.find((u) => String(u.id) === b.dataset.u))));
}

function pantallaPinDe(u) {
  vista.innerHTML = `
    <section class="ingreso">
      <form id="f-pin" class="card pin" autocomplete="off">
        <label for="pin">PIN de ${esc(u.nombre)}</label>
        <input id="pin" name="pin" type="password" inputmode="numeric" pattern="[0-9]{4,6}" minlength="4" maxlength="6" required autocomplete="off">
        <div class="teclado" aria-hidden="true">
          ${cada(["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "OK"], (t) => `<button type="button" tabindex="-1" data-t="${esc(t)}">${esc(t)}</button>`)}
        </div>
        <div class="fila"><button type="submit" class="pri">Entrar</button><button type="button" id="otra-persona">No soy yo</button></div>
      </form>
    </section>`;
  const f = $("#f-pin"), pin = $("#pin");
  pin.focus();
  $$("[data-t]", f).forEach((b) => b.addEventListener("click", () => {
    const t = b.dataset.t;
    if (t === "⌫") pin.value = pin.value.slice(0, -1);
    else if (t === "OK") f.requestSubmit();
    else if (pin.value.length < 6) pin.value += t;
  }));
  $("#otra-persona").addEventListener("click", () => pantallaPin());
  alEnviar(f, async (d) => {
    try {
      await api("/sesion", { method: "POST", body: { usuario_id: u.id, pin: d.pin || "" } });
    } catch (e) {
      pin.value = "";
      pin.focus();
      throw e;
    }
    await cargarEstado();
    marcarActividad();
    mostrarApp(true);
    router();
  });
}

async function cerrarSesion(mensaje) {
  try { await api("/sesion", { method: "DELETE" }); } catch { /* igual se limpia la pantalla */ }
  pantallaPin(mensaje);
}

// Cierre por inactividad (el servidor también lo controla)
let ultimaActividad = Date.now();
const marcarActividad = () => (ultimaActividad = Date.now());
["pointerdown", "keydown", "touchstart", "wheel"].forEach((ev) => addEventListener(ev, marcarActividad, { passive: true }));
function revisarInactividad() {
  if (sesion.usuario && Date.now() - ultimaActividad > sesion.inactividadMin * 60000) {
    cerrarSesion("Se cerró la sesión por inactividad.");
  }
}
setInterval(revisarInactividad, 15000);
document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && revisarInactividad());

// ---------------------------------------------------------------- Elegir ficha (reserva o llegada sin ficha)

async function sugerenciasPorNombre(nombre) {
  if (!nombre || nombre.trim().length < 2) return [];
  try { return (await api("/clientes?limite=5&q=" + encodeURIComponent(nombre))).items; }
  catch { return []; }
}

// Devuelve {cliente_id} | {crear_ficha: true} | {sin_ficha: true} | null (cancelar)
async function elegirFicha(nombre, textoSinFicha) {
  const sugeridas = await sugerenciasPorNombre(nombre);
  const v = await dialogo({
    titulo: "¿De quién es esta reserva?",
    cuerpo: `<p>No tiene teléfono ni ficha vinculada. ${esc(sugeridas.length ? "Estas fichas tienen un nombre parecido:" : "No encontramos fichas con un nombre parecido.")}</p>
      ${cada(sugeridas, (c) => `<div class="sugerencia fila entre"><span><b>${esc(c.nombre)}</b>${si(c.telefono, ` · ${esc(c.telefono)}`)}${si(c.empresa, ` · ${esc(c.empresa)}`)}</span>
        <button value="c:${esc(c.id)}" class="chico">Es esta persona</button></div>`)}`,
    botones: [
      { valor: "cancelar", texto: "Cancelar" },
      { valor: "sin", texto: textoSinFicha },
      { valor: "nueva", texto: "Crear ficha nueva", clase: "pri" },
    ],
  });
  if (!v || v === "cancelar") return null;
  if (v.startsWith("c:")) return { cliente_id: Number(v.slice(2)) };
  if (v === "sin") return { sin_ficha: true };
  const ok = await confirmar("Crear ficha nueva", `Se va a crear una ficha nueva para "${nombre}". ¿Seguro que no es ninguna de las existentes?`, { si: "Crear ficha" });
  return ok ? { crear_ficha: true } : null;
}

// ---------------------------------------------------------------- Hoy / briefing

async function vistaHoy(fecha) {
  fecha = fecha || hoyISO();
  vista.innerHTML = `<div class="vacio">Cargando…</div>`;
  const [b, enc, seg] = await Promise.all([
    api("/briefing?fecha=" + encodeURIComponent(fecha)),
    puede("gerente") ? api("/encuestas?fecha=" + encodeURIComponent(fecha)) : null,
    fecha === hoyISO() ? api("/seguimiento") : null,
  ]);
  const llegaron = b.reservas.filter((i) => i.reserva.estado === "llego").length;
  const leyendas = b.reservas.flatMap((i) => i.leyendas.map((l) => ({ ...l, nombre: i.cliente.nombre })));
  const esHoy = fecha === hoyISO();

  vista.innerHTML = `
    <div class="dia">
      <button type="button" data-ir="${esc(sumarDias(fecha, -1))}" aria-label="Día anterior">‹</button>
      <h1>${si(esHoy, "Hoy · ")}${esc(fechaLarga(fecha))}</h1>
      <button type="button" data-ir="${esc(sumarDias(fecha, 1))}" aria-label="Día siguiente">›</button>
    </div>
    ${si(!esHoy, `<div class="centro mt-6"><button type="button" class="chico" data-ir="${esc(hoyISO())}">Volver a hoy</button></div>`)}
    <div class="resumen mt-12">
      <div class="card"><b>${esc(b.reservas.length)}</b><span class="mute">reservas</span></div>
      <div class="card"><b>${esc(b.cubiertos)}</b><span class="mute">cubiertos</span></div>
      <div class="card"><b>${esc(llegaron)}</b><span class="mute">llegaron</span></div>
    </div>

    ${si(leyendas.length, `<h2>Leyendas a preparar</h2>` + cada(leyendas, (l) => `
      <a class="leyenda bloque" href="#/cliente/${esc(l.cliente_id)}"><b>${esc(l.nombre)}</b> · ${esc(l.gesto)}
        <div class="mute">Porque: ${esc(l.disparador)}${si(l.responsable, ` · Responsable: ${esc(l.responsable)}`)} · ${esc(l.estado)}</div>
      </a>`))}

    ${seccionSeguimiento(seg)}
    ${resumenEncuestasDia(enc)}

    <h2>Reservas</h2>
    ${b.reservas.length ? cada(b.reservas, tarjetaReserva)
      : `<div class="vacio">No hay reservas cargadas para este día.<br><br><a class="btn pri" href="#/reserva/nueva?fecha=${esc(fecha)}">Cargar reserva</a></div>`}

    ${si(b.fechas_especiales_semana.length, `<h2>Cumpleaños y aniversarios de la semana</h2>` +
      cada(b.fechas_especiales_semana, (f) => `
        <a class="card bloque" href="#/cliente/${esc(f.cliente_id)}">
          <div class="fila entre"><span class="nombre">${esc(f.nombre)}</span>
          <span class="chip cumpleanos">${esc(f.tipo)} ${esc(f.dias === 0 ? "HOY" : "en " + f.dias + " d")}</span></div>
          ${si(f.telefono, `<div class="mute">${esc(f.telefono)} · ${esc(f.consentimiento_whatsapp ? "acepta WhatsApp" : "sin consentimiento para WhatsApp")}</div>`)}
        </a>`))}
  `;

  $$("[data-ir]", vista).forEach((btn) => btn.addEventListener("click", () => (location.hash = "#/hoy?fecha=" + btn.dataset.ir)));
  $$("[data-llego]", vista).forEach((btn) => btn.addEventListener("click", () => marcarLlegada(btn, b, fecha)));
  $$("[data-wsp]", vista).forEach((btn) => btn.addEventListener("click", () => enviarWhatsapp(btn, fecha)));
  $$("[data-omitir]", vista).forEach((btn) => btn.addEventListener("click", () =>
    accionSeguimiento(btn, btn.dataset.omitir + "/omitir", "No se le va a enviar", fecha)));
  $$("[data-llamado]", vista).forEach((btn) => btn.addEventListener("click", () =>
    accionSeguimiento(btn, btn.dataset.llamado + "/llamado", "Listo, marcado como llamado", fecha)));
  $$("[data-estado]", vista).forEach((btn) => btn.addEventListener("click", async () => {
    const [id, estado] = btn.dataset.estado.split(":");
    const r = b.reservas.find((i) => String(i.reserva.id) === id).reserva;
    const { cliente, id: _id, ...datos } = r;
    btn.disabled = true;
    try { await api(`/reservas/${id}`, { method: "PUT", body: { ...datos, estado } }); vistaHoy(fecha); }
    catch (e) { toast(mensajeError(e)); btn.disabled = false; }
  }));
}

async function marcarLlegada(btn, b, fecha, extra) {
  const id = btn.dataset.llego;
  btn.disabled = true;
  try {
    await api(`/reservas/${id}/llego`, { method: "POST", body: extra || {} });
    toast("Llegada registrada");
    vistaHoy(fecha);
  } catch (e) {
    btn.disabled = false;
    if (e instanceof ErrorApi && e.code === "requiere_ficha") {
      const r = b.reservas.find((i) => String(i.reserva.id) === id).reserva;
      const eleccion = await elegirFicha(r.nombre, "Llegó, sin ficha");
      if (eleccion) marcarLlegada(btn, b, fecha, eleccion);
    } else toast(mensajeError(e));
  }
}

function tarjetaReserva(i) {
  const r = i.reserva, c = i.cliente;
  const datos = [];
  if (c) {
    if (c.empresa) datos.push(esc(c.empresa) + si(c.cargo, " · " + esc(c.cargo)));
    if (c.vinos_favoritos) datos.push("Vinos: " + esc(c.vinos_favoritos));
    if (c.platos_favoritos) datos.push("Platos: " + esc(c.platos_favoritos));
    if (c.punto_carne) datos.push("Carne: " + esc(c.punto_carne));
    if (c.mesa_preferida) datos.push("Mesa preferida: " + esc(c.mesa_preferida));
    if (c.preferencias_servicio) datos.push("Servicio: " + esc(c.preferencias_servicio));
    if (c.no_le_gusta) datos.push("No le gusta: " + esc(c.no_le_gusta));
    if (c.familiares) datos.push("Familia/acompañantes: " + esc(c.familiares));
    if (c.idioma) datos.push("Idioma: " + esc(c.idioma));
    if (c.notas_equipo) datos.push("Nota: " + esc(c.notas_equipo));
    if (c.opinion && c.opinion.lo_mejor) datos.push("La última vez le gustó: " + esc(c.opinion.lo_mejor));
    if (c.opinion && c.opinion.mejorar) datos.push("La última vez pidió mejorar: " + esc(c.opinion.mejorar));
  }
  const detalle = `${r.personas} pers.` + (r.mesa ? " · Mesa " + r.mesa : "") + (r.ocasion ? " · " + r.ocasion : "") + (c ? ` · ${c.visitas} visitas antes` : "");
  const acciones = r.estado === "llego"
    ? `<div class="fila"><span class="chip estado-llego">Llegó</span>${botonEncuesta("#/encuesta?reserva=" + r.id, i.encuesta)}</div>`
    : r.estado === "no_vino" ? `<span class="chip estado-no_vino">No vino</span>`
    : `<div class="fila"><button type="button" class="ok" data-llego="${esc(r.id)}">Llegó</button>
       ${si(puede("gerente"), `<button type="button" class="chico" data-estado="${esc(r.id)}:no_vino">No vino</button>`)}</div>`;
  return `
  <div class="card">
    <div class="fila entre">
      <div class="fila"><span class="hora">${esc(hhmm(r.hora))}</span>
        <div>${c ? `<a class="nombre" href="#/cliente/${esc(c.id)}">${esc(c.nombre)}</a>` : `<span class="nombre">${esc(r.nombre)}</span> <span class="chip">Sin ficha</span>`}
        <div class="mute">${esc(detalle)}</div></div>
      </div>
      ${acciones}
    </div>
    ${si(i.alertas.length, `<div class="chips">${chipsAlertas(i.alertas)}</div>`)}
    ${si(r.notas, `<div class="mute mt-6">Reserva: ${esc(r.notas)}</div>`)}
    ${si(datos.length, `<div class="datos mt-8">${datos.join("<br>")}</div>`)}
    ${cada(i.notas, (n) => `<div class="nota mute">“${esc(n.texto)}”${si(n.autor, ` — ${esc(n.autor)}`)}</div>`)}
  </div>`;
}

// ---------------------------------------------------------------- Clientes

function tarjetaCliente(c) {
  return `
    <a class="card bloque" href="#/cliente/${esc(c.id)}">
      <div class="fila entre"><span class="nombre">${esc(c.nombre)}</span><span class="mute">${esc(c.telefono || "")}</span></div>
      ${si(c.empresa, `<div class="mute">${esc(c.empresa)}</div>`)}
      <div class="chips">${chipsAlertas(alertasResumen(c))}</div>
    </a>`;
}

async function vistaClientes() {
  vista.innerHTML = `
    <div class="buscador"><label for="q" class="oculto">Buscar cliente</label>
      <input id="q" type="search" placeholder="Buscar por nombre, teléfono o empresa" autocomplete="off" maxlength="120"></div>
    <div id="res" aria-live="polite"></div>
    <div id="mas"></div>
    <div class="mt-10"><a class="btn pri" href="#/cliente/nuevo">+ Nuevo cliente</a></div>`;
  const q = $("#q"), res = $("#res"), mas = $("#mas");
  let t, pedido = 0;
  const buscar = async (offset = 0) => {
    const n = ++pedido;
    let p;
    try { p = await api(`/clientes?offset=${offset}&q=` + encodeURIComponent(q.value)); }
    catch (e) { if (n === pedido) res.innerHTML = `<div class="vacio">${esc(mensajeError(e))}</div>`; return; }
    if (n !== pedido) return; // llegó una respuesta vieja
    const html = cada(p.items, tarjetaCliente);
    if (offset === 0) {
      res.innerHTML = html || `<div class="vacio">${esc(q.value ? "No encontramos a nadie con eso." : "Todavía no hay clientes cargados.")}</div>`;
    } else res.insertAdjacentHTML("beforeend", html);
    mas.innerHTML = si(p.hay_mas, `<button type="button" class="mt-10" data-offset="${esc(p.offset + p.limite)}">Ver más</button>`);
    const b = $("[data-offset]", mas);
    if (b) b.addEventListener("click", () => buscar(Number(b.dataset.offset)));
  };
  q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => buscar(0), 200); });
  q.focus();
  buscar(0);
}

async function vistaCliente(id) {
  vista.innerHTML = `<div class="vacio">Cargando…</div>`;
  const c = await api("/clientes/" + encodeURIComponent(id));
  const campos = [
    ["Teléfono", c.telefono], ["Email", c.email], ["Empresa", c.empresa], ["Cargo", c.cargo],
    ["Cumpleaños", c.cumpleanos && fechaCorta(c.cumpleanos)], ["Aniversario", c.aniversario && fechaCorta(c.aniversario)],
    ["Familia / acompañantes", c.familiares], ["Idioma", c.idioma], ["Cómo nos conoció", c.como_nos_conocio],
    ["Platos favoritos", c.platos_favoritos], ["Vinos favoritos", c.vinos_favoritos], ["Punto de la carne", c.punto_carne],
    ["Mesa preferida", c.mesa_preferida], ["Preferencias de servicio", c.preferencias_servicio],
    ["No le gusta", c.no_le_gusta], ["Notas para el equipo", c.notas_equipo],
    ["WhatsApp", c.consentimiento_whatsapp ? "Aceptó recibir mensajes" : "Sin consentimiento"],
    ["Datos personales", c.consentimiento_datos
      ? `Dio su consentimiento (${fechaCorta(c.consentimiento_datos_fecha)}${c.consentimiento_datos_por_nombre ? ", registró " + c.consentimiento_datos_por_nombre : ""})`
      : "Sin consentimiento registrado"],
  ].filter(([, v]) => v);
  const alertas = [];
  if (c.nivel === "vip") alertas.push({ tipo: "vip", texto: "VIP" });
  if (c.nivel === "frecuente") alertas.push({ tipo: "frecuente", texto: "Frecuente" });

  vista.innerHTML = `
    <div class="fila entre"><h1 class="m-0">${esc(c.nombre)}</h1>
      ${si(puede("gerente"), `<a class="btn chico" href="#/cliente/${esc(c.id)}/editar">Editar</a>`)}</div>
    <div class="chips mb-12">${chipsAlertas(alertas)}<span class="chip">${esc(c.visitas.length)} visitas</span></div>

    ${si(!c.consentimiento_datos, `<div class="card consentimiento" role="note"><b>Sin consentimiento de datos.</b> Pedile al cliente su consentimiento para guardar sus datos (Ley 25.326)${esc(puede("gerente") ? " y registralo en Editar." : "; un gerente lo registra en la ficha.")}</div>`)}

    <form id="f-nota" class="card nota-rapida">
      <label for="nota-texto" class="mt-0">Lo que escuchamos en la mesa</label>
      <textarea id="nota-texto" name="texto" required maxlength="2000" placeholder="Ej: festeja el ascenso del hijo, Tomás. Le encantó el Malbec de Pedernal."></textarea>
      <div class="fila mt-8"><span class="mute flex1">Se guarda a nombre de ${esc(sesion.usuario.nombre)}</span><button type="submit" class="pri">Guardar nota</button></div>
    </form>

    ${si(c.alergias, `<div class="card salud"><b>Alergias y restricciones</b><div>${esc(c.alergias)}</div>
      <div class="mute">Dato de salud: usar solo para el servicio.</div></div>`)}

    <h2>Notas del equipo</h2>
    ${c.notas.length ? cada(c.notas, (n) => `<div class="nota">${esc(n.texto)}
      <div class="fila entre"><span class="mute">${esc(fechaHora(n.creado))}${si(n.autor_nombre, ` · ${esc(n.autor_nombre)}`)}</span>
      ${si(puede("gerente") || n.autor_id === sesion.usuario.id, `<button type="button" class="chico link" data-borrar-nota="${esc(n.id)}">Borrar</button>`)}</div></div>`)
      : `<div class="mute">Sin notas todavía.</div>`}

    <h2>Leyendas</h2>
    ${cada(c.leyendas, (l) => `
      <div class="leyenda">
        <div class="fila entre"><b>${esc(l.gesto)}</b>
          ${puede("gerente") ? `<label class="oculto" for="ley-${esc(l.id)}">Estado</label><select id="ley-${esc(l.id)}" class="select-chico" data-leyenda="${esc(l.id)}">
            ${cada(["idea", "preparada", "hecha"], (e) => `<option ${si(e === l.estado, "selected")}>${esc(e)}</option>`)}
          </select>` : `<span class="chip">${esc(l.estado)}</span>`}</div>
        <div class="mute">Porque: ${esc(l.disparador)}${si(l.responsable, ` · ${esc(l.responsable)}`)}${si(l.fecha_objetivo, ` · para el ${esc(fechaCorta(l.fecha_objetivo))}`)}${si(l.costo, ` · ${esc(plata(l.costo))}`)}</div>
        ${si(l.reaccion, `<div>Reacción: ${esc(l.reaccion)}</div>`)}
      </div>`)}
    ${si(!c.leyendas.length, `<div class="mute">Sin leyendas.</div>`)}
    ${si(puede("gerente"), `<details class="card mt-10"><summary><b>+ Nueva leyenda</b></summary>
      <form id="f-leyenda">
        ${campo("disparador", "Qué sabemos (disparador)", { extra: 'required maxlength="500" placeholder="Cumple 50 el sábado"' })}
        ${campo("gesto", "Gesto", { extra: 'required maxlength="500" placeholder="Copa de espumante y vela en el postre"' })}
        <div class="grid2">
          ${campo("responsable", "Responsable", { extra: 'maxlength="80"' })}
          ${campo("fecha_objetivo", "Para el día", { tipo: "date" })}
          ${campo("costo", "Costo estimado ($)", { extra: CAMPO_PLATA })}
        </div>
        <button type="submit" class="pri mt-10">Guardar leyenda</button>
      </form>
    </details>`)}

    <h2>Visitas</h2>
    ${cada(c.visitas, (v) => `<div class="card"><div class="fila entre"><b>${esc(fechaCorta(v.fecha))}</b>
      <span class="mute">${esc([v.mesa && "Mesa " + v.mesa, v.personas && v.personas + " pers."].filter(Boolean).join(" · "))}</span></div>
      <div class="mute">${esc([v.ocasion, v.total && plata(v.total), v.satisfaccion && "Satisfacción " + v.satisfaccion + "/5", v.autor_nombre && "Cargó: " + v.autor_nombre].filter(Boolean).join(" · "))}</div>
      ${si(v.notas, `<div>${esc(v.notas)}</div>`)}
      ${resumenWhatsapp(v.encuesta_whatsapp)}
      ${si(v.encuesta || v.fecha >= sumarDias(hoyISO(), -1), '<div class="mt-8">' + botonEncuesta("#/encuesta?visita=" + v.id + "&desde=cliente", v.encuesta) + "</div>")}</div>`) || `<div class="mute">Sin visitas registradas.</div>`}
    <details class="card mt-10"><summary><b>+ Registrar visita sin reserva</b></summary>
      <form id="f-visita">
        <div class="grid2">
          ${campo("fecha", "Fecha", { tipo: "date", valor: hoyISO(), extra: `max="${esc(hoyISO())}"` })}
          ${campo("mesa", "Mesa", { extra: 'maxlength="40"' })}
          ${campo("personas", "Personas", { tipo: "number", extra: 'min="1" max="100"' })}
          ${campo("ocasion", "Ocasión", { extra: 'maxlength="120"' })}
          ${campo("total", "Total ($)", { extra: CAMPO_PLATA })}
        </div>
        ${area("notas", "Notas")}
        <button type="submit" class="pri mt-10">Guardar visita</button>
      </form>
    </details>

    <h2>Ficha</h2>
    <div class="card"><dl>${cada(campos, ([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`)}</dl></div>
    <div class="fila mt-20">
      <a class="btn" href="#/reserva/nueva?cliente=${esc(c.id)}">+ Reserva para ${esc(c.nombre.split(" ")[0])}</a>
      ${si(puede("gerente"), `<button type="button" id="fusionar">Fusionar con otra ficha</button>`)}
      ${si(puede("dueno"), `<button type="button" id="exportar">Exportar datos</button>`)}
      ${si(puede("gerente"), `<button type="button" class="peligro" id="borrar">Borrar ficha</button>`)}
    </div>
    ${si(puede("gerente"), `<p class="mute">Si el cliente pide que borremos sus datos (Ley 25.326), usá “Borrar ficha”: se elimina todo su historial y sus reservas pasadas quedan anónimas.</p>`)}
  `;

  const recargar = () => vistaCliente(c.id);
  alEnviar($("#f-nota"), async (d, idem) => {
    await api(`/clientes/${c.id}/notas`, { method: "POST", body: d, idem });
    toast("Nota guardada");
    recargar();
  });
  alEnviar($("#f-visita"), async (d, idem) => {
    await api(`/clientes/${c.id}/visitas`, { method: "POST", body: d, idem });
    toast("Visita registrada");
    recargar();
  });
  if ($("#f-leyenda")) alEnviar($("#f-leyenda"), async (d, idem) => {
    await api(`/clientes/${c.id}/leyendas`, { method: "POST", body: d, idem });
    toast("Leyenda creada");
    recargar();
  });
  $$("[data-borrar-nota]", vista).forEach((b) => b.addEventListener("click", async () => {
    if (!(await confirmar("Borrar nota", "¿Borrar esta nota? No se puede deshacer.", { si: "Borrar", peligro: true }))) return;
    try { await api("/notas/" + b.dataset.borrarNota, { method: "DELETE" }); toast("Nota borrada"); recargar(); }
    catch (e) { toast(mensajeError(e)); }
  }));
  $$("[data-leyenda]", vista).forEach((sel) => sel.addEventListener("change", async () => {
    const l = c.leyendas.find((x) => String(x.id) === sel.dataset.leyenda);
    const { disparador, gesto, costo, responsable, fecha_objetivo } = l;
    let reaccion = l.reaccion;
    if (sel.value === "hecha") {
      const r = await pedirTexto("Leyenda hecha", "¿Cómo reaccionó el cliente?", reaccion || "");
      if (r !== null) reaccion = r || null;
    }
    try {
      await api(`/leyendas/${l.id}`, { method: "PUT", body: { disparador, gesto, costo, responsable, fecha_objetivo, estado: sel.value, reaccion } });
      toast("Leyenda actualizada");
      recargar();
    } catch (e) { toast(mensajeError(e)); sel.value = l.estado; }
  }));
  if ($("#borrar")) $("#borrar").addEventListener("click", async () => {
    const ok = await confirmar("Borrar ficha", `¿Borrar la ficha de ${c.nombre} con todas sus notas, visitas y leyendas? Sus reservas pendientes se borran y las pasadas quedan anónimas. No se puede deshacer.`, { si: "Borrar ficha", peligro: true });
    if (!ok) return;
    try { await api("/clientes/" + c.id, { method: "DELETE" }); toast("Ficha borrada"); location.hash = "#/clientes"; }
    catch (e) { toast(mensajeError(e)); }
  });
  if ($("#fusionar")) $("#fusionar").addEventListener("click", () => fusionar(c));
  if ($("#exportar")) $("#exportar").addEventListener("click", () => exportar(c));
}

async function fusionar(c) {
  const v = await dialogo({
    titulo: `Fusionar con la ficha de ${c.nombre}`,
    cuerpo: `<p>Buscá la ficha duplicada. Sus notas, visitas, leyendas y reservas pasan a esta ficha, y la duplicada se borra.</p>
      <label for="dlg-q">Buscar ficha duplicada</label><input id="dlg-q" type="search" autocomplete="off" maxlength="120">
      <div id="dlg-res" aria-live="polite"></div>`,
    botones: [{ valor: "cancelar", texto: "Cancelar" }],
    alAbrir: (d) => {
      const q = $("#dlg-q", d), res = $("#dlg-res", d);
      let t;
      q.value = c.nombre.split(" ")[0];
      const buscar = async () => {
        const lista = (await sugerenciasPorNombre(q.value)).filter((x) => x.id !== c.id);
        res.innerHTML = cada(lista, (x) => `<div class="sugerencia fila entre"><span><b>${esc(x.nombre)}</b>${si(x.telefono, ` · ${esc(x.telefono)}`)}</span>
          <button value="c:${esc(x.id)}" class="chico">Fusionar</button></div>`) || `<p class="mute">Sin resultados.</p>`;
      };
      q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(buscar, 200); });
      q.focus();
      buscar();
    },
  });
  if (!v || !v.startsWith("c:")) return;
  const otro = await api("/clientes/" + v.slice(2));
  const ok = await confirmar("Confirmar fusión",
    `La ficha de ${otro.nombre} se borra y todo su historial pasa a ${c.nombre}. No se puede deshacer.`, { si: "Fusionar", peligro: true });
  if (!ok) return;
  try { await api(`/clientes/${c.id}/fusionar`, { method: "POST", body: { otro_id: otro.id } }); toast("Fichas fusionadas"); vistaCliente(c.id); }
  catch (e) { toast(mensajeError(e)); }
}

async function exportar(c) {
  try {
    const r = await fetch(`/api/clientes/${c.id}/exportar`, { credentials: "same-origin", cache: "no-store" });
    if (!r.ok) throw new ErrorApi(r.status, await r.json().catch(() => ({})));
    const url = URL.createObjectURL(await r.blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: `cliente-${c.id}.json` });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (e) { toast(e instanceof TypeError ? "No hay conexión." : mensajeError(e)); }
}

async function vistaEditarCliente(id) {
  const c = id ? await api("/clientes/" + encodeURIComponent(id)) : { nivel: "normal" };
  const v = (k) => c[k] || "";
  vista.innerHTML = `
    <h1>${esc(id ? "Editar " + c.nombre : "Nuevo cliente")}</h1>
    <form id="f" class="card">
      <div class="grid2">
        ${campo("nombre", "Nombre y apellido *", { valor: v("nombre"), extra: 'required maxlength="120"' })}
        ${campo("telefono", "Teléfono", { tipo: "tel", valor: v("telefono"), extra: 'inputmode="tel" maxlength="40"' })}
        ${campo("email", "Email", { tipo: "email", valor: v("email"), extra: 'maxlength="254"' })}
        ${selector("nivel", "Nivel", [["normal", "Normal"], ["frecuente", "Frecuente"], ["vip", "VIP"]], c.nivel)}
        ${campo("cumpleanos", "Cumpleaños", { tipo: "date", valor: v("cumpleanos"), extra: `max="${esc(hoyISO())}"` })}
        ${campo("aniversario", "Aniversario", { tipo: "date", valor: v("aniversario"), extra: `max="${esc(hoyISO())}"` })}
        ${campo("empresa", "Empresa", { valor: v("empresa"), extra: 'maxlength="120"' })}
        ${campo("cargo", "Cargo", { valor: v("cargo"), extra: 'maxlength="120"' })}
        ${campo("idioma", "Idioma", { valor: v("idioma"), extra: 'maxlength="40"' })}
        ${campo("como_nos_conocio", "Cómo nos conoció", { valor: v("como_nos_conocio"), extra: 'maxlength="120"' })}
        ${campo("punto_carne", "Punto de la carne", { valor: v("punto_carne"), extra: 'maxlength="40"' })}
        ${campo("mesa_preferida", "Mesa preferida", { valor: v("mesa_preferida"), extra: 'maxlength="40"' })}
      </div>
      ${area("alergias", "Alergias y restricciones (dato de salud)", { valor: v("alergias"), ph: "Celíaco, sin frutos secos…" })}
      ${area("platos_favoritos", "Platos favoritos", { valor: v("platos_favoritos") })}
      ${area("vinos_favoritos", "Vinos favoritos", { valor: v("vinos_favoritos") })}
      ${area("preferencias_servicio", "Preferencias de servicio", { valor: v("preferencias_servicio"), ph: "Le gusta que le expliquen los cortes, prefiere agua sin gas a temperatura…" })}
      ${area("no_le_gusta", "Lo que no le gusta", { valor: v("no_le_gusta") })}
      ${area("familiares", "Familia y acompañantes", { valor: v("familiares"), ph: "Esposa Laura, hijo Tomás (12)" })}
      ${area("notas_equipo", "Notas para el equipo", { valor: v("notas_equipo") })}
      <label class="check"><input type="checkbox" name="consentimiento_datos" ${si(c.consentimiento_datos, "checked")}>
        Dio su consentimiento para que guardemos sus datos (Ley 25.326)</label>
      <label class="check"><input type="checkbox" name="consentimiento_whatsapp" ${si(c.consentimiento_whatsapp, "checked")}>
        Aceptó recibir mensajes por WhatsApp</label>
      <div class="fila mt-16"><button type="submit" class="pri">Guardar</button>
        <a class="btn" href="${esc(id ? "#/cliente/" + id : "#/clientes")}">Cancelar</a></div>
    </form>`;
  alEnviar($("#f"), async (d, idem) => {
    const r = await api(id ? "/clientes/" + id : "/clientes", { method: id ? "PUT" : "POST", body: d, idem: id ? undefined : idem });
    toast("Guardado");
    location.hash = "#/cliente/" + r.id;
  });
}

// ---------------------------------------------------------------- Reservas

async function vistaNuevaReserva(params) {
  let cliente = params.get("cliente") ? await api("/clientes/" + encodeURIComponent(params.get("cliente"))) : null;
  vista.innerHTML = `
    <h1>Nueva reserva</h1>
    <form id="f" class="card">
      <div class="grid2">
        ${campo("nombre", "Nombre *", { valor: cliente?.nombre || "", extra: 'required autocomplete="off" maxlength="120"' })}
        ${campo("telefono", "Teléfono", { tipo: "tel", valor: cliente?.telefono || "", extra: 'inputmode="tel" autocomplete="off" maxlength="40"' })}
      </div>
      <div id="sug" aria-live="polite"></div>
      <div class="grid2">
        ${campo("fecha", "Fecha *", { tipo: "date", valor: params.get("fecha") || hoyISO(), extra: "required" })}
        ${campo("hora", "Hora", { tipo: "time", valor: "21:00" })}
        ${campo("personas", "Personas", { tipo: "number", valor: "2", extra: 'min="1" max="100"' })}
        ${campo("mesa", "Mesa", { extra: 'maxlength="40" placeholder="Cava 11"' })}
        ${campo("ocasion", "Ocasión", { extra: 'maxlength="120" placeholder="Cumpleaños, negocios, aniversario…"' })}
        ${selector("origen", "Por dónde llegó", [["whatsapp", "WhatsApp"], ["telefono", "Teléfono"], ["presencial", "Presencial"]], "whatsapp")}
      </div>
      ${area("notas", "Notas de la reserva", { ph: "Pide mesa tranquila, viene con clientes de la minera…", max: 1000 })}
      <div class="fila mt-16"><button type="submit" class="pri">Guardar reserva</button><a class="btn" href="#/hoy">Cancelar</a></div>
    </form>`;

  const f = $("#f"), sug = $("#sug");
  let t;
  const pintarVinculo = () => {
    sug.innerHTML = si(cliente, `<div class="sugerencia fila entre"><span>Se vincula a la ficha de <b>${esc(cliente?.nombre)}</b></span>
      <button type="button" class="chico" id="desvincular">No es esta persona</button></div>`);
    if (cliente) $("#desvincular").addEventListener("click", () => { cliente = null; pintarVinculo(); });
  };
  const buscar = async () => {
    if (cliente) return;
    const q = f.telefono.value.replace(/\D/g, "").length >= 6 ? f.telefono.value : f.nombre.value;
    if (q.trim().length < 3) { sug.innerHTML = ""; return; }
    const lista = await sugerenciasPorNombre(q);
    sug.innerHTML = cada(lista.slice(0, 4), (c) => `<div class="sugerencia fila entre">
      <span>¿Es <b>${esc(c.nombre)}</b>${si(c.telefono, ` (${esc(c.telefono)})`)}?</span>
      <button type="button" class="chico" data-id="${esc(c.id)}">Sí, usar ficha</button></div>`);
    $$("[data-id]", sug).forEach((b) => b.addEventListener("click", async () => {
      cliente = await api("/clientes/" + b.dataset.id);
      f.nombre.value = cliente.nombre;
      if (cliente.telefono) f.telefono.value = cliente.telefono;
      pintarVinculo();
    }));
  };
  f.nombre.addEventListener("input", () => { clearTimeout(t); t = setTimeout(buscar, 250); });
  f.telefono.addEventListener("input", () => { clearTimeout(t); t = setTimeout(buscar, 250); });
  pintarVinculo();

  alEnviar(f, async (d, idem) => {
    d.cliente_id = cliente ? cliente.id : null;
    if (!d.cliente_id && !d.telefono && !f.dataset.eleccion) {
      // sin teléfono ni ficha: que la persona decida, para no duplicar fichas
      const eleccion = await elegirFicha(d.nombre, "Guardar sin ficha");
      if (!eleccion) return;
      f.dataset.eleccion = JSON.stringify(eleccion);
    }
    if (f.dataset.eleccion) {
      const e = JSON.parse(f.dataset.eleccion);
      if (e.cliente_id) d.cliente_id = e.cliente_id;
      if (e.crear_ficha) d.crear_ficha = true;
    }
    await api("/reservas", { method: "POST", body: d, idem });
    toast("Reserva guardada");
    location.hash = "#/hoy?fecha=" + d.fecha;
  });
}

// ---------------------------------------------------------------- Encuesta de los 3 minutos
// Apenas se sirven los platos. Pasados los 3 minutos ya no se arregla un plato: solo queda invitar.

const PREGUNTAS = [["temperatura", "Temperatura del plato"], ["punto_carne", "Punto de la carne", true], ["sabor", "Sabor y sazón"], ["presentacion", "Presentación"]];
const SOLUCIONES = [["se_corrigio", "Se corrigió"], ["se_cambio", "Se cambió el plato"], ["se_invito", "Se invitó"], ["no_quiso_cambio", "El cliente no quiso cambio"]];
const NOMBRE_SOLUCION = Object.fromEntries(SOLUCIONES);

const linkEncuesta = (e) => (e.visita_id ? "#/encuesta?visita=" + e.visita_id : "#/encuesta?reserva=" + e.reserva_id);

function botonEncuesta(href, e) {
  if (!e) return `<a class="btn chico pri" href="${esc(href)}">Encuesta 3 min</a>`;
  if (e.todo_bien) return `<a class="btn chico encuesta-ok" href="${esc(href)}">Encuesta: todo bien</a>`;
  return `<a class="btn chico encuesta-mal" href="${esc(href)}">Falló: ${esc(e.problemas.join(", "))}</a>`;
}

function resumenEncuesta(e) {
  return `${si(e.todo_bien, `<b class="txt-ok">✓ Todo perfecto</b>`)}
    ${si(!e.todo_bien, `<b class="txt-mal">Falló: ${esc(e.problemas.join(", "))}</b>
       <div>${esc(e.plato || "")}${si(e.solucion && e.solucion !== "se_invito", ` · ${esc(NOMBRE_SOLUCION[e.solucion])}`)}</div>`)}
    ${si(e.invitado, `<div>Se invitó: ${esc(e.invitado)}${si(e.costo_invitado, ` (${esc(plata(e.costo_invitado))})`)}</div>`)}
    ${si(e.comentario, `<div class="mute">“${esc(e.comentario)}”</div>`)}`;
}

// Para el gerente en Hoy: cuántas se hicieron, cuánto se invitó y el detalle de lo que falló
function resumenEncuestasDia(enc) {
  if (!enc || !enc.hechas) return "";
  return `<h2>Encuesta de los 3 minutos</h2>
    <div class="card">${esc(enc.hechas)} hechas · ${esc(enc.con_problemas)} con problemas${si(enc.total_invitado !== "0.00", ` · Invitado: <b>${esc(plata(enc.total_invitado))}</b>`)}</div>
    ${cada(enc.encuestas.filter((e) => !e.todo_bien), (e) => `<a class="card bloque" href="${esc(linkEncuesta(e))}">
      <div class="fila entre"><b>${esc([e.mesa && "Mesa " + e.mesa, e.nombre].filter(Boolean).join(" · "))}</b><span class="mute">${esc(e.autor_nombre || "")}</span></div>
      ${resumenEncuesta(e)}</a>`)}`;
}

function opcion(name, valor, texto, marcada) {
  const id = "c" + ++_idCampo;
  return `<input type="radio" id="${esc(id)}" name="${esc(name)}" value="${esc(valor)}" ${si(marcada, "checked")}><label for="${esc(id)}" class="op-${esc(valor)}">${esc(texto)}</label>`;
}

function pregunta(name, texto, noAplica) {
  return `<fieldset class="pregunta"><legend>${esc(texto)}</legend><div class="opciones">
    ${opcion(name, "bien", "Bien", true)}${opcion(name, "mal", "Mal", false)}${si(noAplica, opcion(name, "no_aplica", "No aplica", false))}</div></fieldset>`;
}

async function vistaEncuesta(params) {
  vista.innerHTML = `<div class="vacio">Cargando…</div>`;
  const q = params.get("reserva") ? "reserva_id=" + encodeURIComponent(params.get("reserva")) : "visita_id=" + encodeURIComponent(params.get("visita") || "");
  const m = await api("/encuestas/mesa?" + q);
  const volver = params.get("desde") === "cliente" && m.cliente_id ? "#/cliente/" + m.cliente_id : "#/hoy?fecha=" + m.fecha;
  const titulo = [m.mesa && "Mesa " + m.mesa, m.nombre, m.personas && m.personas + " pers."].filter(Boolean).join(" · ");
  if (m.encuesta) return verEncuesta(m.encuesta, titulo, volver);

  vista.innerHTML = `
    <h1>Encuesta de los 3 minutos</h1>
    <p class="mute">${esc(titulo)}</p>
    <form id="f-encuesta" class="card" novalidate>
      <button type="button" class="ok enorme" id="todo-bien">✓ Todo perfecto</button>
      <h2>O marcá lo que falló</h2>
      ${cada(PREGUNTAS, ([name, texto, noAplica]) => pregunta(name, texto, noAplica))}
      <div id="fallo" hidden>
        ${campo("plato", "¿Qué plato?", { extra: 'maxlength="120" placeholder="Ojo de bife" autocomplete="off"' })}
        <fieldset class="pregunta"><legend>¿Qué se hizo?</legend>
          <div class="opciones dos">${cada(SOLUCIONES, ([v, t]) => opcion("solucion", v, t, false))}</div></fieldset>
        <div id="invito" class="grid2" hidden>
          ${campo("invitado", "¿Qué se invitó?", { extra: 'maxlength="200" placeholder="Postre y copa de espumante"' })}
          ${campo("costo_invitado", "Costo ($)", { extra: CAMPO_PLATA })}
        </div>
        ${area("comentario", "Comentario (opcional)", { max: 1000 })}
      </div>
      <div class="fila mt-16"><button type="submit" class="pri">Guardar</button><a class="btn" href="${esc(volver)}">Cancelar</a></div>
    </form>`;

  const f = $("#f-encuesta");
  const fallo = () => PREGUNTAS.some(([n]) => formDatos(f)[n] === "mal");
  const actualizar = () => {
    $("#fallo").hidden = !fallo();
    $("#invito").hidden = !(fallo() && formDatos(f).solucion === "se_invito");
  };
  f.addEventListener("change", actualizar);
  $("#todo-bien").addEventListener("click", () => {
    // lo marcado "Mal" vuelve a "Bien"; "No aplica" en la carne se respeta
    $$('input[type=radio][value="mal"]:checked', f).forEach((r) => ($('input[name="' + r.name + '"][value="bien"]', f).checked = true));
    actualizar();
    f.requestSubmit();
  });
  alEnviar(f, async (d, idem) => {
    const mesa = m.visita_id ? { visita_id: m.visita_id } : { reserva_id: m.reserva_id };
    await api("/encuestas", { method: "POST", body: { ...d, ...mesa }, idem });
    toast(fallo() ? "Encuesta guardada" : "Encuesta guardada: todo perfecto");
    location.hash = volver;
  });
}

function verEncuesta(e, titulo, volver) {
  vista.innerHTML = `
    <h1>Encuesta de los 3 minutos</h1>
    <p class="mute">${esc(titulo)}</p>
    <div class="card">${resumenEncuesta(e)}
      <div class="mute mt-8">${esc(fechaHora(e.creado))}${si(e.autor_nombre, ` · ${esc(e.autor_nombre)}`)}</div></div>
    <div class="fila mt-16"><a class="btn pri" href="${esc(volver)}">Volver</a>
      ${si(puede("gerente") || e.autor_id === sesion.usuario.id, `<button type="button" class="peligro" id="borrar-encuesta">Borrar para cargarla de nuevo</button>`)}</div>`;
  if ($("#borrar-encuesta")) $("#borrar-encuesta").addEventListener("click", async () => {
    if (!(await confirmar("Borrar encuesta", "¿Borrar esta encuesta para cargarla de nuevo?", { si: "Borrar", peligro: true }))) return;
    try { await api("/encuestas/" + e.id, { method: "DELETE" }); toast("Encuesta borrada"); router(); }
    catch (err) { toast(mensajeError(err)); }
  });
}

// ---------------------------------------------------------------- Encuesta por WhatsApp del día siguiente

const CALIF = { excelente: "Excelente", buena: "Buena", regular: "Regular", mala: "Mala", no_tomo: "No tomó vino" };
const VOLVERIA = { si: "Sí, seguro", tal_vez: "Tal vez", no: "No" };

// En Hoy: encuestas para mandar (todos) y clientes para llamar (gerente)
function seccionSeguimiento(seg) {
  if (!seg || (!seg.para_enviar.length && !seg.para_llamar.length)) return "";
  return `
    ${si(seg.para_llamar.length, `<h2>Para llamar</h2>` + cada(seg.para_llamar, (i) => `<div class="card llamar">
      <div class="fila entre"><a class="nombre" href="#/cliente/${esc(i.cliente_id)}">${esc(i.nombre)}</a>
        <span class="mute">Vino ${esc(fechaCorta(i.fecha))}${si(i.mesa, ` · Mesa ${esc(i.mesa)}`)}</span></div>
      <div class="mt-6">${esc(i.motivo)}</div>
      <div class="fila mt-8">${si(i.telefono, `<a class="btn chico pri" href="tel:${esc(i.telefono)}">Llamar ${esc(i.telefono)}</a>`)}
        <button type="button" class="chico" data-llamado="${esc(i.visita_id)}">Ya lo llamé</button></div></div>`))}
    ${si(seg.para_enviar.length, `<h2>Encuestas por WhatsApp para enviar</h2>
      <p class="mute">${esc(seg.automatico ? "Salen solas una vez por día. Las que siguen acá no salieron todavía: podés mandarlas con un toque." : "Un toque abre WhatsApp con el mensaje listo: después tocá Enviar.")}</p>` +
      cada(seg.para_enviar, (i) => `<div class="card fila entre">
        <span><a class="nombre" href="#/cliente/${esc(i.cliente_id)}">${esc(i.nombre)}</a>
          <span class="mute"> · vino ${esc(fechaCorta(i.fecha))}</span></span>
        <span class="fila"><button type="button" class="chico ok" data-wsp="${esc(i.visita_id)}">Enviar por WhatsApp</button>
          <button type="button" class="chico" data-omitir="${esc(i.visita_id)}">No enviar</button></span></div>`))}`;
}

async function enviarWhatsapp(btn, fecha) {
  // la ventana se abre dentro del toque, así el navegador no la bloquea; después se le pone el link
  const ventana = window.open("", "_blank");
  btn.disabled = true;
  try {
    const r = await api(`/seguimiento/${btn.dataset.wsp}/enviar`, { method: "POST" });
    if (ventana) { ventana.opener = null; ventana.location.href = r.link; }
    else location.href = r.link;
    toast("Se abrió WhatsApp: tocá Enviar");
    vistaHoy(fecha);
  } catch (e) {
    if (ventana) ventana.close();
    btn.disabled = false;
    toast(mensajeError(e));
  }
}

async function accionSeguimiento(btn, ruta, mensaje, fecha) {
  btn.disabled = true;
  try { await api("/seguimiento/" + ruta, { method: "POST" }); toast(mensaje); vistaHoy(fecha); }
  catch (e) { btn.disabled = false; toast(mensajeError(e)); }
}

function resumenWhatsapp(ew) {
  if (!ew || ew.estado === "omitida") return "";
  if (ew.estado === "enviada") return `<div class="mute mt-6">Encuesta por WhatsApp enviada, sin respuesta todavía.</div>`;
  return `<div class="opinion mt-8"><b>Respondió por WhatsApp:</b>
    experiencia ${esc(CALIF[ew.experiencia])} · vinos ${esc(CALIF[ew.vinos])} · ambiente ${esc(CALIF[ew.ambiente])} · volvería: ${esc(VOLVERIA[ew.volveria])}
    ${si(ew.lo_mejor, `<div>Le gustó: ${esc(ew.lo_mejor)}</div>`)}
    ${si(ew.mejorar, `<div>Mejorar: ${esc(ew.mejorar)}</div>`)}
    ${si(ew.llamado, `<div class="mute">Lo llamó ${esc(ew.llamado_por_nombre || "el gerente")} el ${esc(fechaCorta(ew.llamado))}</div>`)}</div>`;
}

// ---------------------------------------------------------------- Administración (dueño)

async function vistaAdmin() {
  vista.innerHTML = `<div class="vacio">Cargando…</div>`;
  const [usuarios, dispositivos, auditoria] = await Promise.all([
    api("/admin/usuarios"), api("/admin/dispositivos"), api("/admin/auditoria?limite=50"),
  ]);
  const roles = [["mozo", "Mozo"], ["gerente", "Gerente"], ["dueno", "Dueño"]];
  vista.innerHTML = `
    <h1>Equipo y dispositivos</h1>
    <h2>Personas</h2>
    ${cada(usuarios, (u) => `<div class="card fila entre">
      <span><b>${esc(u.nombre)}</b> · ${esc(NOMBRE_ROL[u.rol])}${si(!u.activo, ` <span class="chip">Inactivo</span>`)}</span>
      <button type="button" class="chico" data-editar-u="${esc(u.id)}">Editar</button></div>`)}
    <details class="card"><summary><b>+ Agregar persona</b></summary>
      <form id="f-usuario">
        <div class="grid2">
          ${campo("nombre", "Nombre *", { extra: 'required maxlength="80"' })}
          ${selector("rol", "Rol", roles, "mozo")}
          ${campo("pin", "PIN inicial (4 a 6 números) *", { tipo: "password", extra: 'required inputmode="numeric" pattern="[0-9]{4,6}" autocomplete="new-password"' })}
        </div>
        <button type="submit" class="pri mt-10">Agregar</button>
      </form>
    </details>

    <h2>Dispositivos habilitados</h2>
    ${cada(dispositivos, (d) => `<div class="card">
      <div class="fila entre"><span><b>${esc(d.nombre)}</b> · ${esc(d.tipo === "personal" ? "Personal" : "Compartido")}
        ${si(d.revocado, ` <span class="chip">Revocado</span>`)}${si(d.id === sesion.dispositivo.id, ` <span class="chip">Este</span>`)}</span>
      ${si(!d.revocado, `<span class="fila"><button type="button" class="chico" data-editar-d="${esc(d.id)}">Editar</button>
        <button type="button" class="chico peligro" data-revocar="${esc(d.id)}">Revocar</button></span>`)}</div>
      <div class="mute">Habilitado ${esc(fechaHora(d.creado))} · último uso ${esc(fechaHora(d.ultimo_uso))}</div></div>`)}

    <h2>Auditoría (últimos 50)</h2>
    <div class="card tabla-scroll"><table class="tabla">
      <thead><tr><th>Cuándo</th><th>Quién</th><th>Acción</th><th>Sobre</th></tr></thead>
      <tbody>${cada(auditoria, (a) => `<tr><td>${esc(fechaHora(a.creado))}</td><td>${esc(a.usuario_nombre || "—")}</td>
        <td>${esc(a.accion)}</td><td>${esc(a.entidad)}${si(a.entidad_id, ` #${esc(a.entidad_id)}`)}${si(a.detalle, ` · ${esc(a.detalle)}`)}</td></tr>`)}</tbody>
    </table></div>`;

  alEnviar($("#f-usuario"), async (d) => {
    await api("/admin/usuarios", { method: "POST", body: d });
    toast("Persona agregada");
    vistaAdmin();
  });
  $$("[data-editar-u]", vista).forEach((b) => b.addEventListener("click", () =>
    editarUsuario(usuarios.find((u) => String(u.id) === b.dataset.editarU), roles)));
  $$("[data-editar-d]", vista).forEach((b) => b.addEventListener("click", () =>
    editarDispositivo(dispositivos.find((d) => String(d.id) === b.dataset.editarD))));
  $$("[data-revocar]", vista).forEach((b) => b.addEventListener("click", async () => {
    const d = dispositivos.find((x) => String(x.id) === b.dataset.revocar);
    if (!(await confirmar("Revocar dispositivo", `"${d.nombre}" deja de tener acceso y hay que habilitarlo de nuevo con la clave del restaurante.`, { si: "Revocar", peligro: true }))) return;
    try { await api(`/admin/dispositivos/${d.id}/revocar`, { method: "POST" }); toast("Dispositivo revocado"); vistaAdmin(); }
    catch (e) { toast(mensajeError(e)); }
  }));
}

async function editarUsuario(u, roles) {
  let datos = null;
  const v = await dialogo({
    titulo: `Editar a ${u.nombre}`,
    cuerpo: `<div id="dlg-f">${campo("nombre", "Nombre", { valor: u.nombre, extra: 'required maxlength="80"' })}
      ${selector("rol", "Rol", roles, u.rol)}
      ${campo("pin", "PIN nuevo (dejalo vacío para no cambiarlo)", { tipo: "password", extra: 'inputmode="numeric" pattern="[0-9]{4,6}" autocomplete="new-password"' })}
      <label class="check"><input type="checkbox" name="activo" ${si(u.activo, "checked")}> Activo</label></div>`,
    botones: [
      ...(u.id === sesion.usuario.id ? [] : [{ valor: "eliminar", texto: "Eliminar del equipo", clase: "peligro" }]),
      { valor: "no", texto: "Cancelar" },
      { valor: "ok", texto: "Guardar", clase: "pri" },
    ],
    leer: (d) => (datos = formDatos($("#dlg-f", d))),
  });
  if (v === "eliminar") return eliminarUsuario(u);
  if (v !== "ok") return;
  try { await api(`/admin/usuarios/${u.id}`, { method: "PUT", body: datos }); toast("Guardado"); vistaAdmin(); }
  catch (e) { toast(mensajeError(e)); }
}

async function eliminarUsuario(u) {
  const ok = await confirmar("Eliminar del equipo",
    `${u.nombre} no va a poder entrar más y desaparece de la lista. Lo que cargó (notas, visitas, leyendas) sigue figurando a su nombre.`,
    { si: "Eliminar", peligro: true });
  if (!ok) return;
  try { await api(`/admin/usuarios/${u.id}`, { method: "DELETE" }); toast(`${u.nombre} ya no está en el equipo`); vistaAdmin(); }
  catch (e) { toast(mensajeError(e)); }
}

async function editarDispositivo(dsp) {
  let datos = null;
  const v = await dialogo({
    titulo: `Editar "${dsp.nombre}"`,
    cuerpo: `<div id="dlg-f">${campo("nombre", "Nombre", { valor: dsp.nombre, extra: 'required maxlength="60"' })}
      ${selector("tipo", "Tipo", [["compartido", "Compartido (estación): cierra a los pocos minutos"], ["personal", "Personal (celular): sesión más larga"]], dsp.tipo)}</div>`,
    botones: [{ valor: "no", texto: "Cancelar" }, { valor: "ok", texto: "Guardar", clase: "pri" }],
    leer: (d) => (datos = formDatos($("#dlg-f", d))),
  });
  if (v !== "ok") return;
  try { await api(`/admin/dispositivos/${dsp.id}`, { method: "PUT", body: datos }); toast("Guardado"); vistaAdmin(); }
  catch (e) { toast(mensajeError(e)); }
}

// ---------------------------------------------------------------- Router

async function router() {
  if (!sesion.usuario) return;
  const [ruta, qs] = (location.hash.slice(1) || "/hoy").split("?");
  const params = new URLSearchParams(qs || "");
  const partes = ruta.split("/").filter(Boolean);
  $$(".tabs a").forEach((a) => {
    const seccion = partes[0] === "cliente" || (partes[0] === "encuesta" && params.get("desde") === "cliente") ? "clientes"
      : partes[0] === "encuesta" ? "hoy" : partes[0] || "hoy";
    const on = a.dataset.tab === seccion;
    a.classList.toggle("on", on);
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  window.scrollTo(0, 0);
  try {
    if (partes[0] === "clientes") await vistaClientes();
    else if (partes[0] === "cliente" && partes[1] === "nuevo") await vistaEditarCliente(null);
    else if (partes[0] === "cliente" && partes[2] === "editar") await vistaEditarCliente(partes[1]);
    else if (partes[0] === "cliente") await vistaCliente(partes[1]);
    else if (partes[0] === "reserva") await vistaNuevaReserva(params);
    else if (partes[0] === "encuesta") await vistaEncuesta(params);
    else if (partes[0] === "admin" && puede("dueno")) await vistaAdmin();
    else await vistaHoy(params.get("fecha"));
  } catch (e) {
    if (e instanceof ErrorApi && e.status === 401) return; // ya se mostró el ingreso
    vista.innerHTML = `<div class="vacio">No se pudo cargar: ${esc(mensajeError(e))}<br><br><button type="button" id="reintentar">Reintentar</button></div>`;
    $("#reintentar").addEventListener("click", router);
  }
}

window.addEventListener("hashchange", router);
$("#salir").addEventListener("click", () => cerrarSesion());
const red = () => ($("#estado-red").hidden = navigator.onLine);
window.addEventListener("online", red);
window.addEventListener("offline", red);
red();

(async function iniciar() {
  try {
    const e = await cargarEstado();
    if (!e.usuario) return pantallaPin();
    mostrarApp(true);
    router();
  } catch (e) {
    if (!(e instanceof ErrorApi && e.status === 401)) {
      vista.innerHTML = `<div class="vacio">${esc(mensajeError(e))}<br><br><button type="button" id="reintentar">Reintentar</button></div>`;
      $("#reintentar").addEventListener("click", () => location.reload());
    }
  }
})();

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
