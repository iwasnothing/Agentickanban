/**
 * Thin custom A2UI v1.0 host for the Agentic Kanban board.
 *
 * This is not @a2ui/web_core. The board is a static FastAPI page, so this
 * host replays a frozen agent_to_renderer message snapshot and natively
 * renders Column / Row / Text / Button plus the kanban-viz widgets:
 * AgGrid (AG Grid Community, MIT), GraphicWalker (Apache-2.0), a
 * first-party GanttChart, GeoMap (Leaflet 1.9.4, BSD-2-Clause), and
 * MermaidDiagram (mermaid.js 11.17.2, MIT). Heavy libraries are loaded
 * from pinned CDNs only when that widget is present.
 *
 * AgGrid / GraphicWalker / GeoMap stay in-memory (no Save). v2 GanttChart
 * and MermaidDiagram can Save bound data through the board API. v1
 * snapshots stay read-only, including Gantt.
 */
const BASIC_CATALOG = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json";
const KANBAN_CATALOG_V1 = "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v1/catalog.json";
const KANBAN_CATALOG_V2 = "https://github.com/iwasnothing/Agentickanban/catalogs/kanban-viz/v2/catalog.json";
const KANBAN_CATALOG = KANBAN_CATALOG_V1;

const PINNED = {
  agGrid: "https://cdn.jsdelivr.net/npm/ag-grid-community@36.3.0/+esm",
  agGridCss: "https://cdn.jsdelivr.net/npm/ag-grid-community@36.3.0/styles/ag-grid.css",
  agThemeCss: "https://cdn.jsdelivr.net/npm/ag-grid-community@36.3.0/styles/ag-theme-quartz.css",
  graphicWalker: "https://esm.sh/@kanaries/graphic-walker@0.6.0?deps=react@19.2.0,react-dom@19.2.0",
  graphicWalkerCss: "https://cdn.jsdelivr.net/npm/@kanaries/graphic-walker@0.6.0/dist/style.css",
  leaflet: "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js",
  leafletCss: "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css",
  mermaid: "https://cdn.jsdelivr.net/npm/mermaid@11.17.2/+esm",
  cartoTiles: "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png",
  atlas: "/static/viz/atlas/countries-iso3166-1.geojson",
};

