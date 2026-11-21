/**
 * Thin custom A2UI v1.0 host for the Agentic Kanban board.
 *
 * This is not @a2ui/web_core. The board is a static FastAPI page, so this
 * host replays a frozen agent_to_renderer message snapshot and natively
 * renders Column / Row / Text / Button plus the kanban-viz widgets:
 * AgGrid (AG Grid Community, MIT), GraphicWalker (Apache-2.0), and a
 * first-party GanttChart. Heavy libraries are loaded from pinned CDNs
 * only when that widget is present. Interactive edits run on an in-memory
 * copy; there is no write-back to the ticket.
 */
const BASIC_CATALOG = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json";
const KANBAN_CATALOG = "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json";

const PINNED = {
  agGrid: "https://cdn.jsdelivr.net/npm/ag-grid-community@36.3.0/+esm",
  agGridCss: "https://cdn.jsdelivr.net/npm/ag-grid-community@36.3.0/styles/ag-grid.css",
  agThemeCss: "https://cdn.jsdelivr.net/npm/ag-grid-community@36.3.0/styles/ag-theme-quartz.css",
  graphicWalker: "https://esm.sh/@kanaries/graphic-walker@0.6.0?deps=react@19.2.0,react-dom@19.2.0",
  graphicWalkerCss: "https://cdn.jsdelivr.net/npm/@kanaries/graphic-walker@0.6.0/dist/style.css",
};

function deepcopy(v) {
  return (typeof structuredClone === "function") ? structuredClone(v) : JSON.parse(JSON.stringify(v));
}

function pointerParts(path) {
  if (path == null || path === "" || path === "/") return [];
  if (!String(path).startsWith("/")) return null;
  return String(path).slice(1).split("/").map((p) => p.replace(/~1/g, "/").replace(/~0/g, "~"));
}

function resolvePath(model, path) {
  const parts = pointerParts(path);
  if (parts == null) return { ok: false, value: undefined };
  let cur = model;
  for (const part of parts) {
    if (cur && typeof cur === "object" && part in cur) cur = cur[part];
    else if (Array.isArray(cur) && Number.isInteger(+part) && +part < cur.length) cur = cur[+part];
    else return { ok: false, value: undefined };
  }
  return { ok: true, value: cur };
}

function applyPatch(model, path, value) {
  const parts = pointerParts(path || "/");
  if (!parts || !parts.length) {
    if (value && typeof value === "object" && !Array.isArray(value)) {
      Object.keys(model).forEach((k) => delete model[k]);
      Object.assign(model, value);
    }
    return;
  }
  let cur = model;
  for (let i = 0; i < parts.length - 1; i++) {
    const p = parts[i];
    if (cur[p] == null || typeof cur[p] !== "object") cur[p] = {};
    cur = cur[p];
  }
  const last = parts[parts.length - 1];
  if (value == null) delete cur[last];
  else cur[last] = value;
}

function isBinding(v) {
  return v && typeof v === "object" && !Array.isArray(v) && typeof v["@path"] === "string";
}

function resolveValue(model, v) {
  if (isBinding(v)) {
    const r = resolvePath(model, v["@path"]);
    return r.ok ? r.value : undefined;
  }
  return v;
}

function applyMessages(messages) {
  let surfaceId = null, catalogId = BASIC_CATALOG;
  const components = new Map();
  const dataModel = {};
  for (const msg of messages || []) {
    if (msg.createSurface) {
      const p = msg.createSurface;
      surfaceId = p.surfaceId;
      catalogId = p.catalogId || catalogId;
      (p.components || []).forEach((c) => components.set(c.id, c));
      if (p.dataModel && typeof p.dataModel === "object") Object.assign(dataModel, deepcopy(p.dataModel));
    } else if (msg.updateComponents) {
      (msg.updateComponents.components || []).forEach((c) => components.set(c.id, c));
    } else if (msg.updateDataModel) {
      applyPatch(dataModel, msg.updateDataModel.path || "/", msg.updateDataModel.value);
    }
  }
  return { surfaceId, catalogId, components, dataModel };
}

function el(tag, attrs, children) {
  const n = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === "class") n.className = v;
      else if (k === "style" && typeof v === "object") Object.assign(n.style, v);
      else if (k.startsWith("on") && typeof v === "function") n.addEventListener(k.slice(2), v);
      else n.setAttribute(k, v === true ? "" : String(v));
    }
  }
  for (const c of children || []) {
    if (c == null) continue;
    n.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return n;
}

