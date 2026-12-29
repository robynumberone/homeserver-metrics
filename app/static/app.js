const REFRESH_MS = 30_000;
const STALE_SECONDS = 120;
const NS = "http://www.w3.org/2000/svg";
const PAD = { top: 10, right: 12, bottom: 24, left: 46 };
const HEIGHT = 190;

const CHARTS = [
  { key: "cpu", title: "CPU", unit: "%", max: 100, extra: (p) => `peak ${num(p.cpu_max, 1)}%` },
  { key: "mem", title: "Memory", unit: "%", max: 100 },
  { key: "temp", title: "CPU temperature", unit: "°C", max: 100 },
  { key: "disk", title: "Disk", unit: "%", max: 100 },
];

const $ = (id) => document.getElementById(id);
const num = (v, digits = 0) =>
  v == null ? "–" : v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const withUnit = (v, unit) => `${num(v, 1)}${unit === "%" ? "" : " "}${unit}`;
const gib = (bytes) => num(bytes / 2 ** 30, bytes < 100 * 2 ** 30 ? 1 : 0);
const dateTime = (d) =>
  d.toLocaleString("en-GB", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

let range = "24h";
let points = [];
let requestNo = 0;

function svg(tag, attrs, text) {
  const el = document.createElementNS(NS, tag);
  for (const [name, value] of Object.entries(attrs)) el.setAttribute(name, value);
  if (text != null) el.textContent = text;
  return el;
}

function duration(seconds) {
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  if (days) return `${days} d ${hours % 24} h`;
  if (hours) return `${hours} h ${minutes % 60} min`;
  return `${minutes} min`;
}

function setStatus(state, text) {
  $("status").dataset.state = state;
  $("status").querySelector(".text").textContent = text;
}

/* Runs of consecutive points without gaps */
function segments(key) {
  const result = [];
  let current = null;
  points.forEach((p, i) => {
    if (p[key] == null) current = null;
    else if (current) current.push(i);
    else result.push((current = [i]));
  });
  return result;
}

/* Time axis labels: full hours or midnight in local time */
function timeTicks(narrow) {
  const every = { "24h": narrow ? 6 : 4, "7d": narrow ? 2 : 1, "30d": narrow ? 10 : 5 }[range];
  const ticks = [];
  let lastDay = null;
  let dayNo = 0;
  points.forEach((p, i) => {
    const d = p.date;
    if (range === "24h") {
      if (d.getMinutes() === 0 && d.getHours() % every === 0)
        ticks.push([i, d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })]);
      return;
    }
    const day = d.toDateString();
    if (lastDay !== null && day !== lastDay && dayNo++ % every === 0)
      ticks.push([i, d.toLocaleDateString("en-GB", { day: "2-digit", month: "2-digit" })]);
    lastDay = day;
  });
  return ticks;
}

