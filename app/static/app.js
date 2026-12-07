"use strict";
// CRM MM Jamonería — PWA sin dependencias. Rutas por hash.

const $ = (s, el = document) => el.querySelector(s);
const vista = $("#vista");

const esc = (v) =>
  v == null ? "" : String(v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function hoyISO() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}
function sumarDias(iso, n) {
  const d = new Date(iso + "T12:00:00");
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}
function fechaLarga(iso) {
  const t = new Date(iso + "T12:00:00").toLocaleDateString("es-AR", { weekday: "long", day: "numeric", month: "long" });
  return t.charAt(0).toUpperCase() + t.slice(1);
}
function fechaCorta(iso) {
  if (!iso) return "";
  return new Date(iso.length === 10 ? iso + "T12:00:00" : iso).toLocaleDateString("es-AR", { day: "numeric", month: "short", year: "numeric" });
}
const hhmm = (t) => (t ? t.slice(0, 5) : "—");
const plata = (n) => (n == null ? "" : "$ " + Number(n).toLocaleString("es-AR", { maximumFractionDigits: 0 }));

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), 2200);
}

async function api(path, opts = {}) {
  const r = await fetch("/api" + path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (r.status === 401) { location.href = "/acceso"; throw new Error("Sin acceso"); }
  if (r.status === 204) return null;
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const msg = typeof data.detail === "string" ? data.detail : "Revisá los datos cargados";
    throw new Error(msg);
  }
  return data;
}

// El nombre de quien carga se recuerda en cada estación (no es un login).
const quien = {
  get: () => localStorage.getItem("crm_quien") || "",
  set: (v) => localStorage.setItem("crm_quien", v.trim()),
};

function formDatos(form) {
  const o = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === "checkbox") o[el.name] = el.checked;
    else if (el.type === "number") o[el.name] = el.value === "" ? null : Number(el.value);
    else o[el.name] = el.value.trim() === "" ? null : el.value.trim();
  }
  return o;
}

function chipsAlertas(alertas) {
  return alertas.map((a) => `<span class="chip ${esc(a.tipo)}">${a.tipo === "alergia" ? "⚠ " : ""}${esc(a.texto)}</span>`).join("");
}

function alertasCliente(c) {
  const a = [];
  if (c.alergias) a.push({ tipo: "alergia", texto: "Alergia: " + c.alergias });
  if (c.nivel === "vip") a.push({ tipo: "vip", texto: "VIP" });
  if (c.nivel === "frecuente") a.push({ tipo: "frecuente", texto: "Frecuente" });
  return a;
}

// ---------------------------------------------------------------- Hoy / briefing