function ensureStylesheet(href) {
  const id = "kviz-" + btoa(href).replace(/[^A-Za-z0-9]/g, "").slice(0, 24);
  if (document.getElementById(id)) return;
  const link = el("link", { id, rel: "stylesheet", href, crossorigin: "anonymous" });
  document.head.appendChild(link);
}

function childIds(children) {
  if (Array.isArray(children)) return children;
  return [];
}

function renderUnsupported(type) {
  return el("div", { class: "kviz-unsupported" }, [
    `Unsupported in this v1 host: ${type}. The snapshot was accepted; this widget is not rendered.`,
  ]);
}

function renderGantt(comp, model) {
  const tasks = deepcopy(resolveValue(model, comp.tasks) || []);
  const title = resolveValue(model, comp.title) || "";
  const wrap = el("div", { class: "kviz-gantt" });
  if (title) wrap.appendChild(el("div", { class: "kviz-gantt-title" }, [String(title)]));
  if (!Array.isArray(tasks) || !tasks.length) {
    wrap.appendChild(el("div", { class: "kviz-empty" }, ["No tasks in this snapshot."]));
    return wrap;
  }
  const parse = (s) => {
    const d = Date.parse(s);
    return Number.isFinite(d) ? d : null;
  };
  const starts = tasks.map((t) => parse(t.start)).filter((x) => x != null);
  const ends = tasks.map((t) => parse(t.end) || parse(t.start)).filter((x) => x != null);
  const min = starts.length ? Math.min(...starts) : Date.now();
  const max = ends.length ? Math.max(...ends) : min + 86400000;
  const span = Math.max(max - min, 86400000);
  const day = 86400000;
  const ticks = [];
  for (let t = min; t <= max + day / 2; t += Math.max(day, span / 8)) ticks.push(t);

  const axis = el("div", { class: "kviz-gantt-axis" });
  ticks.forEach((t) => {
    const left = ((t - min) / span) * 100;
    axis.appendChild(el("span", { class: "kviz-gantt-tick", style: { left: left + "%" } }, [
      new Date(t).toISOString().slice(0, 10),
    ]));
  });
  wrap.appendChild(axis);

  const body = el("div", { class: "kviz-gantt-body" });
  const byId = Object.fromEntries(tasks.map((t) => [String(t.id), t]));
  tasks.forEach((task) => {
    const row = el("div", { class: "kviz-gantt-row" });
    row.appendChild(el("div", { class: "kviz-gantt-name" }, [String(task.name || task.id || "")]));
    const track = el("div", { class: "kviz-gantt-track" });
    const s = parse(task.start);
    const e = parse(task.end) || s;
    if (s != null) {
      const left = ((s - min) / span) * 100;
      const width = Math.max((((e - s) / span) * 100), 1.2);
      const bar = el("div", {
        class: "kviz-gantt-bar" + (task.milestone ? " milestone" : ""),
        style: { left: left + "%", width: (task.milestone ? 1.2 : width) + "%" },
        title: `${task.name || task.id}: ${task.start || ""} – ${task.end || ""}`,
      });
      const prog = Number(task.progress);
      if (!task.milestone && Number.isFinite(prog)) {
        bar.appendChild(el("div", { class: "kviz-gantt-progress", style: { width: Math.min(100, Math.max(0, prog)) + "%" } }));
      }
      track.appendChild(bar);
    }
    (task.dependsOn || []).forEach((dep) => {
      const src = byId[String(dep)];
      if (!src) return;
      track.appendChild(el("div", { class: "kviz-gantt-dep", title: "depends on " + dep }));
    });
    row.appendChild(track);
    body.appendChild(row);
  });
  wrap.appendChild(body);
  return wrap;
}

function agGridFilterForType(type) {
  const t = String(type || "text").toLowerCase();
  if (t === "number") return "agNumberColumnFilter";
  if (t === "date") return "agDateColumnFilter";
  return "agTextColumnFilter";
}

function agDateStringComparator(filterLocalDateAtMidnight, cellValue) {
  if (cellValue == null || cellValue === "") return -1;
  const raw = String(cellValue);
  const iso = /^\d{4}-\d{2}-\d{2}/.test(raw) ? raw.slice(0, 10) + "T00:00:00" : raw;
  const cellDate = new Date(iso);
  if (Number.isNaN(cellDate.getTime())) return -1;
  const cell = new Date(cellDate.getFullYear(), cellDate.getMonth(), cellDate.getDate()).getTime();
  const filter = filterLocalDateAtMidnight.getTime();
  if (cell < filter) return -1;
  if (cell > filter) return 1;
  return 0;
}