class Chart {
  constructor(config) {
    this.config = config;
    this.index = null;
    this.card = document.createElement("div");
    this.card.className = "chart";
    const title = document.createElement("h2");
    title.append(`${config.title} `);
    const unit = document.createElement("small");
    unit.textContent = `in ${config.unit}`;
    title.append(unit);
    this.svg = svg("svg", { tabindex: 0, role: "img" });
    this.tip = document.createElement("div");
    this.tip.className = "tip";
    this.tip.hidden = true;
    this.card.append(title, this.svg, this.tip);
    $("charts").append(this.card);

    this.svg.addEventListener("pointermove", (e) => this.show(this.nearest(e)));
    this.svg.addEventListener("pointerdown", (e) => this.show(this.nearest(e)));
    this.svg.addEventListener("pointerleave", () => this.show(null));
    this.svg.addEventListener("blur", () => this.show(null));
    this.svg.addEventListener("focus", () => this.show(this.index ?? points.length - 1));
    this.svg.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!step || !points.length) return;
      e.preventDefault();
      const next = (this.index ?? points.length - 1) + step;
      this.show(Math.min(points.length - 1, Math.max(0, next)));
    });
  }

  x(i) { return PAD.left + (i / Math.max(1, points.length - 1)) * (this.width - PAD.left - PAD.right); }
  y(v) { return HEIGHT - PAD.bottom - (Math.min(v, this.config.max) / this.config.max) * (HEIGHT - PAD.top - PAD.bottom); }

  nearest(event) {
    if (!points.length) return null;
    const px = event.clientX - this.svg.getBoundingClientRect().left;
    const share = (px - PAD.left) / (this.width - PAD.left - PAD.right);
    return Math.min(points.length - 1, Math.max(0, Math.round(share * (points.length - 1))));
  }

  draw() {
    const { key, title, unit, max } = this.config;
    this.width = this.svg.clientWidth || 500;
    this.svg.setAttribute("viewBox", `0 0 ${this.width} ${HEIGHT}`);
    this.svg.replaceChildren();

    for (const tick of [0, max / 2, max]) {
      const y = this.y(tick);
      this.svg.append(
        svg("line", { x1: PAD.left, x2: this.width - PAD.right, y1: y, y2: y, class: tick ? "grid" : "base" }),
        svg("text", { x: PAD.left - 8, y: y + 4, "text-anchor": "end" }, num(tick)),
      );
    }
    for (const [i, label] of timeTicks(this.width < 420)) {
      const x = this.x(i);
      if (x > PAD.left + 12 && x < this.width - PAD.right - 12)
        this.svg.append(svg("text", { x, y: HEIGHT - 6, "text-anchor": "middle" }, label));
    }

    const values = points.map((p) => p[key]).filter((v) => v != null);
    for (const part of segments(key)) {
      const line = part.map((i) => `${this.x(i).toFixed(1)},${this.y(points[i][key]).toFixed(1)}`);
      if (part.length === 1) {
        const [x, y] = line[0].split(",");
        this.svg.append(svg("circle", { cx: x, cy: y, r: 4, class: "marker" }));
        continue;
      }
      const base = this.y(0);
      this.svg.append(
        svg("path", { class: "area", d: `M${this.x(part[0])},${base}L${line.join("L")}L${this.x(part.at(-1))},${base}Z` }),
        svg("path", { class: "line", d: `M${line.join("L")}` }),
      );
    }
    if (!values.length)
      this.svg.append(svg("text", { x: this.width / 2, y: HEIGHT / 2 - 14, "text-anchor": "middle" }, "No data in this time range"));
    this.svg.setAttribute("aria-label", values.length
      ? `${title}: lowest value ${withUnit(Math.min(...values), unit)}, highest ${withUnit(Math.max(...values), unit)}. Use the arrow keys to read single values.`
      : `${title}: no data in this time range`);

    this.cross = svg("line", { y1: PAD.top, y2: HEIGHT - PAD.bottom, class: "cross", visibility: "hidden" });
    this.dot = svg("circle", { r: 5, class: "marker", visibility: "hidden" });
    this.svg.append(this.cross, this.dot);
    if (this.index != null) this.show(Math.min(this.index, points.length - 1));
  }

  show(i) {
    const p = i == null ? null : points[i];
    this.index = p ? i : null;
    this.tip.hidden = !p;
    if (!this.cross) return;
    this.cross.setAttribute("visibility", p ? "visible" : "hidden");
    const value = p?.[this.config.key];
    this.dot.setAttribute("visibility", value == null ? "hidden" : "visible");
    if (!p) return;

    const x = this.x(i);
    this.cross.setAttribute("x1", x);
    this.cross.setAttribute("x2", x);
    if (value != null) {
      this.dot.setAttribute("cx", x);
      this.dot.setAttribute("cy", this.y(value));
    }
    const strong = document.createElement("strong");
    strong.textContent = value == null ? "No data" : withUnit(value, this.config.unit);
    const extra = value != null && this.config.extra ? ` · ${this.config.extra(p)}` : "";
    this.tip.replaceChildren(strong, dateTime(p.date) + extra);
    const left = this.svg.getBoundingClientRect().left - this.card.getBoundingClientRect().left + x;
    const width = this.tip.offsetWidth;
    this.tip.style.left = `${left + 12 + width > this.card.clientWidth ? Math.max(4, left - width - 12) : left + 12}px`;
  }
}

const charts = CHARTS.map((config) => new Chart(config));

async function getJson(url) {
  const response = await fetch(url, { cache: "no-store" });
  if (!response.ok) throw Object.assign(new Error(url), { status: response.status });
  return response.json();
}