async function vistaHoy(fecha) {
  fecha = fecha || hoyISO();
  vista.innerHTML = `<div class="vacio">Cargando…</div>`;
  const b = await api("/briefing?fecha=" + fecha);
  const llegaron = b.reservas.filter((i) => i.reserva.estado === "llego").length;
  const leyendas = b.reservas.flatMap((i) => i.leyendas.map((l) => ({ ...l, nombre: i.cliente.nombre })));

  vista.innerHTML = `
    <div class="dia">
      <button data-ir="${sumarDias(fecha, -1)}" aria-label="Día anterior">‹</button>
      <h1>${fecha === hoyISO() ? "Hoy · " : ""}${esc(fechaLarga(fecha))}</h1>
      <button data-ir="${sumarDias(fecha, 1)}" aria-label="Día siguiente">›</button>
    </div>
    ${fecha !== hoyISO() ? `<div style="text-align:center;margin-top:6px"><button class="chico" data-ir="${hoyISO()}">Volver a hoy</button></div>` : ""}
    <div class="resumen" style="margin-top:12px">
      <div class="card"><b>${b.reservas.length}</b><span class="mute">reservas</span></div>
      <div class="card"><b>${b.cubiertos}</b><span class="mute">cubiertos</span></div>
      <div class="card"><b>${llegaron}</b><span class="mute">llegaron</span></div>
    </div>

    ${leyendas.length ? `<h2>Leyendas a preparar</h2>` + leyendas.map((l) => `
      <div class="leyenda" data-cliente="${l.cliente_id}" style="cursor:pointer"><b>${esc(l.nombre)}</b> · ${esc(l.gesto)}
        <div class="mute">Porque: ${esc(l.disparador)}${l.responsable ? " · Responsable: " + esc(l.responsable) : ""} · ${esc(l.estado)}</div>
      </div>`).join("") : ""}

    <h2>Reservas</h2>
    ${b.reservas.length ? b.reservas.map(tarjetaReserva).join("") : `<div class="vacio">No hay reservas cargadas para este día.<br><br><a class="btn pri" href="#/reserva/nueva?fecha=${fecha}">Cargar reserva</a></div>`}

    ${b.fechas_especiales_semana.length ? `<h2>Cumpleaños y aniversarios de la semana</h2>` +
      b.fechas_especiales_semana.map((f) => `
        <div class="card link" data-cliente="${f.cliente_id}">
          <div class="fila entre"><span class="nombre">${esc(f.nombre)}</span>
          <span class="chip cumpleanos">${esc(f.tipo)} ${f.dias === 0 ? "HOY" : "en " + f.dias + " d"}</span></div>
          ${f.telefono ? `<div class="mute">${esc(f.telefono)}${f.consentimiento_whatsapp ? " · acepta WhatsApp" : " · sin consentimiento para WhatsApp"}</div>` : ""}
        </div>`).join("") : ""}
  `;

  vista.querySelectorAll("[data-ir]").forEach((b) => (b.onclick = () => (location.hash = "#/hoy?fecha=" + b.dataset.ir)));
  vista.querySelectorAll("[data-cliente]").forEach((el) => (el.onclick = (e) => {
    if (e.target.closest("button,a")) return;
    location.hash = "#/cliente/" + el.dataset.cliente;
  }));
  vista.querySelectorAll("[data-llego]").forEach((btn) => (btn.onclick = async () => {
    btn.disabled = true;
    try { await api(`/reservas/${btn.dataset.llego}/llego`, { method: "POST" }); toast("Llegada registrada"); vistaHoy(fecha); }
    catch (e) { toast(e.message); btn.disabled = false; }
  }));
  vista.querySelectorAll("[data-estado]").forEach((btn) => (btn.onclick = async () => {
    const [id, estado] = btn.dataset.estado.split(":");
    const r = b.reservas.find((i) => String(i.reserva.id) === id).reserva;
    const { cliente, id: _id, ...datos } = r;
    try { await api(`/reservas/${id}`, { method: "PUT", body: { ...datos, estado } }); vistaHoy(fecha); }
    catch (e) { toast(e.message); }
  }));
}