let agGridCommunityRegistered = false;

function registerAgGridCommunityModules(mod) {
  if (agGridCommunityRegistered) return;
  const ModuleRegistry = mod.ModuleRegistry || mod.default?.ModuleRegistry;
  const AllCommunityModule = mod.AllCommunityModule || mod.default?.AllCommunityModule;
  if (!ModuleRegistry || typeof ModuleRegistry.registerModules !== "function") {
    throw new Error("ag-grid-community ModuleRegistry.registerModules not found");
  }
  if (!AllCommunityModule) {
    throw new Error("ag-grid-community AllCommunityModule not found");
  }
  ModuleRegistry.registerModules([AllCommunityModule]);
  agGridCommunityRegistered = true;
}

async function renderAgGrid(comp, model, mount, teardowns) {
  ensureStylesheet(PINNED.agGridCss);
  ensureStylesheet(PINNED.agThemeCss);
  const rowData = deepcopy(resolveValue(model, comp.rowData) || []);
  let columnDefs = resolveValue(model, comp.columnDefs);
  if (!Array.isArray(columnDefs) || !columnDefs.length) {
    const keys = new Set();
    (rowData || []).forEach((r) => Object.keys(r || {}).forEach((k) => keys.add(k)));
    columnDefs = [...keys].map((field) => ({ field, headerName: field, type: "text" }));
  } else {
    columnDefs = deepcopy(columnDefs);
  }
  const host = el("div", { class: "ag-theme-quartz kviz-grid", style: { width: "100%", height: "360px" } });
  mount.appendChild(host);
  try {
    const mod = await import(PINNED.agGrid);
    registerAgGridCommunityModules(mod);
    const createGrid = mod.createGrid || (mod.ModuleRegistry && mod.createGrid) || mod.default?.createGrid;
    if (!createGrid) throw new Error("ag-grid-community createGrid not found");
    const editable = !!comp.editable;
    const grid = createGrid(host, {
      columnDefs: columnDefs.map((c) => {
        const typ = c.type;
        const def = {
          field: c.field,
          headerName: c.headerName || c.field,
          editable: editable,
          filter: agGridFilterForType(typ),
          sortable: true,
          resizable: true,
        };
        if (String(typ || "").toLowerCase() === "date") {
          def.filterParams = { comparator: agDateStringComparator };
        }
        return def;
      }),
      rowData,
      pagination: true,
      paginationPageSize: Math.min(100, Math.max(5, comp.pageSize || 20)),
      defaultColDef: { editable, flex: 1, minWidth: 80 },
      // Edits stay in this in-memory grid copy only.
      onCellValueChanged: () => {},
    });
    teardowns.push(() => { try { grid.destroy(); } catch (_) {} });
  } catch (err) {
    host.replaceChildren(el("div", { class: "kviz-error" }, [
      "Could not load AG Grid Community. " + (err && err.message ? err.message : String(err)),
    ]));
  }
}

function mapGwFields(fields) {
  return (fields || []).map((f) => {
    const name = f.name || f.fid || f.field;
    const typ = f.type || f.semanticType || "nominal";
    const analytic = typ === "quantitative" ? "measure" : "dimension";
    return { fid: name, name, semanticType: typ, analyticType: analytic };
  });
}

function startingSpec(chart, fields) {
  if (!chart || !chart.mark) return undefined;
  const encoding = {};
  if (chart.x) encoding.x = { field: chart.x, type: (fields.find((f) => (f.name || f.fid) === chart.x) || {}).semanticType || "nominal" };
  if (chart.y) {
    encoding.y = { field: chart.y, type: (fields.find((f) => (f.name || f.fid) === chart.y) || {}).semanticType || "quantitative" };
    if (chart.aggregation && chart.aggregation !== "none") encoding.y.aggregate = chart.aggregation;
  }
  if (chart.color) encoding.color = { field: chart.color };
  if (chart.size) encoding.size = { field: chart.size };
  return { mark: chart.mark === "map" ? "geoshape" : chart.mark, encoding };
}

