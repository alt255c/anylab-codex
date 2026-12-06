"use strict";

function startActivityGrid() {
  const canvas = document.querySelector("#activity-grid");
  const context = canvas.getContext("2d");
  if (!context) return;
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const idleColor = "#202731";
  const step = 21;
  const size = 15;
  const active = new Map();
  let columns, rows, request = 0, lastPaint = 0, nextPulse = 0;

  function paintCell(index, color, opacity = 1) {
    context.fillStyle = color;
    context.globalAlpha = opacity;
    context.beginPath();
    context.roundRect((index % columns) * step + 3, Math.floor(index / columns) * step + 3, size, size, 3);
    context.fill();
    context.globalAlpha = 1;
  }

  function animate(now) {
    request = requestAnimationFrame(animate);
    if (now - lastPaint < 65) return;
    lastPaint = now;
    if (now >= nextPulse) {
      const count = columns * rows;
      nextPulse = now + 420;
      for (let i = 0; i < Math.max(1, Math.round(count * .012)); i++) {
        const index = Math.floor(Math.random() * count);
        if (active.has(index)) continue;
        const light = Math.random() < .78;
        active.set(index, {
          start: now + Math.random() * 400,
          hold: light ? 1250 + Math.random() * 950 : 220 + Math.random() * 330,
          fade: light ? 950 : 420,
          color: light ? "#52c86a" : "#216e39",
        });
      }
    }
    for (const [index, pulse] of active) {
      const age = now - pulse.start;
      if (age < 0) continue;
      context.clearRect((index % columns) * step, Math.floor(index / columns) * step, step, step);
      paintCell(index, idleColor);
      const opacity = Math.min(1, age / 230, 1 - (age - 230 - pulse.hold) / pulse.fade);
      if (opacity > 0) paintCell(index, pulse.color, opacity);
      if (age >= 230 + pulse.hold + pulse.fade) active.delete(index);
    }
  }

  function reset() {
    cancelAnimationFrame(request);
    request = 0;
    active.clear();
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    const {width, height} = canvas.getBoundingClientRect();
    canvas.width = Math.ceil(width * scale);
    canvas.height = Math.ceil(height * scale);
    columns = Math.ceil(width / step);
    rows = Math.ceil(height / step);
    context.setTransform(scale, 0, 0, scale, 0, 0);
    for (let index = 0; index < columns * rows; index++) paintCell(index, idleColor);
    if (!document.hidden && !reducedMotion.matches) {
      nextPulse = performance.now() + 160;
      request = requestAnimationFrame(animate);
    }
  }

  reset();
  window.addEventListener("resize", reset);
  document.addEventListener("visibilitychange", reset);
  reducedMotion.addEventListener("change", reset);
}

startActivityGrid();

const form = document.querySelector("#config");
const statusLine = document.querySelector("#status");
const resumeButton = document.querySelector("#resume");
const stopButton = document.querySelector("#stop");
const refreshCashier = document.querySelector("#refresh-cashier");
const downloadButton = document.querySelector("#download");
const assistantPanel = document.querySelector("#assistant-handoff");
const assistantRequest = document.querySelector("#assistant-request");
const retryFeedback = document.querySelector("#retry-feedback");
const codexModel = document.querySelector("#codex-model");
const codexEffort = document.querySelector("#codex-effort");
const codexSpeed = document.querySelector("#codex-speed");
let codexOptions;

function updateCodexOptions(initial = false) {
  const model = codexOptions.models[codexModel.value];
  const prior = initial ? codexOptions.default_effort : codexEffort.value;
  codexEffort.replaceChildren(...(model?.efforts ?? []).map(
    effort => new Option(codexOptions.efforts[effort], effort)));
  codexEffort.disabled = !model;
  codexSpeed.disabled = !model;
  if (model?.efforts.includes(prior)) codexEffort.value = prior;
  else if (model?.efforts.includes(model.default_effort)) codexEffort.value = model.default_effort;
  const fast = codexSpeed.querySelector('[value="fast"]');
  fast.disabled = !model?.fast;
  if (fast.disabled) codexSpeed.value = "standard";
  else if (initial && codexOptions.default_fast) codexSpeed.value = "fast";
}
const nativeApproval = document.querySelector("#native-approval");
const retryNativeApproval = document.querySelector("#retry-native-approval");
const submitButtons = Array.from(form.querySelectorAll('[type="submit"]'));
const token = document.querySelector('meta[name="anylab-token"]').content;
let catalog, selected, jobId, running = false;
let currentView = "setup";