function tarjetaReserva(i) {
  const r = i.reserva, c = i.cliente;
  const datos = [];
  if (c) {
    if (c.empresa) datos.push(esc(c.empresa) + (c.cargo ? " · " + esc(c.cargo) : ""));
    if (c.vinos_favoritos) datos.push("Vinos: " + esc(c.vinos_favoritos));
    if (c.platos_favoritos) datos.push("Platos: " + esc(c.platos_favoritos));
    if (c.punto_carne) datos.push("Carne: " + esc(c.punto_carne));
    if (c.mesa_preferida) datos.push("Mesa preferida: " + esc(c.mesa_preferida));
    if (c.preferencias_servicio) datos.push("Servicio: " + esc(c.preferencias_servicio));
    if (c.no_le_gusta) datos.push("No le gusta: " + esc(c.no_le_gusta));
    if (c.familiares) datos.push("Familia/acompañantes: " + esc(c.familiares));
    if (c.idioma) datos.push("Idioma: " + esc(c.idioma));
    if (c.notas_equipo) datos.push("Nota: " + esc(c.notas_equipo));
  }
  return `
  <div class="card ${c ? "link" : ""}" ${c ? `data-cliente="${c.id}"` : ""}>
    <div class="fila entre">
      <div class="fila"><span class="hora">${hhmm(r.hora)}</span>
        <div><div class="nombre">${esc(c ? c.nombre : r.nombre)}</div>
        <div class="mute">${r.personas} pers.${r.mesa ? " · Mesa " + esc(r.mesa) : ""}${r.ocasion ? " · " + esc(r.ocasion) : ""}${c ? " · " + c.visitas + " visitas antes" : ""}</div></div>
      </div>
      ${r.estado === "llego" ? `<span class="chip estado-llego">Llegó</span>`
        : r.estado === "no_vino" ? `<span class="chip estado-no_vino">No vino</span>`
        : `<div class="fila"><button class="ok" data-llego="${r.id}">Llegó</button>
           <button class="chico" data-estado="${r.id}:no_vino">No vino</button></div>`}
    </div>
    ${i.alertas.length ? `<div class="chips">${chipsAlertas(i.alertas)}</div>` : ""}
    ${r.notas ? `<div class="mute" style="margin-top:6px">Reserva: ${esc(r.notas)}</div>` : ""}
    ${datos.length ? `<div style="margin-top:8px;font-size:15px">${datos.join("<br>")}</div>` : ""}
    ${i.notas.map((n) => `<div class="nota mute">“${esc(n.texto)}” ${n.autor ? "— " + esc(n.autor) : ""}</div>`).join("")}
  </div>`;
}

// ---------------------------------------------------------------- Clientes

async function vistaClientes() {
  vista.innerHTML = `
    <div class="buscador"><input id="q" type="search" placeholder="Buscar por nombre, teléfono o empresa" autocomplete="off"></div>
    <div id="res"></div>
    <div style="margin-top:10px"><a class="btn pri" href="#/cliente/nuevo">+ Nuevo cliente</a></div>`;
  const q = $("#q"), res = $("#res");
  let t;
  const buscar = async () => {
    const lista = await api("/clientes?q=" + encodeURIComponent(q.value));
    res.innerHTML = lista.length ? lista.map((c) => `
      <div class="card link" data-id="${c.id}">
        <div class="fila entre"><span class="nombre">${esc(c.nombre)}</span><span class="mute">${esc(c.telefono || "")}</span></div>
        ${c.empresa ? `<div class="mute">${esc(c.empresa)}</div>` : ""}
        <div class="chips">${chipsAlertas(alertasCliente(c))}</div>
      </div>`).join("")
      : `<div class="vacio">${q.value ? "No encontramos a nadie con eso." : "Todavía no hay clientes cargados."}</div>`;
    res.querySelectorAll("[data-id]").forEach((el) => (el.onclick = () => (location.hash = "#/cliente/" + el.dataset.id)));
  };
  q.oninput = () => { clearTimeout(t); t = setTimeout(buscar, 200); };
  q.focus();
  buscar();
}