function renderLatest(s) {
  $("now-cpu").textContent = `${num(s.cpu_percent, 1)}%`;
  $("note-cpu").textContent = "latest sample";
  $("now-mem").textContent = `${num((100 * s.mem_used) / s.mem_total)}%`;
  $("note-mem").textContent = `${gib(s.mem_used)} of ${gib(s.mem_total)} GiB`;
  $("now-temp").textContent = s.temp_c == null ? "–" : `${num(s.temp_c)} °C`;
  $("note-temp").textContent = s.temp_c == null ? "no sensor found" : "CPU";
  $("now-disk").textContent = `${num((100 * s.disk_used) / s.disk_total)}%`;
  $("note-disk").textContent = `${gib(s.disk_used)} of ${gib(s.disk_total)} GiB`;
  const uptime = duration((new Date(s.ts) - new Date(s.boot_time)) / 1000);
  if (s.age_seconds > STALE_SECONDS) setStatus("bad", `No new samples for ${duration(s.age_seconds)}`);
  else setStatus("ok", `Online, up for ${uptime}`);
}

function renderTable() {
  const rows = points.filter((p) => p.cpu != null).reverse().map((p) => {
    const row = document.createElement("tr");
    const cells = [dateTime(p.date), `${num(p.cpu, 1)}%`, `${num(p.cpu_max, 1)}%`, `${num(p.mem, 1)}%`,
      p.temp == null ? "–" : `${num(p.temp, 1)} °C`, `${num(p.disk, 1)}%`];
    for (const text of cells) row.append(Object.assign(document.createElement("td"), { textContent: text }));
    return row;
  });
  $("rows").replaceChildren(...rows);
}

async function refresh() {
  const mine = ++requestNo;
  const [latest, history] = await Promise.allSettled([
    getJson("/api/latest"),
    getJson(`/api/history?range=${range}`),
  ]);
  if (mine !== requestNo) return; // a different range was selected in the meantime
  if (latest.status === "fulfilled") renderLatest(latest.value);
  else if (latest.reason.status === 404) setStatus("wait", "Waiting for the first samples");
  else setStatus("bad", "Server unreachable");
  if (history.status === "fulfilled") {
    points = history.value.points.map((p) => ({ ...p, date: new Date(p.ts) }));
    charts.forEach((c) => c.draw());
    renderTable();
  }
  $("charts").setAttribute("aria-busy", "false");
}

/* Softbox: hidden unless the service is installed on the server */
let softbox = null;
let softboxBusy = false;

function renderSoftbox(note) {
  $("softbox").hidden = !softbox;
  if (!softbox) return;
  const { on, brightness } = softbox;
  const slider = $("softbox-brightness");
  $("softbox-on").checked = on;
  slider.hidden = brightness == null;
  slider.disabled = !on;
  if (brightness != null) slider.value = brightness;
  $("softbox-note").textContent = note ?? (!on ? "Off" : brightness == null ? "On" : `On, ${brightness}%`);
}

async function refreshSoftbox() {
  if (softboxBusy) return;
  let state = null;
  try {
    state = await getJson("/api/softbox");
  } catch { /* not installed or not running */ }
  if (softboxBusy || document.activeElement?.matches("#softbox-brightness:active")) return;
  softbox = state;
  renderSoftbox();
}

async function changeSoftbox(wanted) {
  softboxBusy = true;
  $("softbox").setAttribute("aria-busy", "true");
  let note;
  try {
    const response = await fetch("/api/softbox", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(wanted),
    });
    if (!response.ok) throw new Error(response.status);
    softbox = await response.json();
  } catch {
    note = "Did not respond, please try again";
  }
  softboxBusy = false;
  $("softbox").setAttribute("aria-busy", "false");
  renderSoftbox(note);
}

$("softbox-on").addEventListener("change", (e) => changeSoftbox({ on: e.target.checked }));
$("softbox-brightness").addEventListener("input", (e) => { $("softbox-note").textContent = `On, ${e.target.value}%`; });
$("softbox-brightness").addEventListener("change", (e) => changeSoftbox({ brightness: Number(e.target.value) }));

document.querySelectorAll('input[name="range"]').forEach((input) => {
  if (input.checked) range = input.value; // Firefox keeps the selection on reload
  input.addEventListener("change", () => {
    range = input.value;
    $("charts").setAttribute("aria-busy", "true");
    refresh();
  });
});
new ResizeObserver(() => charts.forEach((c) => c.draw())).observe($("charts"));
const refreshAll = () => { if (!document.hidden) { refresh(); refreshSoftbox(); } };
setInterval(refreshAll, REFRESH_MS);
document.addEventListener("visibilitychange", refreshAll);
refresh();
refreshSoftbox();