function switchView(view) {
  const changed = currentView !== view;
  currentView = view;
  for (const button of document.querySelectorAll("[data-view]")) {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  document.querySelector("#setup-view").hidden = view !== "setup";
  document.querySelector("#builds-view").hidden = view !== "builds";
  const url = new URL(location.href);
  url.searchParams.set("view", view);
  history.replaceState(null, "", url);
  if (changed) window.scrollTo(0, 0);
}

function switchSettings(section) {
  for (const button of form.querySelectorAll("[data-settings]")) {
    button.setAttribute("aria-current", String(button.dataset.settings === section));
  }
  for (const panel of form.querySelectorAll("[data-settings-panel]")) {
    panel.hidden = panel.dataset.settingsPanel !== section;
  }
}

for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => switchView(button.dataset.view));
}
for (const button of form.querySelectorAll("[data-settings]")) {
  button.addEventListener("click", () => switchSettings(button.dataset.settings));
}
form.addEventListener("invalid", event => {
  if (event.target !== form.querySelector(":invalid")) return;
  const panel = event.target.closest("[data-settings-panel]");
  if (panel) switchSettings(panel.dataset.settingsPanel);
  const details = event.target.closest("details");
  if (details) details.open = true;
}, true);
let previewedJob;
let pollTimer;
let historyFingerprint;
let visibleJobState;
let transcriptFingerprint;

function showTranscript(status) {
  const panel = document.querySelector("#codex-transcript");
  const list = document.querySelector("#codex-messages");
  const messages = status.codex_messages ?? [];
  const working = status.state === "running";
  panel.hidden = !messages.length && (!working || !Object.hasOwn(status, "codex_messages"));
  document.querySelector("#codex-transcript-empty").hidden = !!messages.length;
  document.querySelector("#codex-transcript-state").textContent = working ? "Обновляется" : "";
  const fingerprint = JSON.stringify(messages);
  if (fingerprint === transcriptFingerprint) return;
  transcriptFingerprint = fingerprint;
  const follow = list.scrollHeight - list.scrollTop - list.clientHeight < 24;
  list.replaceChildren(...messages.map(message => {
    const item = document.createElement("li");
    item.textContent = message;
    return item;
  }));
  if (follow) list.scrollTop = list.scrollHeight;
}

const stateNames = {
  running: "В работе", error: "Требует внимания", cancelled: "Остановлена",
  interrupted: "Прервана", preview: "Предпросмотр", stale_preview: "Старый предпросмотр",
  prepared: "Модели готовы", complete: "Готова", stage_complete: "Этап готов", assistant_required: "Нужен Codex",
};

function showProgress(status) {
  const steps = status.steps ?? [];
  const done = steps.filter(step => step.state === "done").length;
  const fractional = steps.reduce((sum, step) =>
    sum + (step.state !== "done" && step.total ? step.count / step.total : 0), done);
  document.querySelector("#job-progress").hidden = !steps.length;
  const bar = document.querySelector("#progress-bar");
  const percent = steps.length ? Math.floor(100 * fractional / steps.length) : 0;
  bar.max = 100;
  bar.value = percent;
  document.querySelector("#progress-count").textContent = `${percent}% · ${done} из ${steps.length} этапов`;
  const rows = steps.map(step => {
    const row = document.createElement("li");
    row.dataset.state = step.state;
    if (step.state === "active") row.setAttribute("aria-current", "step");
    const dot = document.createElement("span");
    dot.className = "step-dot";
    dot.setAttribute("aria-hidden", "true");
    dot.textContent = step.state === "done" ? "✓" : step.state === "failed" ? "!" : "";
    const label = document.createElement("span");
    label.textContent = step.label;
    row.append(dot, label);
    if (step.state === "failed") {
      const failure = document.createElement("small");
      failure.textContent = "Ошибка";
      row.append(failure);
    }
    if (step.total != null) {
      const count = document.createElement("small");
      count.textContent = `${step.count} / ${step.total}`;
      row.append(count);
    }
    if (step.key && status.state !== "running") {
      const repeat = document.createElement("button");
      repeat.type = "button";
      repeat.className = "secondary repeat-step";
      repeat.textContent = "Повторить";
      repeat.setAttribute("aria-label", "Повторить этап " + step.label);
      repeat.addEventListener("click", async () => {
        repeat.disabled = true;
        try {
          await api("/api/jobs/" + status.id + "/resume", {
            stage: step.key,
            feedback: status.retry_feedback && step.key !== "archive" ? retryFeedback.value : "",
            native_approval: retryNativeApproval.checked,
          });
          await poll();
        } catch (error) {
          showError(error);
          repeat.disabled = false;
        }
      });
      row.append(repeat);
    }
    return row;
  });
  document.querySelector("#job-steps").replaceChildren(...rows);
}