async function vistaCliente(id) {
  vista.innerHTML = `<div class="vacio">Cargando…</div>`;
  const c = await api("/clientes/" + id);
  const campos = [
    ["Teléfono", c.telefono], ["Email", c.email], ["Empresa", c.empresa], ["Cargo", c.cargo],
    ["Cumpleaños", c.cumpleanos && fechaCorta(c.cumpleanos)], ["Aniversario", c.aniversario && fechaCorta(c.aniversario)],
    ["Familia / acompañantes", c.familiares], ["Idioma", c.idioma], ["Cómo nos conoció", c.como_nos_conocio],
    ["Platos favoritos", c.platos_favoritos], ["Vinos favoritos", c.vinos_favoritos], ["Punto de la carne", c.punto_carne],
    ["Mesa preferida", c.mesa_preferida], ["Preferencias de servicio", c.preferencias_servicio],
    ["No le gusta", c.no_le_gusta], ["Notas para el equipo", c.notas_equipo],
    ["WhatsApp", c.consentimiento_whatsapp ? "Aceptó recibir mensajes" : "Sin consentimiento"],
  ].filter(([, v]) => v);

  vista.innerHTML = `
    <div class="fila entre"><h1 style="margin:0">${esc(c.nombre)}</h1><a class="btn chico" href="#/cliente/${c.id}/editar">Editar</a></div>
    <div class="chips" style="margin-bottom:12px">${chipsAlertas(alertasCliente(c))}
      <span class="chip">${c.visitas.length} visitas</span></div>

    <form id="f-nota" class="card nota-rapida">
      <label style="margin-top:0">Lo que escuchamos en la mesa</label>
      <textarea name="texto" required placeholder="Ej: festeja el ascenso del hijo, Tomás. Le encantó el Malbec de Pedernal."></textarea>
      <div class="fila" style="margin-top:8px">
        <input name="autor" placeholder="Tu nombre" value="${esc(quien.get())}" style="flex:1;min-width:140px">
        <button class="pri">Guardar nota</button>
      </div>
    </form>

    ${c.alergias ? `<div class="card salud"><b>Alergias y restricciones</b><div>${esc(c.alergias)}</div>
      <div class="mute">Dato de salud: usar solo para el servicio.</div></div>` : ""}

    <h2>Notas del equipo</h2>
    ${c.notas.length ? c.notas.map((n) => `<div class="nota">${esc(n.texto)}
      <div class="mute">${esc(fechaCorta(n.creado))}${n.autor ? " · " + esc(n.autor) : ""}</div></div>`).join("")
      : `<div class="mute">Sin notas todavía.</div>`}

    <h2>Leyendas</h2>
    ${c.leyendas.map((l) => `
      <div class="leyenda">
        <div class="fila entre"><b>${esc(l.gesto)}</b>
          <select data-leyenda="${l.id}" style="width:auto;min-height:38px;padding:4px 8px">
            ${["idea", "preparada", "hecha"].map((e) => `<option ${e === l.estado ? "selected" : ""}>${e}</option>`).join("")}
          </select></div>
        <div class="mute">Porque: ${esc(l.disparador)}${l.responsable ? " · " + esc(l.responsable) : ""}${l.fecha_objetivo ? " · para el " + esc(fechaCorta(l.fecha_objetivo)) : ""}${l.costo ? " · " + plata(l.costo) : ""}</div>
        ${l.reaccion ? `<div>Reacción: ${esc(l.reaccion)}</div>` : ""}
      </div>`).join("")}
    <details class="card" style="margin-top:10px"><summary><b>+ Nueva leyenda</b></summary>
      <form id="f-leyenda">
        <label>Qué sabemos (disparador)</label><input name="disparador" required placeholder="Cumple 50 el sábado">
        <label>Gesto</label><input name="gesto" required placeholder="Copa de espumante y vela en el postre">
        <div class="grid2">
          <div><label>Responsable</label><input name="responsable" value="${esc(quien.get())}"></div>
          <div><label>Para el día</label><input name="fecha_objetivo" type="date"></div>
          <div><label>Costo estimado ($)</label><input name="costo" type="number" min="0"></div>
        </div>
        <button class="pri" style="margin-top:10px">Guardar leyenda</button>
      </form>
    </details>

    <h2>Visitas</h2>
    ${c.visitas.map((v) => `<div class="card"><div class="fila entre"><b>${esc(fechaCorta(v.fecha))}</b>
      <span class="mute">${v.mesa ? "Mesa " + esc(v.mesa) : ""}${v.personas ? " · " + v.personas + " pers." : ""}</span></div>
      <div class="mute">${[v.ocasion, v.mozo && "Mozo: " + v.mozo, v.total && plata(v.total), v.satisfaccion && "Satisfacción " + v.satisfaccion + "/5"].filter(Boolean).map(esc).join(" · ")}</div>
      ${v.notas ? `<div>${esc(v.notas)}</div>` : ""}</div>`).join("") || `<div class="mute">Sin visitas registradas.</div>`}
    <details class="card" style="margin-top:10px"><summary><b>+ Registrar visita sin reserva</b></summary>
      <form id="f-visita">
        <div class="grid2">
          <div><label>Fecha</label><input name="fecha" type="date" value="${hoyISO()}"></div>
          <div><label>Mesa</label><input name="mesa"></div>
          <div><label>Mozo</label><input name="mozo" value="${esc(quien.get())}"></div>
          <div><label>Personas</label><input name="personas" type="number" min="1"></div>
          <div><label>Ocasión</label><input name="ocasion"></div>
          <div><label>Total ($)</label><input name="total" type="number" min="0"></div>
        </div>
        <label>Notas</label><textarea name="notas"></textarea>
        <button class="pri" style="margin-top:10px">Guardar visita</button>
      </form>
    </details>

    <h2>Ficha</h2>
    <div class="card"><dl>${campos.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl></div>
    <div class="fila entre" style="margin-top:20px">
      <a class="btn" href="#/reserva/nueva?cliente=${c.id}">+ Reserva para ${esc(c.nombre.split(" ")[0])}</a>
      <button class="peligro" id="borrar">Borrar ficha</button>
    </div>
    <p class="mute">Si el cliente pide que borremos sus datos (Ley 25.326), usá “Borrar ficha”: se elimina todo su historial.</p>
  `;

  $("#f-nota").onsubmit = async (e) => {
    e.preventDefault();
    const d = formDatos(e.target);
    if (d.autor) quien.set(d.autor);
    try { await api(`/clientes/${c.id}/notas`, { method: "POST", body: d }); toast("Nota guardada"); vistaCliente(c.id); }
    catch (err) { toast(err.message); }
  };
  $("#f-leyenda").onsubmit = async (e) => {
    e.preventDefault();
    try { await api(`/clientes/${c.id}/leyendas`, { method: "POST", body: formDatos(e.target) }); toast("Leyenda creada"); vistaCliente(c.id); }
    catch (err) { toast(err.message); }
  };
  $("#f-visita").onsubmit = async (e) => {
    e.preventDefault();
    try { await api(`/clientes/${c.id}/visitas`, { method: "POST", body: formDatos(e.target) }); toast("Visita registrada"); vistaCliente(c.id); }
    catch (err) { toast(err.message); }
  };
  vista.querySelectorAll("[data-leyenda]").forEach((sel) => (sel.onchange = async () => {
    const l = c.leyendas.find((x) => String(x.id) === sel.dataset.leyenda);
    const { id: _i, cliente_id: _c, creado: _cr, ...datos } = l;
    let reaccion = datos.reaccion;
    if (sel.value === "hecha") reaccion = prompt("¿Cómo reaccionó el cliente?", reaccion || "") ?? reaccion;
    try { await api(`/leyendas/${l.id}`, { method: "PUT", body: { ...datos, estado: sel.value, reaccion } }); toast("Leyenda actualizada"); vistaCliente(c.id); }
    catch (err) { toast(err.message); }
  }));
  $("#borrar").onclick = async () => {
    if (!confirm(`¿Borrar la ficha de ${c.nombre} con todas sus notas y visitas? No se puede deshacer.`)) return;
    await api("/clientes/" + c.id, { method: "DELETE" });
    toast("Ficha borrada");
    location.hash = "#/clientes";
  };
}