async function renderGraphicWalker(comp, model, mount, teardowns) {
  ensureStylesheet(PINNED.graphicWalkerCss);
  const data = deepcopy(resolveValue(model, comp.data) || []);
  let fields = resolveValue(model, comp.fields);
  if (!Array.isArray(fields) || !fields.length) {
    const keys = new Set();
    (data || []).forEach((r) => Object.keys(r || {}).forEach((k) => keys.add(k)));
    fields = [...keys].map((name) => {
      const sample = (data || []).find((r) => r && r[name] != null);
      const typ = (sample && typeof sample[name] === "number") ? "quantitative" : "nominal";
      return { name, type: typ };
    });
  } else {
    fields = deepcopy(fields);
  }
  const mapped = mapGwFields(fields);
  const host = el("div", { class: "kviz-walker" });
  mount.appendChild(host);
  try {
    const mod = await import(PINNED.graphicWalker);
    const embed = mod.embedGraphicWalker || mod.default?.embedGraphicWalker;
    if (!embed) throw new Error("embedGraphicWalker not found");
    const api = embed(host, {
      data,
      dataSource: data,
      fields: mapped,
      rawFields: mapped,
      spec: startingSpec(comp.chart, mapped),
      appearance: "light",
      vizThemeConfig: "vega",
    });
    teardowns.push(() => {
      try { if (api && typeof api.unmount === "function") api.unmount(); } catch (_) {}
      try { if (api && typeof api.destroy === "function") api.destroy(); } catch (_) {}
    });
  } catch (err) {
    host.replaceChildren(el("div", { class: "kviz-error" }, [
      "Could not load GraphicWalker. " + (err && err.message ? err.message : String(err)),
    ]));
  }
}

function renderTree(id, ctx) {
  const comp = ctx.components.get(id);
  if (!comp) return el("div", { class: "kviz-error" }, [`Missing component ${id}`]);
  const type = comp.component;
  if (type === "Column" || type === "Row") {
    const box = el("div", { class: "kviz-box kviz-" + type.toLowerCase() });
    childIds(comp.children).forEach((cid) => box.appendChild(renderTree(cid, ctx)));
    return box;
  }
  if (type === "Text") {
    const text = resolveValue(ctx.dataModel, comp.text);
    const variant = comp.variant === "caption" ? " kviz-caption" : "";
    return el("div", { class: "kviz-text" + variant }, [text == null ? "" : String(text)]);
  }
  if (type === "Button") {
    const child = comp.child ? renderTree(comp.child, ctx) : el("span", null, ["Button"]);
    const btn = el("button", { class: "kviz-btn", type: "button", disabled: "true", title: "Actions are disabled in this frozen snapshot" });
    btn.appendChild(child);
    return btn;
  }
  if (type === "Divider") return el("hr", { class: "kviz-hr" });
  if (type === "GanttChart") return renderGantt(comp, ctx.dataModel);
  if (type === "AgGrid" || type === "GraphicWalker") {
    const slot = el("div", { class: "kviz-slot", "data-widget": type, "data-id": id });
    ctx.asyncWidgets.push({ type, comp, slot });
    return slot;
  }
  return renderUnsupported(type);
}

export function teardownVisualization(root) {
  if (!root) return;
  const list = root._kanbanVizTeardowns || [];
  list.forEach((fn) => { try { fn(); } catch (_) {} });
  root._kanbanVizTeardowns = [];
  root._kanbanVizSurfaceId = null;
  root.replaceChildren();
}

export async function mountVisualization(root, payload) {
  teardownVisualization(root);
  if (!root) return null;
  const messages = payload && payload.messages;
  const applied = applyMessages(messages);
  const ctx = { ...applied, asyncWidgets: [] };
  const surface = el("div", { class: "kviz-surface", "data-surface-id": applied.surfaceId || "" });
  if (applied.components.has("root")) surface.appendChild(renderTree("root", ctx));
  else surface.appendChild(el("div", { class: "kviz-error" }, ["Snapshot has no root component."]));
  root.appendChild(surface);
  const teardowns = [];
  root._kanbanVizTeardowns = teardowns;
  root._kanbanVizSurfaceId = applied.surfaceId;
  for (const w of ctx.asyncWidgets) {
    if (w.type === "AgGrid") await renderAgGrid(w.comp, ctx.dataModel, w.slot, teardowns);
    else if (w.type === "GraphicWalker") await renderGraphicWalker(w.comp, ctx.dataModel, w.slot, teardowns);
  }
  return applied.surfaceId;
}

window.KanbanViz = { mountVisualization, teardownVisualization };