async function showHistory() {
  const jobs = await (await api("/api/jobs")).json();
  setRunning(jobs.some(job => job.state === "running"));
  const fingerprint = JSON.stringify([jobId, jobs]);
  if (historyFingerprint === fingerprint) return jobs;
  historyFingerprint = fingerprint;
  document.querySelector("#history-count").textContent = jobs.length || "";
  document.querySelector("#history-empty").hidden = !!jobs.length;
  document.querySelector("#history-list").replaceChildren(...jobs.map(job => {
    const item = document.createElement("li");
    const open = document.createElement("button");
    open.type = "button";
    open.className = "history-open";
    open.setAttribute("aria-pressed", String(job.id === jobId));
    const name = document.createElement("strong");
    name.textContent = `ЛР${job.config.lab} · ${job.config.student}`;
    const details = document.createElement("small");
    const timestamp = new Intl.DateTimeFormat("ru", { dateStyle: "short", timeStyle: "short" }).format(new Date(job.created));
    details.textContent = `${timestamp} · ${stateNames[job.state] ?? job.state}`;
    open.append(name, details);
    open.addEventListener("click", () => openJob(job.id).catch(showError));
    item.append(open);
    return item;
  }));
  return jobs;
}

async function openJob(id) {
  clearTimeout(pollTimer);
  jobId = id;
  showTranscript({});
  document.querySelector("#build-state").hidden = true;
  document.querySelector("#job-codex").hidden = true;
  previewedJob = undefined;
  visibleJobState = undefined;
  const url = new URL(location.href);
  if (id) {
    url.searchParams.set("job", id);
    sessionStorage.setItem("anylab-job", id);
  } else {
    url.searchParams.delete("job");
    sessionStorage.removeItem("anylab-job");
  }
  history.replaceState(null, "", url);
  document.querySelector("#photos").hidden = true;
  document.querySelector("#controls").hidden = true;
  document.querySelector("#job-progress").hidden = true;
  window.jobSettings.clear();
  assistantPanel.hidden = true;
  retryFeedback.value = "";
  retryNativeApproval.checked = true;
  document.querySelector("#retry-feedback-option").hidden = true;
  document.querySelector("#retry-native-approval-option").hidden = true;
  if (id) await poll();
  else {
    document.querySelector("#job-title").textContent = "Ход сборки";
    statusLine.textContent = "Выберите сборку в истории или создайте новую в настройках.";
    await showHistory();
  }
}