async function vistaEditarCliente(id) {
  const c = id ? await api("/clientes/" + id) : { nivel: "normal" };
  const t = (name, label, extra = "") => `<div><label>${label}</label><input name="${name}" value="${esc(c[name] || "")}" ${extra}></div>`;
  const ta = (name, label, ph = "") => `<label>${label}</label><textarea name="${name}" placeholder="${ph}">${esc(c[name] || "")}</textarea>`;
  vista.innerHTML = `
    <h1>${id ? "Editar " + esc(c.nombre) : "Nuevo cliente"}</h1>
    <form id="f" class="card">
      <div class="grid2">
        ${t("nombre", "Nombre y apellido *", "required")}
        ${t("telefono", "Teléfono", 'inputmode="tel"')}
        ${t("email", "Email", 'type="email"')}
        <div><label>Nivel</label><select name="nivel">${["normal", "frecuente", "vip"].map((n) => `<option ${c.nivel === n ? "selected" : ""}>${n}</option>`).join("")}</select></div>
        ${t("cumpleanos", "Cumpleaños", 'type="date"')}
        ${t("aniversario", "Aniversario", 'type="date"')}
        ${t("empresa", "Empresa")}
        ${t("cargo", "Cargo")}
        ${t("idioma", "Idioma")}
        ${t("como_nos_conocio", "Cómo nos conoció")}
        ${t("punto_carne", "Punto de la carne")}
        ${t("mesa_preferida", "Mesa preferida")}
      </div>
      ${ta("alergias", "Alergias y restricciones (dato de salud)", "Celíaco, sin frutos secos…")}
      ${ta("platos_favoritos", "Platos favoritos")}
      ${ta("vinos_favoritos", "Vinos favoritos")}
      ${ta("preferencias_servicio", "Preferencias de servicio", "Le gusta que le expliquen los cortes, prefiere agua sin gas a temperatura…")}
      ${ta("no_le_gusta", "Lo que no le gusta")}
      ${ta("familiares", "Familia y acompañantes", "Esposa Laura, hijo Tomás (12)")}
      ${ta("notas_equipo", "Notas para el equipo")}
      <label style="display:flex;gap:10px;align-items:center;color:var(--ink);font-size:16px;margin-top:14px">
        <input type="checkbox" name="consentimiento_whatsapp" ${c.consentimiento_whatsapp ? "checked" : ""} style="width:24px;min-height:24px">
        Aceptó recibir mensajes por WhatsApp
      </label>
      <div class="fila" style="margin-top:16px"><button class="pri">Guardar</button>
        <a class="btn" href="${id ? "#/cliente/" + id : "#/clientes"}">Cancelar</a></div>
    </form>`;
  $("#f").onsubmit = async (e) => {
    e.preventDefault();
    try {
      const r = await api(id ? "/clientes/" + id : "/clientes", { method: id ? "PUT" : "POST", body: formDatos(e.target) });
      toast("Guardado");
      location.hash = "#/cliente/" + r.id;
    } catch (err) { toast(err.message); }
  };
}