const MERMAID_ALLOWED = ["flowchart","graph","sequenceDiagram","classDiagram","stateDiagram","stateDiagram-v2","erDiagram","architecture-beta"];
const COLOR_SCHEMES = {
  blues: ["#eff3ff","#bdd7e7","#6baed6","#3182bd","#08519c"],
  oranges: ["#feedde","#fdbe85","#fd8d3c","#e6550d","#a63603"],
  purples: ["#f2f0f7","#cbc9e2","#9e9ac8","#756bb1","#54278f"],
  greens: ["#edf8e9","#bae4b3","#74c476","#31a354","#006d2c"],
  reds: ["#fee5d9","#fcae91","#fb6a4a","#de2d26","#a50f15"],
  viridis: ["#440154","#3b528b","#21918c","#5ec962","#fde725"],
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


function loadScript(src) {
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[data-kviz-src="${src}"]`);
    if (existing) {
      if (existing.getAttribute("data-kviz-loaded") === "1") return resolve();
      existing.addEventListener("load", () => resolve());
      existing.addEventListener("error", () => reject(new Error("Failed to load " + src)));
      return;
    }
    const s = document.createElement("script");
    s.src = src;
    s.async = true;
    s.setAttribute("data-kviz-src", src);
    s.onload = () => { s.setAttribute("data-kviz-loaded", "1"); resolve(); };
    s.onerror = () => reject(new Error("Failed to load " + src));
    document.head.appendChild(s);
  });
}

function widgetCatalogId(comp, ctx) {
  return (comp && comp["@catalogId"]) || (ctx && ctx.payloadCatalogId) || (ctx && ctx.catalogId) || "";
}

function isV2Catalog(comp, ctx) {
  return widgetCatalogId(comp, ctx) === KANBAN_CATALOG_V2;
}

function setHostState(root, patch) {
  if (!root) return;
  root._kanbanVizState = Object.assign(root._kanbanVizState || {}, patch);
  if (typeof root._kanbanVizOnDirty === "function" && "dirty" in patch) {
    try { root._kanbanVizOnDirty(!!patch.dirty, root._kanbanVizState); } catch (_) {}
  }
}

function markDirty(root) {
  if (!root) return;
  setHostState(root, { dirty: true });
}

function escapeText(s) {
  return String(s == null ? "" : s);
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


function parseTime(s) {
  const d = Date.parse(s);
  return Number.isFinite(d) ? d : null;
}

function isoFromMs(ms, withTime) {
  const d = new Date(ms);
  if (!Number.isFinite(ms)) return "";
  if (withTime) return d.toISOString().replace(/\.\d{3}Z$/, "Z");
  return d.toISOString().slice(0, 10);
}

function tasksHaveTime(tasks) {
  return (tasks || []).some((t) => /T\d/.test(String(t.start || "")) || /T\d/.test(String(t.end || "")));
}

function validateTasksClient(tasks) {
  const errors = [];
  const idRe = /^[A-Za-z_][A-Za-z0-9_-]*$/;
  if (!Array.isArray(tasks)) return ["tasks must be an array"];
  const ids = new Set();
  for (const task of tasks) {
    if (!task || typeof task !== "object") { errors.push("task must be an object"); continue; }
    if (!idRe.test(String(task.id || ""))) errors.push("invalid task id: " + (task.id || ""));
    else if (ids.has(task.id)) errors.push("duplicate id: " + task.id);
    else ids.add(task.id);
    if (!String(task.name || "").trim()) errors.push("task " + (task.id || "") + " needs a name");
    const s = parseTime(task.start);
    const e = parseTime(task.end || task.start);
    if (s == null) errors.push("invalid start for " + (task.id || ""));
    if (e == null) errors.push("invalid end for " + (task.id || ""));
    if (s != null && e != null && e < s) errors.push("end before start for " + (task.id || ""));
    if (task.milestone && s != null && e != null && e !== s) errors.push("milestone end must equal start for " + (task.id || ""));
    const prog = task.progress;
    if (prog != null && (typeof prog !== "number" || prog < 0 || prog > 100)) errors.push("progress must be 0-100 for " + (task.id || ""));
    for (const dep of task.dependsOn || []) {
      if (!ids.has(dep) && !(tasks || []).some((t) => t && t.id === dep)) {
        // checked after loop too
      }
    }
  }
  const all = new Set((tasks || []).map((t) => t && t.id).filter(Boolean));
  for (const task of tasks || []) {
    for (const dep of (task && task.dependsOn) || []) {
      if (!all.has(dep)) errors.push((task.id || "") + " depends on missing id " + dep);
    }
  }
  // cycle
  const graph = {};
  (tasks || []).forEach((t) => { if (t && t.id) graph[t.id] = (t.dependsOn || []).slice(); });
  const color = {};
  const cyclic = [];
  const dfs = (n) => {
    color[n] = 1;
    for (const nxt of graph[n] || []) {
      if (!graph[nxt] && !(nxt in color)) continue;
      if (color[nxt] === 1) return true;
      if (!color[nxt] && dfs(nxt)) return true;
    }
    color[n] = 2;
    return false;
  };
  Object.keys(graph).forEach((n) => { if (!color[n] && dfs(n)) cyclic.push(n); });
  if (cyclic.length) errors.push("dependency cycle involving " + cyclic.join(", "));
  return errors;
}

function ganttSpan(tasks) {
  const starts = tasks.map((t) => parseTime(t.start)).filter((x) => x != null);
  const ends = tasks.map((t) => parseTime(t.end) || parseTime(t.start)).filter((x) => x != null);
  const min = starts.length ? Math.min(...starts) : Date.now();
  const max = ends.length ? Math.max(...ends) : min + 86400000;
  const span = Math.max(max - min, 86400000);
  return { min, max, span };
}

function drawGanttChart(bodyParent, tasks, opts) {
  const { min, max, span } = ganttSpan(tasks);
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
  const body = el("div", { class: "kviz-gantt-body" });
  const byId = Object.fromEntries(tasks.map((t) => [String(t.id), t]));
  tasks.forEach((task) => {
    const row = el("div", { class: "kviz-gantt-row" + (opts && opts.selectedId === task.id ? " selected" : "") });
    if (opts && opts.onSelect) {
      row.addEventListener("click", (ev) => {
        if (ev.target.closest(".kviz-gantt-bar, .kviz-gantt-handle")) return;
        opts.onSelect(task.id);
      });
    }
    const name = el("div", { class: "kviz-gantt-name", title: String(task.name || task.id || "") }, [String(task.name || task.id || "")]);
    row.appendChild(name);
    const track = el("div", { class: "kviz-gantt-track" });
    const s = parseTime(task.start);
    const e = parseTime(task.end) || s;
    if (s != null) {
      const left = ((s - min) / span) * 100;
      const width = Math.max((((e - s) / span) * 100), 1.2);
      const bar = el("div", {
        class: "kviz-gantt-bar" + (task.milestone ? " milestone" : "") + (opts && opts.editable ? " editable" : ""),
        style: { left: left + "%", width: (task.milestone ? 1.2 : width) + "%" },
        title: `${task.name || task.id}: ${task.start || ""} – ${task.end || ""}`,
      });
      const prog = Number(task.progress);
      if (!task.milestone && Number.isFinite(prog)) {
        bar.appendChild(el("div", { class: "kviz-gantt-progress", style: { width: Math.min(100, Math.max(0, prog)) + "%" } }));
      }
      if (opts && opts.editable) {
        if (!task.milestone) {
          const hl = el("div", { class: "kviz-gantt-handle l" });
          const hr = el("div", { class: "kviz-gantt-handle r" });
          bar.appendChild(hl);
          bar.appendChild(hr);
          bindGanttDrag(bar, track, task, "move", { min, span, opts });
          bindGanttDrag(hl, track, task, "start", { min, span, opts });
          bindGanttDrag(hr, track, task, "end", { min, span, opts });
        } else {
          bindGanttDrag(bar, track, task, "move", { min, span, opts });
        }
        bar.addEventListener("click", (ev) => { ev.stopPropagation(); opts.onSelect && opts.onSelect(task.id); });
      }
      track.appendChild(bar);
    }
    (task.dependsOn || []).forEach((dep) => {
      if (!byId[String(dep)]) return;
      track.appendChild(el("div", { class: "kviz-gantt-dep", title: "depends on " + dep }));
    });
    row.appendChild(track);
    body.appendChild(row);
  });
  bodyParent.replaceChildren(axis, body);
}

function bindGanttDrag(handle, track, task, mode, env) {
  handle.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0) return;
    ev.preventDefault();
    ev.stopPropagation();
    handle.setPointerCapture(ev.pointerId);
    const startX = ev.clientX;
    const origS = parseTime(task.start);
    const origE = parseTime(task.end) || origS;
    const duration = (origE == null || origS == null) ? 86400000 : (origE - origS);
    const rect = track.getBoundingClientRect();
    const withTime = env.opts.withTime;
    const snapMs = withTime ? null : 86400000;
    const snap = (ms) => (snapMs ? Math.round(ms / snapMs) * snapMs : ms);
    const bar = handle.classList.contains("kviz-gantt-bar") ? handle : handle.parentElement;
    let pending = null;
    const move = (e) => {
      const dt = ((e.clientX - startX) / Math.max(rect.width, 1)) * env.span;
      let ns = origS, ne = origE;
      if (mode === "move") {
        ns = snap(origS + dt);
        ne = task.milestone ? ns : ns + duration;
      } else if (mode === "start") {
        ns = snap(origS + dt);
        if (ns > ne) ns = ne;
      } else {
        ne = snap(origE + dt);
        if (ne < ns) ne = ns;
      }
      const left = ((ns - env.min) / env.span) * 100;
      const width = Math.max((((ne - ns) / env.span) * 100), 1.2);
      bar.style.left = left + "%";
      if (!task.milestone) bar.style.width = width + "%";
      pending = { start: isoFromMs(ns, withTime), end: isoFromMs(ne, withTime) };
    };
    const up = (e) => {
      try { handle.releasePointerCapture(ev.pointerId); } catch (_) {}
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", up);
      handle.removeEventListener("pointercancel", up);
      if (e && e.type === "pointerup") move(e);
      if (pending && env.opts.onCommit) env.opts.onCommit(task.id, pending);
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", up);
    handle.addEventListener("pointercancel", up);
  });
}

function renderGantt(comp, model, ctx) {
  const tasks = deepcopy(resolveValue(model, comp.tasks) || []);
  const title = resolveValue(model, comp.title) || "";
  const wrap = el("div", { class: "kviz-gantt" });
  if (title) wrap.appendChild(el("div", { class: "kviz-gantt-title" }, [String(title)]));
  const editable = !!(ctx && isV2Catalog(comp, ctx) && comp.editable !== false);
  const allowAdd = editable && comp.allowAddTasks !== false;
  const chartHost = el("div", { class: "kviz-gantt-chart" });
  wrap.appendChild(chartHost);
  if (!Array.isArray(tasks) || !tasks.length) {
    if (!editable) {
      wrap.appendChild(el("div", { class: "kviz-empty" }, ["No tasks in this snapshot."]));
      return wrap;
    }
  }
  if (!editable) {
    if (Array.isArray(tasks) && tasks.length) drawGanttChart(chartHost, tasks, { editable: false });
    return wrap;
  }

  const root = ctx && ctx.root;
  const state = {
    tasks: Array.isArray(tasks) ? deepcopy(tasks) : [],
    selectedId: (tasks[0] && tasks[0].id) || null,
    withTime: tasksHaveTime(tasks),
    error: "",
  };
  const errBox = el("div", { class: "kviz-error kviz-gantt-err", hidden: "true" });
  const inspector = el("div", { class: "kviz-gantt-inspector" });
  const toolbar = el("div", { class: "kviz-gantt-toolbar" });
  if (allowAdd) {
    const addBtn = el("button", { type: "button", class: "kviz-tool-btn" }, ["Add task"]);
    addBtn.addEventListener("click", () => {
      const ids = new Set(state.tasks.map((t) => t.id));
      let n = state.tasks.length + 1;
      let id = "task_" + n;
      while (ids.has(id)) { n += 1; id = "task_" + n; }
      const last = state.tasks[state.tasks.length - 1];
      const base = parseTime(last && last.end) || parseTime(last && last.start) || Date.now();
      const start = isoFromMs(base, state.withTime);
      const end = isoFromMs(base + 3 * 86400000, state.withTime);
      state.tasks.push({ id, name: "New task", start, end, progress: 0, dependsOn: [], milestone: false });
      state.selectedId = id;
      markDirty(root);
      rerender();
    });
    toolbar.appendChild(addBtn);
  }
  wrap.insertBefore(toolbar, chartHost);
  wrap.appendChild(errBox);
  wrap.appendChild(inspector);

  const setError = (msg) => {
    state.error = msg || "";
    if (state.error) { errBox.hidden = false; errBox.textContent = state.error; }
    else { errBox.hidden = true; errBox.textContent = ""; }
  };

  const applyPatch = (id, patch, previewOnly) => {
    const idx = state.tasks.findIndex((t) => t.id === id);
    if (idx < 0) return;
    const next = deepcopy(state.tasks);
    next[idx] = Object.assign({}, next[idx], patch);
    if (next[idx].milestone) next[idx].end = next[idx].start;
    const errs = validateTasksClient(next);
    if (errs.length) {
      setError(errs[0]);
      if (!previewOnly) return false;
      // previews with invalid end/start are ignored
      return false;
    }
    setError("");
    state.tasks = next;
    if (!previewOnly) markDirty(root);
    if (root) setHostState(root, { tasks: deepcopy(state.tasks), component: "GanttChart", canSave: true });
    return true;
  };

  const rerender = () => {
    if (!state.tasks.length) {
      chartHost.replaceChildren(el("div", { class: "kviz-empty" }, ["No tasks yet. Use Add task to start this plan."]));
    } else {
      drawGanttChart(chartHost, state.tasks, {
        editable: true,
        selectedId: state.selectedId,
        withTime: state.withTime,
        onSelect: (id) => { state.selectedId = id; rerender(); },
        onCommit: (id, patch) => { if (applyPatch(id, patch, false)) rerender(); },
      });
    }
    renderInspector();
    if (root) setHostState(root, { tasks: deepcopy(state.tasks), component: "GanttChart", canSave: true });
  };

  function field(label, input) {
    const row = el("label", { class: "kviz-field" });
    row.appendChild(el("span", null, [label]));
    row.appendChild(input);
    return row;
  }

  function renderInspector() {
    inspector.replaceChildren();
    const task = state.tasks.find((t) => t.id === state.selectedId);
    if (!task) {
      inspector.appendChild(el("div", { class: "kviz-caption" }, ["Select a task to edit its details."]));
      return;
    }
    inspector.appendChild(el("div", { class: "kviz-gantt-inspector-title" }, ["Edit task"]));
    const nameIn = el("input", { type: "text", value: task.name || "" });
    const startIn = el("input", { type: "text", value: task.start || "" });
    const endIn = el("input", { type: "text", value: task.end || "" });
    const progIn = el("input", { type: "number", min: "0", max: "100", value: String(task.progress == null ? 0 : task.progress) });
    const ownerIn = el("input", { type: "text", value: task.owner || "" });
    const notesIn = el("textarea", { rows: "2" });
    notesIn.value = task.notes || "";
    const mile = el("input", { type: "checkbox" });
    if (task.milestone) mile.checked = true;
    const depIn = el("input", { type: "text", value: (task.dependsOn || []).join(", "), placeholder: "id, id" });
    const commit = (patch) => {
      if (applyPatch(task.id, patch, false)) rerender();
    };
    nameIn.addEventListener("change", () => commit({ name: nameIn.value }));
    startIn.addEventListener("change", () => commit({ start: startIn.value }));
    endIn.addEventListener("change", () => commit({ end: endIn.value }));
    progIn.addEventListener("change", () => commit({ progress: Number(progIn.value) }));
    ownerIn.addEventListener("change", () => commit({ owner: ownerIn.value }));
    notesIn.addEventListener("change", () => commit({ notes: notesIn.value }));
    mile.addEventListener("change", () => {
      const patch = { milestone: !!mile.checked };
      if (patch.milestone) patch.end = task.start;
      commit(patch);
    });
    depIn.addEventListener("change", () => {
      const deps = depIn.value.split(",").map((s) => s.trim()).filter(Boolean);
      commit({ dependsOn: deps });
    });
    inspector.appendChild(field("Name", nameIn));
    inspector.appendChild(field("Start", startIn));
    inspector.appendChild(field("End", endIn));
    inspector.appendChild(field("Progress", progIn));
    inspector.appendChild(field("Owner", ownerIn));
    const mileRow = el("label", { class: "kviz-field kviz-check" });
    mileRow.appendChild(mile);
    mileRow.appendChild(el("span", null, ["Milestone"]));
    inspector.appendChild(mileRow);
    inspector.appendChild(field("Depends on", depIn));
    inspector.appendChild(field("Notes", notesIn));
    if (allowAdd) {
      const del = el("button", { type: "button", class: "kviz-tool-btn danger" }, ["Delete task"]);
      del.addEventListener("click", () => {
        const dependents = state.tasks.filter((t) => (t.dependsOn || []).includes(task.id));
        if (dependents.length) {
          setError("Cannot delete " + task.id + " while " + dependents.map((t) => t.id).join(", ") + " still depend on it.");
          return;
        }
        if (!confirm("Delete task “" + (task.name || task.id) + "” from the in-memory plan?")) return;
        state.tasks = state.tasks.filter((t) => t.id !== task.id);
        state.selectedId = (state.tasks[0] && state.tasks[0].id) || null;
        markDirty(root);
        setError("");
        rerender();
      });
      inspector.appendChild(del);
    }
  }

  if (root) setHostState(root, { tasks: deepcopy(state.tasks), component: "GanttChart", canSave: true, dirty: false });
  rerender();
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

async function renderAgGrid(comp, model, mount, teardowns, root) {
  const ctxRoot = root || mount.closest && mount.closest("#viz-root");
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
      // Edits, sort, and filter stay in this in-memory grid copy only.
      onCellValueChanged: () => { markDirty(ctxRoot); },
      onSortChanged: () => { markDirty(ctxRoot); },
      onFilterChanged: () => { markDirty(ctxRoot); },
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

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}(?:[T\s].*)?$/;
const GW_MARKS = { bar: "bar", line: "line", area: "area", point: "point", arc: "arc", rect: "rect", map: "choropleth" };

function looksLikeIsoDate(v) {
  return typeof v === "string" && ISO_DATE_RE.test(v);
}

/** If a field is still nominal/ordinal but values are ISO dates, treat it as temporal. */
function promoteTemporalFields(fields, data, chart) {
  const prefer = new Set();
  if (chart && chart.x) prefer.add(chart.x);
  return (fields || []).map((f) => {
    if (!f || f.semanticType === "temporal" || f.semanticType === "quantitative") return f;
    const name = f.fid || f.name;
    if (!prefer.has(name) && String(name).toLowerCase() !== "date") return f;
    const samples = (data || []).map((r) => r && r[name]).filter((v) => v != null).slice(0, 24);
    if (!samples.length || !samples.every(looksLikeIsoDate)) return f;
    return Object.assign({}, f, { semanticType: "temporal", analyticType: "dimension" });
  });
}

/**
 * Catalog `chart` ({mark, x, y, color, size, aggregation}) as GraphicWalker 0.6
 * TerseSpec. The deprecated `spec` prop is a different {position, geomType}
 * shape; a Vega-Lite {mark, encoding} object passed as `spec` is ignored and
 * the explorer opens blank.
 */
function startingTerseSpec(chart) {
  if (!chart || !chart.mark) return undefined;
  const geom = GW_MARKS[chart.mark] || chart.mark;
  const agg = (chart.aggregation && chart.aggregation !== "none") ? chart.aggregation : null;
  const spec = {
    mark: geom,
    name: "Chart 1",
    aggregate: !!agg,
    layout: { size: { mode: "full", width: 0, height: 0 } },
  };
  if (chart.x) spec.x = chart.x;
  if (chart.y) spec.y = agg ? { field: chart.y, aggregate: agg } : chart.y;
  if (chart.color) spec.color = chart.color;
  if (chart.size) spec.size = chart.size;
  if (geom === "choropleth" || geom === "poi") {
    spec.config = { coordSystem: "geographic" };
  }
  return spec;
}

function vlSpecFromChart(chart, fields) {
  if (!chart || !chart.mark) return undefined;
  const typeOf = (name, fallback) => {
    const f = (fields || []).find((x) => (x.name || x.fid) === name) || {};
    return f.semanticType || fallback;
  };
  const encoding = {};
  if (chart.x) encoding.x = { field: chart.x, type: typeOf(chart.x, "nominal") };
  if (chart.y) {
    encoding.y = { field: chart.y, type: typeOf(chart.y, "quantitative") };
    if (chart.aggregation && chart.aggregation !== "none") encoding.y.aggregate = chart.aggregation;
  }
  if (chart.color) encoding.color = { field: chart.color, type: typeOf(chart.color, "nominal") };
  if (chart.size) encoding.size = { field: chart.size, type: typeOf(chart.size, "quantitative") };
  return { mark: GW_MARKS[chart.mark] || chart.mark, encoding };
}

async function renderGraphicWalker(comp, model, mount, teardowns, root) {
  const ctxRoot = root || mount.closest && mount.closest("#viz-root");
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
  const mapped = promoteTemporalFields(mapGwFields(fields), data, comp.chart);
  const terse = startingTerseSpec(comp.chart);
  const host = el("div", { class: "kviz-walker" + (terse ? " has-spec" : "") });
  mount.appendChild(host);
  if (ctxRoot) ctxRoot.classList.add("has-walker");
  try {
    const mod = await import(PINNED.graphicWalker);
    const embed = mod.embedGraphicWalker || mod.default?.embedGraphicWalker;
    if (!embed) throw new Error("embedGraphicWalker not found");
    const embedOpts = {
      data,
      dataSource: data,
      fields: mapped,
      rawFields: mapped,
      appearance: "light",
      vizThemeConfig: "vega",
      defaultTab: "visualization",
      hideChartNav: !!terse,
      defaultUIConfig: { panels: { autoViz: { expanded: false } } },
      defaultConfig: { layout: { size: { mode: "full", width: 0, height: 0 } } },
    };
    if (terse) {
      const normalize = mod.normalize || mod.default?.normalize;
      try {
        if (typeof normalize === "function") {
          embedOpts.chart = [normalize(terse, mapped)];
        }
      } catch (_) {
        embedOpts.chart = undefined;
      }
      if (!embedOpts.chart) {
        // vlSpec is the supported Vega-Lite entry; do not use the deprecated `spec` prop.
        const vl = vlSpecFromChart(comp.chart, mapped);
        if (vl) embedOpts.vlSpec = vl;
      }
    }
    const api = embed(host, embedOpts);
    const onInteract = () => { markDirty(ctxRoot); host.removeEventListener("pointerdown", onInteract); host.removeEventListener("change", onInteract, true); };
    host.addEventListener("pointerdown", onInteract);
    host.addEventListener("change", onInteract, true);
    teardowns.push(() => {
      try { host.removeEventListener("pointerdown", onInteract); } catch (_) {}
      try { if (api && typeof api.unmount === "function") api.unmount(); } catch (_) {}
      try { if (api && typeof api.destroy === "function") api.destroy(); } catch (_) {}
    });
  } catch (err) {
    host.replaceChildren(el("div", { class: "kviz-error" }, [
      "Could not load GraphicWalker. " + (err && err.message ? err.message : String(err)),
    ]));
  }
}


const GEOJSON_HINT = new Set(["geometry","geometries","features","coordinates","crs","geojson","topojson","kml","shapefile","tileUrl","tileURL","tiles","atlasUrl","styleUrl"]);

let atlasPromise = null;
function loadAtlas() {
  if (!atlasPromise) {
    atlasPromise = fetch(PINNED.atlas, { credentials: "same-origin" }).then((r) => {
      if (!r.ok) throw new Error("Vendored country atlas could not be loaded");
      return r.json();
    });
  }
  return atlasPromise;
}

function atlasIndexes(fc) {
  const byA2 = new Map(), byA3 = new Map(), byName = new Map();
  (fc.features || []).forEach((f) => {
    const p = f.properties || {};
    if (p.isoA2) byA2.set(String(p.isoA2).toUpperCase(), f);
    if (p.isoA3) byA3.set(String(p.isoA3).toUpperCase(), f);
    const names = [p.name, ...(p.names || [])];
    names.forEach((n) => {
      if (!n) return;
      const k = String(n).trim().toLowerCase();
      if (!byName.has(k)) byName.set(k, []);
      byName.get(k).push(f);
    });
  });
  return { byA2, byA3, byName };
}

function resolveRegionFeature(token, idx) {
  const t = String(token || "").trim();
  if (!t) return null;
  const u = t.toUpperCase();
  if (u.length === 2 && idx.byA2.has(u)) return idx.byA2.get(u);
  if (u.length === 3 && idx.byA3.has(u)) return idx.byA3.get(u);
  const matches = idx.byName.get(t.toLowerCase()) || [];
  return matches.length === 1 ? matches[0] : null;
}

function colorForValue(value, min, max, scheme) {
  const colors = COLOR_SCHEMES[scheme] || COLOR_SCHEMES.blues;
  if (min === max) return colors[Math.floor(colors.length / 2)];
  const t = Math.max(0, Math.min(1, (value - min) / (max - min)));
  const i = Math.min(colors.length - 1, Math.floor(t * (colors.length - 1) + 1e-9));
  return colors[i];
}

async function renderGeoMap(comp, model, mount, teardowns, root) {
  ensureStylesheet(PINNED.leafletCss);
  const title = resolveValue(model, comp.title);
  const caption = resolveValue(model, comp.caption);
  const legend = resolveValue(model, comp.valueLegend);
  const mode = comp.mode;
  const scheme = COLOR_SCHEMES[comp.colorScheme] ? comp.colorScheme : "blues";
  const wrap = el("div", { class: "kviz-map" });
  if (title) wrap.appendChild(el("div", { class: "kviz-gantt-title" }, [String(title)]));
  if (caption) wrap.appendChild(el("div", { class: "kviz-caption" }, [String(caption)]));
  const layout = el("div", { class: "kviz-map-layout" });
  const mapEl = el("div", { class: "kviz-map-canvas" });
  const side = el("div", { class: "kviz-map-side" });
  layout.appendChild(mapEl);
  layout.appendChild(side);
  wrap.appendChild(layout);
  const attrib = el("div", { class: "kviz-map-attrib" }, [
    "Boundaries: Natural Earth 110m admin-0 (public domain). Tiles: © OpenStreetMap contributors © CARTO. Values come only from this ticket's snapshot; unmatched regions are listed, not invented.",
  ]);
  wrap.appendChild(attrib);
  mount.appendChild(wrap);

  const ctxRoot = root || mount.closest("#viz-root");
  try {
    await loadScript(PINNED.leaflet);
    const Lref = window.L;
    if (!Lref || !Lref.map) throw new Error("Leaflet failed to load");
    const atlas = await loadAtlas();
    const idx = atlasIndexes(atlas);
    const regions = deepcopy(resolveValue(model, comp.regions) || []);
    const points = deepcopy(resolveValue(model, comp.points) || []);
    const unmapped = [];
    const mappedByKey = new Map();
    const featureKey = (feat) => {
      const p = (feat && feat.properties) || {};
      return String(p.isoA2 || p.isoA3 || p.name || "");
    };
    if (mode === "choropleth" || mode === "both") {
      (Array.isArray(regions) ? regions : []).forEach((row) => {
        const feat = resolveRegionFeature(row && row.regionCode, idx) || resolveRegionFeature(row && row.regionName, idx);
        if (!feat) {
          unmapped.push({ kind: "region", code: row && row.regionCode, name: row && (row.regionName || row.label), value: row && row.value });
        } else {
          mappedByKey.set(featureKey(feat), { feature: feat, row });
        }
      });
    }
    const mapped = [...mappedByKey.values()];
    const lookupMapped = (feat) => mappedByKey.get(featureKey(feat));
    const map = Lref.map(mapEl, { worldCopyJump: true, attributionControl: true });
    teardowns.push(() => { try { map.remove(); } catch (_) {} });
    map.attributionControl.setPrefix("");
    const tiles = Lref.tileLayer(PINNED.cartoTiles, {
      attribution: "© OpenStreetMap contributors © CARTO",
      maxZoom: 8,
    });
    tiles.on("tileerror", () => { /* choropleth still draws on vendored polygons */ });
    tiles.addTo(map);
    const values = mapped.map((m) => Number(m.row.value)).filter((n) => Number.isFinite(n));
    const vmin = values.length ? Math.min(...values) : 0;
    const vmax = values.length ? Math.max(...values) : 1;
    const layer = Lref.geoJSON(atlas, {
      style: (feat) => {
        const hit = lookupMapped(feat);
        if (!hit) {
          return { color: "#9aa5b1", weight: 0.6, fillColor: "#f4f5f7", fillOpacity: 0.5 };
        }
        return {
          color: "#445",
          weight: 0.8,
          fillColor: colorForValue(Number(hit.row.value), vmin, vmax, scheme),
          fillOpacity: 0.85,
        };
      },
      onEachFeature: (feat, lyr) => {
        const hit = lookupMapped(feat);
        const name = (feat.properties && (feat.properties.name || feat.properties.isoA2)) || "";
        const label = hit ? `${name}: ${hit.row.label != null ? hit.row.label : hit.row.value}` : name;
        lyr.bindTooltip(escapeText(label), { sticky: true });
        lyr.on("click", () => lyr.openTooltip());
      },
    });
    layer.addTo(map);
    if (mode === "markers" || mode === "both") {
      (Array.isArray(points) ? points : []).forEach((pt) => {
        const lat = Number(pt.lat), lon = Number(pt.lon);
        if (!Number.isFinite(lat) || !Number.isFinite(lon) || lat < -90 || lat > 90 || lon < -180 || lon > 180) {
          unmapped.push({ kind: "point", code: pt.regionCode, name: pt.label, value: pt.value });
          return;
        }
        const m = Lref.circleMarker([lat, lon], {
          radius: 6,
          color: "#172b4d",
          weight: 1,
          fillColor: colorForValue(Number.isFinite(Number(pt.value)) ? Number(pt.value) : vmax, vmin, vmax, scheme),
          fillOpacity: 0.9,
        });
        const text = escapeText(pt.label != null ? pt.label : `${lat}, ${lon}`);
        m.bindTooltip(text);
        m.addTo(map);
      });
    }
    try {
      const bounds = layer.getBounds();
      if (bounds && bounds.isValid()) map.fitBounds(bounds, { padding: [12, 12], maxZoom: 5 });
      else map.setView([20, 0], 2);
    } catch (_) {
      map.setView([20, 0], 2);
    }
    map.on("moveend zoomend", () => markDirty(ctxRoot));

    if (legend) side.appendChild(el("div", { class: "kviz-caption" }, [String(legend)]));
    if ((mode === "choropleth" || mode === "both") && values.length) {
      const scale = el("div", { class: "kviz-map-legend" });
      scale.appendChild(el("div", { class: "kviz-caption" }, [String(vmin) + " – " + String(vmax)]));
      const row = el("div", { class: "kviz-map-swatches" });
      (COLOR_SCHEMES[scheme] || COLOR_SCHEMES.blues).forEach((c) => {
        row.appendChild(el("span", { class: "kviz-swatch", style: { background: c } }));
      });
      scale.appendChild(row);
      side.appendChild(scale);
    }
    const um = el("div", { class: "kviz-unmapped" });
    um.appendChild(el("div", { class: "kviz-gantt-inspector-title" }, ["Unmapped"]));
    if (!unmapped.length) {
      um.appendChild(el("div", { class: "kviz-caption" }, ["All rows matched the vendored ISO 3166-1 atlas."]));
    } else {
      unmapped.forEach((u) => {
        const line = [u.kind, u.code, u.name, u.value != null ? String(u.value) : ""].filter(Boolean).join(" · ");
        um.appendChild(el("div", { class: "kviz-unmapped-row" }, [line]));
      });
    }
    side.appendChild(um);
    setTimeout(() => { try { map.invalidateSize(); } catch (_) {} }, 80);
  } catch (err) {
    wrap.appendChild(el("div", { class: "kviz-error" }, [
      "Could not load the map. " + (err && err.message ? err.message : String(err)),
    ]));
  }
}

const MERMAID_INIT_RE = /%%\s*\{\s*init\b/i;
const MERMAID_DIR_RE = /%%\s*\{/i;
const MERMAID_CLICK_RE = /^\s*click\b/im;
const MERMAID_IMPORT_RE = /@import\b|!include\b/i;

function mermaidLeadingType(source) {
  const lines = String(source || "").split(/\r?\n/);
  for (const line of lines) {
    const s = line.trim();
    if (!s || s.startsWith("%%")) continue;
    if (s.startsWith("---")) return "---";
    const sorted = MERMAID_ALLOWED.slice().sort((a, b) => b.length - a.length);
    for (const kw of sorted) {
      if (s === kw || s.startsWith(kw + " ") || s.startsWith(kw + "\t")) return kw;
    }
    return s.split(/\s+/)[0] || null;
  }
  return null;
}

function mermaidClientErrors(source) {
  const errors = [];
  if (typeof source !== "string" || !source.trim()) return ["Source must be non-empty Mermaid text."];
  if (source.length > 64 * 1024) errors.push("Source exceeds the 64 KiB cap.");
  if (source.split(/\r?\n/).length > 400) errors.push("Source has more than 400 lines.");
  if (/^\s*---/m.test(source)) errors.push("YAML frontmatter is not allowed.");
  if (MERMAID_INIT_RE.test(source) || MERMAID_DIR_RE.test(source)) errors.push("Mermaid init/config directives are not allowed.");
  if (MERMAID_CLICK_RE.test(source)) errors.push("Mermaid click statements are not allowed.");
  if (MERMAID_IMPORT_RE.test(source)) errors.push("Remote imports are not allowed.");
  if (/(https?:|javascript:|data:text\/html|vbscript:)/i.test(source)) errors.push("URLs are not allowed in Mermaid source.");
  if (/<\s*(script|iframe|object|embed|link|style|img|svg|form|html|body)\b/i.test(source)) errors.push("HTML is not allowed in Mermaid source.");
  const leading = mermaidLeadingType(source);
  if (!leading || MERMAID_ALLOWED.indexOf(leading) < 0) {
    errors.push("Diagram type " + JSON.stringify(leading) + " is not allowlisted.");
  }
  return errors;
}

let mermaidReady = null;
async function ensureMermaid() {
  if (mermaidReady) return mermaidReady;
  mermaidReady = import(PINNED.mermaid).then((mod) => {
    const mermaid = mod.default || mod.mermaid || mod;
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      htmlLabels: false,
      theme: "neutral",
    });
    return mermaid;
  });
  return mermaidReady;
}

let mermaidRenderSeq = 0;

async function renderMermaidSvg(container, source, lastGood) {
  const mermaid = await ensureMermaid();
  const id = "kviz-mmd-" + (++mermaidRenderSeq);
  const { svg } = await mermaid.render(id, source);
  const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
  if (doc.querySelector("parsererror, script, iframe, foreignObject")) {
    throw new Error("Mermaid produced disallowed markup");
  }
  const node = doc.documentElement;
  container.replaceChildren(node);
  return true;
}

function renderMermaid(comp, model, ctx) {
  const initial = resolveValue(model, comp.source) || "";
  const title = resolveValue(model, comp.title) || "";
  const editable = comp.editable !== false && isV2Catalog(comp, ctx);
  const wrap = el("div", { class: "kviz-mermaid" });
  if (title) wrap.appendChild(el("div", { class: "kviz-gantt-title" }, [String(title)]));
  const split = el("div", { class: "kviz-mermaid-split" + (editable ? " editable" : "") });
  const diagram = el("div", { class: "kviz-mermaid-diagram" });
  const errBox = el("div", { class: "kviz-error", hidden: "true" });
  wrap.appendChild(split);
  wrap.appendChild(errBox);
  const root = ctx && ctx.root;
  let current = String(initial);
  let lastGood = current;
  let debounce = null;

  const showErr = (msg) => { if (msg) { errBox.hidden = false; errBox.textContent = msg; } else { errBox.hidden = true; errBox.textContent = ""; } };

  const draw = async (source, fromEditor) => {
    const errs = mermaidClientErrors(source);
    if (errs.length) {
      showErr(errs[0]);
      return;
    }
    try {
      await renderMermaidSvg(diagram, source, lastGood);
      lastGood = source;
      showErr("");
      if (fromEditor) markDirty(root);
      if (root && editable) setHostState(root, { source, component: "MermaidDiagram", canSave: true });
    } catch (err) {
      showErr("Could not render diagram: " + (err && err.message ? err.message : String(err)) + ". The last good diagram is kept.");
    }
  };

  if (editable) {
    const editorPane = el("div", { class: "kviz-mermaid-editor-pane" });
    const editor = el("textarea", { class: "kviz-mermaid-editor", spellcheck: "false" });
    editor.value = current;
    const applyBtn = el("button", { type: "button", class: "kviz-tool-btn" }, ["Apply"]);
    const run = () => { current = editor.value; draw(current, true); };
    applyBtn.addEventListener("click", run);
    editor.addEventListener("input", () => {
      current = editor.value;
      if (root) setHostState(root, { source: current, component: "MermaidDiagram", canSave: true, dirty: true });
      clearTimeout(debounce);
      debounce = setTimeout(() => draw(current, true), 400);
    });
    editorPane.appendChild(el("div", { class: "kviz-caption" }, ["Source (Mermaid text)"]));
    editorPane.appendChild(editor);
    editorPane.appendChild(applyBtn);
    split.appendChild(editorPane);
    if (root) setHostState(root, { source: current, component: "MermaidDiagram", canSave: true, dirty: false });
  }
  split.appendChild(diagram);
  draw(current, false);
  return wrap;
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
  if (type === "GanttChart") return renderGantt(comp, ctx.dataModel, ctx);
  if (type === "MermaidDiagram") return renderMermaid(comp, ctx.dataModel, ctx);
  if (type === "AgGrid" || type === "GraphicWalker" || type === "GeoMap") {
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
  root._kanbanVizState = null;
  root._kanbanVizOnDirty = null;
  root.replaceChildren();
}

export function isDirty(root) {
  return !!(root && root._kanbanVizState && root._kanbanVizState.dirty);
}

export function getHostState(root) {
  return (root && root._kanbanVizState) || null;
}

export function markClean(root, revision) {
  if (!root) return;
  setHostState(root, { dirty: false, revision: revision || (root._kanbanVizState && root._kanbanVizState.revision) });
}

export function collectSavePayload(root) {
  const st = root && root._kanbanVizState;
  if (!st || !st.canSave) return null;
  if (st.component === "GanttChart") return { component: "GanttChart", tasks: deepcopy(st.tasks || []) };
  if (st.component === "MermaidDiagram") return { component: "MermaidDiagram", source: st.source || "" };
  return null;
}

export function shouldRefreshHost(currentRevision, incomingRevision, dirty) {
  if (!incomingRevision) return currentRevision ? "keep" : "remount";
  if (currentRevision === incomingRevision) return "keep";
  if (dirty) return "conflict";
  return "remount";
}

export async function mountVisualization(root, payload, options) {
  teardownVisualization(root);
  if (!root) return null;
  const opts = options || {};
  root._kanbanVizOnDirty = typeof opts.onDirtyChange === "function" ? opts.onDirtyChange : null;
  const messages = payload && payload.messages;
  const applied = applyMessages(messages);
  const ctx = {
    ...applied,
    asyncWidgets: [],
    root,
    payloadCatalogId: (payload && payload.catalog_id) || "",
  };
  const surface = el("div", { class: "kviz-surface", "data-surface-id": applied.surfaceId || "" });
  if (applied.components.has("root")) surface.appendChild(renderTree("root", ctx));
  else surface.appendChild(el("div", { class: "kviz-error" }, ["Snapshot has no root component."]));
  root.appendChild(surface);
  const teardowns = [];
  root._kanbanVizTeardowns = teardowns;
  root._kanbanVizSurfaceId = applied.surfaceId;
  setHostState(root, {
    dirty: false,
    canSave: false,
    revision: payload && payload.revision,
    catalogId: ctx.payloadCatalogId || applied.catalogId,
    surfaceId: applied.surfaceId,
  });
  for (const w of ctx.asyncWidgets) {
    if (w.type === "AgGrid") await renderAgGrid(w.comp, ctx.dataModel, w.slot, teardowns, root);
    else if (w.type === "GraphicWalker") await renderGraphicWalker(w.comp, ctx.dataModel, w.slot, teardowns, root);
    else if (w.type === "GeoMap") await renderGeoMap(w.comp, ctx.dataModel, w.slot, teardowns, root);
  }
  return applied.surfaceId;
}

window.KanbanViz = {
  mountVisualization,
  teardownVisualization,
  isDirty,
  getHostState,
  markClean,
  collectSavePayload,
  shouldRefreshHost,
};