async function api(path, payload) {
  const options = {headers: {"X-AnyLab-Token": token}};
  if (payload !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  if (!response.ok) throw new Error((await response.json()).error);
  return response;
}

function setRunning(value) {
  running = value;
  for (const button of submitButtons) button.disabled = value;
}

const addonDrafts = new Map();

function renderAddons(item, lab) {
  const container = document.querySelector("#addons");
  container.replaceChildren();
  if (!item.addon_groups) return;
  if (!addonDrafts.has(lab)) addonDrafts.set(lab, {});
  const drafts = addonDrafts.get(lab);
  for (const [group, keys] of Object.entries(item.addon_groups)) {
    const category = document.createElement("fieldset");
    category.className = "addon-group";
    const title = document.createElement("legend");
    title.textContent = group;
    const list = document.createElement("div");
    list.className = "addon-list";
    category.append(title, list);
    for (const key of keys) {
      const card = document.createElement("div");
      card.className = "addon-card";
      const label = document.createElement("label");
      label.className = "addon-toggle";
      const toggle = document.createElement("input");
      Object.assign(toggle, {type: "checkbox", name: "addons", value: key});
      toggle.checked = drafts[key]?.enabled ?? false;
      label.append(toggle, document.createTextNode(item.addons[key]));
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Настроить";
      summary.setAttribute("aria-label", "Настроить " + item.addons[key]);
      const fields = document.createElement("fieldset");
      fields.className = "fields addon-fields";
      for (const [setting, spec] of Object.entries(item.addon_fields[key])) {
        const field = document.createElement("label");
        field.textContent = spec.label;
        const input = document.createElement("input");
        input.type = spec.type === "integer" ? "number" : spec.type;
        input.value = drafts[key]?.values?.[setting] ?? spec.default;
        if (spec.type === "integer") Object.assign(input, {min: spec.min, max: spec.max, step: 1, required: true});
        if (spec.type === "text") {
          input.maxLength = spec.max;
          if (setting === "text") input.placeholder = lab === "4" ? "Название станции" : "Текст компоновки";
        }
        input.addEventListener("change", () => {
          const entry = drafts[key] ??= {enabled: toggle.checked, values: {}};
          entry.values[setting] = spec.type === "integer" ? input.valueAsNumber : input.value;
        });
        field.append(input);
        fields.append(field);
      }
      function sync() {
        (drafts[key] ??= {values: {}}).enabled = toggle.checked;
        if (!toggle.checked) details.open = false;
        details.hidden = !toggle.checked;
        fields.disabled = !toggle.checked;
      }
      toggle.addEventListener("change", sync);
      sync();
      details.append(summary, fields);
      card.append(label, details);
      list.append(card);
    }
    container.append(category);
  }
}

function selectLab(lab) {
  selected = lab;
  const item = catalog[lab];
  const early = Number(lab) <= 3;
  const sceneOptions = Boolean(item.video_editor);
  form.elements.idea.disabled = lab === "7";
  form.elements.idea.closest("label").hidden = lab === "7";
  form.elements.speed.disabled = lab === "7";
  form.elements.speed.closest("label").hidden = lab === "7";
  document.querySelector('[data-settings-panel="scene"] h2').textContent = sceneOptions ? "Сцена" : "Задание";
  document.querySelector("#randomize-scene").hidden = !sceneOptions;
  document.querySelector("#lab-context").textContent = "Лабораторная №" + lab;
  document.querySelector("#lab-heading").textContent = item.title;
  form.querySelector('[data-settings="scene"]').textContent = sceneOptions ? "Сцена" : "Задание";
  form.elements.hold.disabled = !sceneOptions || lab === "6";
  document.querySelector("#hold-option").hidden = form.elements.hold.disabled;
  document.querySelector("#metro-hint").hidden = lab !== "4";
  document.querySelector("#template-options").hidden = !sceneOptions;
  document.querySelector("#addon-options").hidden = !sceneOptions;
  for (const button of submitButtons) button.hidden = (early && button.value !== "full") ||
    (lab === "7" && button.value === "preview");
  document.querySelector("#build-package").textContent = early ? "Выполнить через Codex" : "Собрать комплект";
  document.querySelector("#codex-hint").textContent = early
    ? "Codex выполнит задания, проверит модели и подготовит отчёт."
    : lab === "7" ? "AnyLab выполняет эксперименты выбранного варианта и формирует отчёт. Codex используется для перевода."
    : "Заполните пожелания, чтобы Codex доработал модели. При сборке комплекта Codex также пишет текст отчёта.";
  for (const button of document.querySelectorAll("#labs button")) {
    button.setAttribute("aria-current", String(button.dataset.lab === lab));
  }
  const group = document.querySelector("#templates");
  group.replaceChildren();
  for (const [value, text] of Object.entries(item.templates)) {
      const label = document.createElement("label");
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "template";
      input.value = value;
      input.checked = group.children.length === 0;
      label.append(input, document.createTextNode(text));
      group.append(label);
  }
  renderAddons(item,lab);
  const details = document.querySelector("#details");
  details.replaceChildren();
  const carPanel = document.querySelector("#car-colors");
  const carFields = document.querySelector("#car-color-fields");
  carPanel.hidden = !item.car_colors;
  carFields.replaceChildren();
  if (item.car_colors) {
    const {fuels, palette} = item.car_colors;
    for (const [fuel, [title, initial]] of Object.entries(fuels)) {
      const label = document.createElement("label");
      const swatch = document.createElement("canvas");
      swatch.className = "color-swatch";
      swatch.width = swatch.height = 28;
      swatch.setAttribute("aria-hidden", "true");
      const select = document.createElement("select");
      select.dataset.fuel = fuel;
      for (const [key, color] of Object.entries(palette)) {
        select.add(new Option(color.label, key));
      }
      select.value = initial;
      const paintSwatch = () => {
        const context = swatch.getContext("2d");
        if (!context) return;
        context.fillStyle = palette[select.value].hex;
        context.fillRect(0, 0, swatch.width, swatch.height);
      };
      paintSwatch();
      select.addEventListener("change", paintSwatch);
      label.append(swatch, title, select);
      carFields.append(label);
    }
  }
  const choices = {...item.choices};
  if (item.variants.length) choices.variant = Object.fromEntries(item.variants.map(v =>
    [v, item.variant_titles ? v + " · " + item.variant_titles[v] : v]));
  for (const [name, values] of Object.entries(choices)) {
    const label = document.createElement("label");
    label.textContent = ({layout: "Трасса", component: "Деталь", variant: "Вариант", metro_station: "Станция метро", mall: "Торговый центр (4.2)"})[name];
    const select = document.createElement("select");
    select.name = name;
    for (const [value, title] of Object.entries(values)) select.add(new Option(title, value));
    label.append(select);
    details.append(label);
  }
  for (const [name, title] of Object.entries(item.fields)) {
    if (name === "sign") continue;
    const label = document.createElement("label");
    label.textContent = title;
    const input = document.createElement("input");
    input.name = name;
    input.maxLength = name === "station" ? 70 : 50;
    label.append(input);
    details.append(label);
  }
  const palettes = {
    "4": [["metro_walls","Стены метро","#d7c4a7"],["metro_accent","Пути на плане и акценты","#174e3c"],
          ["mall_floor","Пол ТЦ","#d7d9d7"],["mall_facade","Фасад ТЦ","#98b5bc"]],
    "5": [["ordinary","Обычная","#19b6b0"],["fragile","Хрупкая","#f28a3c"],
          ["manual","Ручная","#2457cc"],["sheet","Лист","#fff1cf"],["tape","Лента","#f28a3c"],
          ["rollers","Ролики конвейера","#8a9297"]],
    "6": [["station_roof","Крыша","#d9ccaa"],["station_walls","Стены","#254f54"],
          ["station_trim","Стойки и окантовка","#278579"]],
  };
  if (palettes[lab]) {
    const colors = palettes[lab];
    for (const [key, title, initial] of colors) {
      const label = document.createElement("label");
      label.textContent = "Цвет · " + title;
      const input = document.createElement("input");
      input.type = "color";
      input.name = "color-" + key;
      input.defaultValue = initial;
      input.value = initial;
      input.addEventListener("input", () => input.dataset.changed = "true");
      label.append(input);
      details.append(label);
    }
  }
  window.videoEditor.select(item, lab);
}

document.querySelector("#randomize-scene").addEventListener("click", () => {
  const pickOne = options => options[Math.floor(Math.random()*options.length)];
  const randomColor = () => "#" + Array.from({length:3}, () =>
    (40+Math.floor(Math.random()*177)).toString(16).padStart(2,"0")).join("");
  function change(input,value) {
    input.value=value;
    input.dispatchEvent(new Event("input",{bubbles:true}));
    input.dispatchEvent(new Event("change",{bubbles:true}));
  }
  document.querySelector("#composition").value="";
  const template=pickOne([...form.querySelectorAll('input[name="template"]')]);
  if (template) template.checked=true;
  const choices={4:["metro_station","mall"],5:["component","layout"],6:[]};
  for (const name of choices[selected]) {
    const control=form.elements[name];
    change(control,pickOne([...control.options]).value);
  }
  const addons=[...form.querySelectorAll(".addon-card")];
  const forced=pickOne(addons);
  for (const card of addons) {
    const toggle=card.querySelector('input[type="checkbox"]');
    toggle.checked=card===forced || Math.random()<.42;
    toggle.dispatchEvent(new Event("change",{bubbles:true}));
    if (toggle.checked) for (const color of card.querySelectorAll('input[type="color"]')) change(color,randomColor());
  }
  const palette=new Set();
  for (const color of form.querySelectorAll('input[name^="color-"]')) {
    let value;
    do {value=randomColor();} while (palette.has(value));
    palette.add(value);
    change(color,value);
  }
  const cars=[...form.querySelectorAll("select[data-fuel]")];
  const remaining=cars.length ? [...cars[0].options].map(option=>option.value) : [];
  for (const car of cars) change(car,remaining.splice(Math.floor(Math.random()*remaining.length),1)[0]);
});

async function poll() {
  clearTimeout(pollTimer);
  const selectedId = jobId;
  const status = await (await api("/api/jobs/" + selectedId)).json();
  if (jobId !== selectedId) return;
  visibleJobState = status.state;
  const stateLabel = document.querySelector("#build-state");
  stateLabel.textContent = stateNames[status.state] ?? status.state;
  stateLabel.dataset.state = status.state;
  stateLabel.hidden = false;
  document.querySelector("#job-title").textContent = `ЛР${status.config.lab} · ${status.config.student}`;
  statusLine.textContent = status.diagnostic ? status.message.split("\n")[0] : status.message;
  const codex = status.config.codex;
  const codexLabel = document.querySelector("#job-codex");
  codexLabel.hidden = !codex?.model;
  if (codex?.model) codexLabel.textContent = [
    codexOptions?.models[codex.model]?.title ?? codex.model,
    codexOptions?.efforts[codex.effort] ?? codex.effort,
    codex.fast ? "С ускорением" : "Обычный режим",
  ].join(" · ");
  showProgress(status);
  const diagnosticPanel = document.querySelector("#build-diagnostic");
  const diagnosticText = document.querySelector("#diagnostic-text");
  const diagnostic = status.diagnostic ?? "";
  if (diagnosticText.textContent !== diagnostic) {
    diagnosticText.textContent = diagnostic;
    document.querySelector("#copy-diagnostic-state").textContent = "";
    diagnosticPanel.querySelector("details").open = false;
  }
  diagnosticPanel.hidden = !diagnostic;
  window.jobSettings.render(status, catalog, codexOptions);
  showTranscript(status);
  assistantPanel.hidden = status.state !== "assistant_required";
  assistantRequest.value = status.assistant_request ?? "";
  stopButton.hidden = status.state !== "running";
  resumeButton.hidden = !["prepared", "preview", "stale_preview", "assistant_required", "error", "interrupted", "cancelled"].includes(status.state);
  const retry = ["assistant_required", "error", "interrupted", "cancelled"].includes(status.state);
  document.querySelector("#retry-feedback-option").hidden = !retry || !status.retry_feedback;
  document.querySelector("#retry-native-approval-option").hidden =
    status.state === "running" || !status.repeat_needs_native_approval;
  document.querySelector("#repeat-job").hidden = status.state === "running";
  resumeButton.textContent = ["assistant_required", "error"].includes(status.state) ? "Повторить этап" : "Продолжить сборку";
  refreshCashier.hidden = status.state !== "stale_preview" || status.config.lab !== "6";
  downloadButton.hidden = status.state !== "complete";
  document.querySelector("#delete-job").hidden = status.state === "running";
  document.querySelector("#controls").hidden = false;
  await showHistory();
  if (jobId !== selectedId) return;
  if (["preview", "complete"].includes(status.state) && previewedJob !== jobId) await showPhotos(status);
  if (status.state === "stale_preview") document.querySelector("#photos").hidden = true;
  if (running) pollTimer = setTimeout(() => poll().catch(showError), 1600);
}

async function showPhotos(status) {
  previewedJob = status.id;
  const list = document.querySelector("#photo-list");
  list.replaceChildren();
  for (const [part, frames] of Object.entries(status.result?.photos ?? {})) {
    const figure = document.createElement("figure");
    const select = document.createElement("select");
    select.setAttribute("aria-label", "Точка камеры " + part);
    const names = status.result.shot_labels?.[part] || [];
    for (const key of Object.keys(frames)) {
      const match = /^Ракурс (\d+)$/.exec(key);
      if (key !== "План" && !match) continue;
      const index = match ? Number(match[1]) : 0;
      select.add(new Option(names[index - 1] || key, index));
    }
    if (frames["Ракурс 1"]) select.value = "1";
    const image = document.createElement("img");
    image.alt = "Трёхмерный вид задания " + part;
    async function showFrame() {
      const index = select.value;
      const response = await api("/api/jobs/" + status.id + "/photos/" + part + "/" + index);
      const blob = await response.blob();
      if (select.value !== index) return;
      const url = URL.createObjectURL(blob);
      if (image.src) URL.revokeObjectURL(image.src);
      image.src = url;
    }
    select.addEventListener("change", () => showFrame().catch(showError));
    const label = document.createElement("figcaption");
    label.textContent = "Задание " + part;
    figure.append(label,select,image);
    list.append(figure);
    await showFrame();
  }
  document.querySelector("#photos").hidden = !list.children.length;
}

function showError(error) {
  statusLine.textContent = error.message;
  showHistory().catch(() => {});
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (running) return;
  const errorMessage = document.querySelector("#setup-error");
  errorMessage.hidden = true;
  const mode = event.submitter?.value || "full";
  if (!nativeApproval.checked && mode !== "prepare") {
    switchSettings("codex");
    errorMessage.textContent = "Для этого режима нужен запуск настольного AnyLogic.";
    errorMessage.hidden = false;
    nativeApproval.focus();
    return;
  }
  setRunning(true);
  document.querySelector("#controls").hidden = true;
  document.querySelector("#photos").hidden = true;
  assistantPanel.hidden = true;
  try {
    const formData = new FormData(form);
    const config = Object.fromEntries(formData);
    config.lab = selected;
    Object.assign(config, window.videoEditor.config());
    config.addons = formData.getAll("addons");
    config.addon_options = Object.fromEntries(config.addons
      .map(key => [key, addonDrafts.get(selected)?.[key]?.values ?? {}])
      .filter(([, values]) => Object.keys(values).length));
    config.seed = Number(config.seed);
    config.hold = Number(config.hold ?? 0);
    config.speed = Number(config.speed ?? 0);
    if (codexModel.value) config.codex = {
      model: codexModel.value, effort: codexEffort.value, fast: codexSpeed.value === "fast",
    };
    config.colors = Object.fromEntries(Array.from(form.querySelectorAll('input[type="color"][data-changed]'),
      input => [input.name.slice(6), input.value]));
    if (selected === "6") {
      config.car_colors = Object.fromEntries(Array.from(form.querySelectorAll("select[data-fuel]"),
        select => [select.dataset.fuel, select.value]));
    }
    const file = formData.get("photoFile");
    delete config.photoFile;
    if (file?.size) {
      if (file.size > 2097152) throw new Error("Фото должно быть не больше 2 МБ");
      config.photo_name = file.name;
      config.photo = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = reject;
        reader.onload = () => resolve(reader.result.split(",")[1]);
        reader.readAsDataURL(file);
      });
    }
    const response = await api("/api/jobs", {config, mode, native_approval: nativeApproval.checked});
    const {id} = await response.json();
    switchView("builds");
    await openJob(id);
  } catch (error) {
    if (currentView === "setup") {
      errorMessage.textContent = error.message;
      errorMessage.hidden = false;
    }
    showError(error);
  }
});