// ---------------------------------------------------------------- Reservas

async function vistaNuevaReserva(params) {
  let cliente = params.get("cliente") ? await api("/clientes/" + params.get("cliente")) : null;
  vista.innerHTML = `
    <h1>Nueva reserva</h1>
    <form id="f" class="card">
      <div class="grid2">
        <div><label>Nombre *</label><input name="nombre" required autocomplete="off" value="${esc(cliente?.nombre || "")}"></div>
        <div><label>Teléfono</label><input name="telefono" inputmode="tel" autocomplete="off" value="${esc(cliente?.telefono || "")}"></div>
      </div>
      <div id="sug"></div>
      <div class="grid2">
        <div><label>Fecha *</label><input name="fecha" type="date" required value="${esc(params.get("fecha") || hoyISO())}"></div>
        <div><label>Hora</label><input name="hora" type="time" value="21:00"></div>
        <div><label>Personas</label><input name="personas" type="number" min="1" value="2"></div>
        <div><label>Mesa</label><input name="mesa" placeholder="Cava 11"></div>
        <div><label>Ocasión</label><input name="ocasion" placeholder="Cumpleaños, negocios, aniversario…"></div>
        <div><label>Por dónde llegó</label><select name="origen"><option>whatsapp</option><option>telefono</option><option>presencial</option></select></div>
      </div>
      <label>Notas de la reserva</label><textarea name="notas" placeholder="Pide mesa tranquila, viene con clientes de la minera…"></textarea>
      <div class="fila" style="margin-top:16px"><button class="pri">Guardar reserva</button><a class="btn" href="#/hoy">Cancelar</a></div>
    </form>`;

  const f = $("#f"), sug = $("#sug");
  let t;
  const pintarVinculo = () => {
    sug.innerHTML = cliente ? `<div class="sugerencia">Se vincula a la ficha de <b>${esc(cliente.nombre)}</b>
      <button type="button" class="chico" id="desvincular">No es esta persona</button></div>` : "";
    if (cliente) $("#desvincular").onclick = () => { cliente = null; pintarVinculo(); };
  };
  const buscar = async () => {
    if (cliente) return;
    const q = f.telefono.value.replace(/\D/g, "").length >= 6 ? f.telefono.value : f.nombre.value;
    if (q.trim().length < 3) { sug.innerHTML = ""; return; }
    const lista = await api("/clientes?q=" + encodeURIComponent(q));
    sug.innerHTML = lista.slice(0, 4).map((c) => `<div class="sugerencia fila entre">
      <span>¿Es <b>${esc(c.nombre)}</b>${c.telefono ? " (" + esc(c.telefono) + ")" : ""}?</span>
      <button type="button" class="chico" data-id="${c.id}">Sí, usar ficha</button></div>`).join("");
    sug.querySelectorAll("[data-id]").forEach((b) => (b.onclick = async () => {
      cliente = await api("/clientes/" + b.dataset.id);
      f.nombre.value = cliente.nombre;
      if (cliente.telefono) f.telefono.value = cliente.telefono;
      pintarVinculo();
    }));
  };
  f.nombre.oninput = f.telefono.oninput = () => { clearTimeout(t); t = setTimeout(buscar, 250); };
  pintarVinculo();

  f.onsubmit = async (e) => {
    e.preventDefault();
    const d = formDatos(f);
    d.cliente_id = cliente ? cliente.id : null;
    try {
      await api("/reservas", { method: "POST", body: d });
      toast("Reserva guardada");
      location.hash = "#/hoy?fecha=" + d.fecha;
    } catch (err) { toast(err.message); }
  };
}