document.querySelector("#copy-diagnostic").addEventListener("click", async () => {
  const diagnostic = document.querySelector("#diagnostic-text");
  const message = document.querySelector("#copy-diagnostic-state");
  const prompt = "Разбери ошибку сборки AnyLab, исправь её причину и проверь упавший этап. Используй сохранённые результаты готовых этапов.";
  try {
    await navigator.clipboard.writeText(`${prompt}\n\n${diagnostic.textContent}`);
    message.textContent = "Скопировано. Вставьте в ChatGPT.";
  } catch {
    diagnostic.closest("details").open = true;
    diagnostic.focus();
    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(diagnostic);
    selection.removeAllRanges();
    selection.addRange(range);
    message.textContent = "Нажмите Ctrl+C, чтобы скопировать выделенный текст.";
  }
});

document.querySelector("#copy-assistant-request").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(assistantRequest.value);
    statusLine.textContent = "Запрос скопирован. Вставьте его в чат Codex, затем вернитесь к этой сборке.";
  } catch {
    assistantRequest.focus();
    assistantRequest.select();
  }
});

stopButton.addEventListener("click", async () => {
  stopButton.disabled = true;
  try {
    await api("/api/jobs/" + jobId + "/cancel", {});
    await poll();
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    stopButton.disabled = false;
  }
});