// ---------------------------------------------------------------- Router

async function router() {
  const [ruta, qs] = (location.hash.slice(1) || "/hoy").split("?");
  const params = new URLSearchParams(qs || "");
  const partes = ruta.split("/").filter(Boolean);
  document.querySelectorAll(".tabs a").forEach((a) => a.classList.toggle("on",
    a.dataset.tab === (partes[0] === "cliente" ? "clientes" : partes[0])));
  window.scrollTo(0, 0);
  try {
    if (partes[0] === "clientes") await vistaClientes();
    else if (partes[0] === "cliente" && partes[1] === "nuevo") await vistaEditarCliente(null);
    else if (partes[0] === "cliente" && partes[2] === "editar") await vistaEditarCliente(partes[1]);
    else if (partes[0] === "cliente") await vistaCliente(partes[1]);
    else if (partes[0] === "reserva") await vistaNuevaReserva(params);
    else await vistaHoy(params.get("fecha"));
  } catch (e) {
    vista.innerHTML = `<div class="vacio">No se pudo cargar: ${esc(e.message)}<br><br><button onclick="location.reload()">Reintentar</button></div>`;
  }
}

// Evita guardar dos veces por doble toque: deshabilita el botón mientras se envía.
document.addEventListener("submit", (e) => {
  const b = e.target.querySelector("button:not([type=button])");
  if (!b) return;
  b.disabled = true;
  setTimeout(() => (b.disabled = false), 1500);
}, true);

window.addEventListener("hashchange", router);
const red = () => ($("#estado-red").hidden = navigator.onLine);
window.addEventListener("online", red);
window.addEventListener("offline", red);
red();
router();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