resumeButton.addEventListener("click", async () => {
  try {
    resumeButton.hidden = true;
    const feedback = document.querySelector("#retry-feedback-option").hidden ? "" : retryFeedback.value;
    await api("/api/jobs/" + jobId + "/resume", {feedback, native_approval: retryNativeApproval.checked});
    retryFeedback.value = "";
    await poll();
  } catch (error) { showError(error); resumeButton.hidden = false; }
});

const repeatJob = document.querySelector("#repeat-job");
repeatJob.addEventListener("click", async () => {
  const source = jobId;
  if (!source || visibleJobState === "running") return;
  repeatJob.disabled = true;
  try {
    const response = await api("/api/jobs/" + source + "/repeat", {
      native_approval: !document.querySelector("#retry-native-approval-option").hidden && retryNativeApproval.checked,
    });
    const {id} = await response.json();
    if (source === jobId) await openJob(id);
    else await showHistory();
  } catch (error) { showError(error); }
  finally { repeatJob.disabled = false; }
});

document.querySelector("#delete-job").addEventListener("click", () => {
  if (jobId && visibleJobState !== "running") document.querySelector("#remove-dialog").showModal();
});

document.querySelector("#confirm-remove").addEventListener("click", async () => {
  const id = jobId;
  const dialog = document.querySelector("#remove-dialog");
  dialog.close();
  try {
    await api("/api/jobs/" + id + "/delete", {});
    if (id === jobId) {
      const remaining = await showHistory();
      await openJob(remaining[0]?.id);
    }
  } catch (error) { showError(error); }
});

refreshCashier.addEventListener("click", async () => {
  try {
    refreshCashier.hidden = true;
    previewedJob = undefined;
    await api("/api/jobs/" + jobId + "/cashier-preview", {});
    await poll();
  } catch (error) { showError(error); refreshCashier.hidden = false; }
});

downloadButton.addEventListener("click", async () => {
  try {
    const response = await api("/api/jobs/" + jobId + "/archive");
    const objectUrl = URL.createObjectURL(await response.blob());
    const name = (response.headers.get("Content-Disposition") || "").split("''")[1];
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = name ? decodeURIComponent(name) : "Комплект.zip";
    link.click();
    setTimeout(() => URL.revokeObjectURL(objectUrl), 30000);
  } catch (error) { showError(error); }
});

(async () => {
  const [labCatalog, optionsResponse] = await Promise.all([
    api("/api/catalog").then(response => response.json()),
    fetch("/api/codex-options", {headers: {"X-AnyLab-Token": token}}),
  ]);
  catalog = labCatalog;
  if (optionsResponse.ok) {
    codexOptions = await optionsResponse.json();
    for (const [id, model] of Object.entries(codexOptions.models)) {
      if (model.efforts.length) codexModel.add(new Option(model.title, id));
    }
    if (codexOptions.models[codexOptions.default_model]?.efforts.length) {
      codexModel.value = codexOptions.default_model;
    }
    updateCodexOptions(true);
    codexModel.addEventListener("change", () => updateCodexOptions());
  } else {
    document.querySelector("#codex-options").hidden = true;
  }
  for (const [lab, item] of Object.entries(catalog)) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.lab = lab;
    const number = document.createElement("span");
    number.className = "lab-number";
    number.textContent = "ЛР" + lab;
    button.append(number, document.createTextNode(item.title));
    button.addEventListener("click", () => selectLab(lab));
    document.querySelector("#labs").append(button);
  }
  const params = new URLSearchParams(location.search);
  switchView(params.get("view") === "builds" || (!params.has("view") && params.has("job")) ? "builds" : "setup");
  jobId = params.get("job") || sessionStorage.getItem("anylab-job");
  const recent = await showHistory();
  const active = recent.find(job => job.id === jobId) ?? recent.find(job => job.state === "running") ?? recent[0];
  const requestedLab = params.get("lab");
  selectLab(requestedLab && Object.hasOwn(catalog, requestedLab) ? requestedLab : active?.config.lab ?? "4");
  if (params.get("settings") === "video" && catalog[selected].video_editor) switchSettings("video");
  await openJob(active?.id);
})().catch(showError);
