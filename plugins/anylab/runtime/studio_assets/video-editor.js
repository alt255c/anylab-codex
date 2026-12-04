"use strict";

window.videoEditor = (() => {
  const pick = selector => document.querySelector(selector);
  const tanker = pick("#tanker-enabled");
  const tanks = pick("#tanks-enabled");
  const hasTanker = () => tanker.checked && tanks.checked;
  const composition = pick("#composition");
  const drafts = new Map();
  let item, lab, part;
  let expanded = -1;
  const noTanker = new Set(["tanker", "unload", "half"]);
  const hiddenEvents = event =>
    (!hasTanker() && noTanker.has(event)) ||
    (part === "6.1" && ["driver", "cashier", "return"].includes(event));
  const hiddenTarget = target => (!hasTanker() && target === "tanker") ||
    (part === "6.1" && target === "driver");
  let tankerPreference = true;
  try { tankerPreference = sessionStorage.getItem("anylab-tanker") !== "off"; } catch {}
  try { tanks.checked = sessionStorage.getItem("anylab-tanks") !== "off"; } catch {}

  function make(tag, value, className) {
    const node = document.createElement(tag);
    if (value) node.textContent = value;
    if (className) node.className = className;
    return node;
  }

  function button(title, click, disabled = false) {
    const node = make("button", title, "secondary");
    node.type = "button";
    node.disabled = disabled;
    node.addEventListener("click", click);
    return node;
  }

  function field(title, control) {
    const node = make("label", title);
    node.append(control);
    return node;
  }

  function selectField(title, options, value, change) {
    const node = make("select");
    for (const [key, text] of Object.entries(options)) node.add(new Option(text, key));
    node.value = value;
    node.addEventListener("change", () => change(node.value));
    return field(title, node);
  }

  function numeric(title, value, min, max, change) {
    const node = make("input");
    Object.assign(node, {type: "number", value, min, max, step: "any", required: true});
    node.addEventListener("change", () => {
      if (node.validity.valid) change(node.valueAsNumber);
    });
    return field(title, node);
  }

  function defaults(key) {
    const plan = structuredClone(item.video_editor.plans[key]);
    return hasTanker() || lab !== "6" ? plan : plan.filter(step => step.action.follow !== "tanker");
  }

  function draftKey(key) {
    return key.startsWith("6") && !hasTanker() ? key + "-no-tanker" : key;
  }

  function loadDraft(key) {
    if (!drafts.has(key)) {
      try {
        const saved = JSON.parse(sessionStorage.getItem("anylab-video-plan-" + key));
        if (Array.isArray(saved) && saved.length) drafts.set(key, saved);
      } catch {}
    }
    return drafts.get(key);
  }

  function planFor(key) {
    return loadDraft(draftKey(key)) ?? defaults(key);
  }

  function save(key, plan) {
    const name = draftKey(key);
    drafts.set(name, plan);
    try { sessionStorage.setItem("anylab-video-plan-" + name, JSON.stringify(plan)); } catch {}
  }

  function update(plan, rerender = true) {
    save(part, plan);
    if (rerender) render();
    else header(plan);
  }

  function header(plan) {
    const seconds = plan.reduce((sum, step) => sum + step.duration, 0);
    pick("#video-duration").textContent = seconds.toLocaleString("ru") + " с";
    const customized = drafts.has(draftKey(part));
    pick("#video-mode").textContent = customized
      ? "Свой сценарий. Триггер срабатывает один раз за этап, если событие произойдёт в пределах его длительности."
      : "Базовый сценарий. Редактирование включает заданный порядок, длительность и действия камеры.";
    pick("#reset-video-plan").disabled = !customized;
  }

  function reconcile(plan) {
    let tab = "2d";
    function clean(action, prior) {
      const view = action.tab === "keep" ? prior : action.tab;
      if (view === "logic" || hiddenTarget(action.follow)) delete action.follow;
      if (view === "logic" || action.position?.length !== (view === "3d" ? 3 : 2)) delete action.position;
      if (view === "logic" || action.rotation?.length !== (view === "3d" ? 2 : 1)) delete action.rotation;
      return view;
    }
    for (const step of plan) {
      tab = clean(step.action, tab);
      step.triggers = step.triggers.filter(trigger => !hiddenEvents(trigger.event));
      for (const trigger of step.triggers) clean(trigger.action, tab);
    }
  }

  function actionFields(action, prior, plan) {
    const view = action.tab === "keep" ? prior : action.tab;
    const three = view === "3d";
    const camera = make("div", "", "video-camera");
    const fields = make("div", "", "fields");
    camera.append(fields);
    fields.append(selectField("Вкладка", item.video_editor.tabs, action.tab, value => {
      action.tab = value;
      reconcile(plan);
      update(plan);
    }));
    if (view === "logic") return camera;
    const targets = Object.fromEntries(Object.entries(item.video_editor.targets).filter(([key]) => !hiddenTarget(key)));
    fields.append(selectField("Сопровождение", {"": "Без сопровождения", ...targets}, action.follow ?? "", value => {
      action.follow = value;
      update(plan);
    }));
    fields.append(selectField("Переход камеры", {"0": "Мгновенный", "1": "Плавный"},
      action.transition > 0 ? "1" : "0", value => {
        action.transition = value === "1" ? 2 : 0;
        update(plan);
      }));
    if (action.transition > 0) {
      fields.append(numeric("Длительность перехода, с", action.transition, .1, 30, value => {
        action.transition = value;
        update(plan, false);
      }));
    }
    for (const [key, title, axes, max] of [
      ["position", action.follow ? "Смещение от объекта" : "Переместить камеру", three ? ["X","Y","Z"] : ["X","Y"], 100000],
      ["rotation", "Повернуть камеру", three ? ["Наклон, °","Азимут, °"] : ["Угол, °"], 360],
    ]) {
      const block = make("div", "", "video-coordinate");
      const toggle = make("input");
      toggle.type = "checkbox";
      toggle.checked = !!action[key];
      toggle.addEventListener("change", () => {
        if (toggle.checked) action[key] = axes.map(() => 0);
        else delete action[key];
        update(plan);
      });
      const label = make("label");
      label.append(toggle, document.createTextNode(title));
      block.append(label);
      if (action[key]) {
        const coords = make("div", "", "fields");
        axes.forEach((axis, i) => coords.append(numeric(axis, action[key][i], -max, max, value => {
          action[key][i] = value;
          update(plan, false);
        })));
        block.append(coords);
      }
      camera.append(block);
    }
    return camera;
  }

  function render() {
    if (!item?.video_editor) return;
    const plan = planFor(part);
    header(plan);
    pick("#add-video-stage").disabled = plan.length === 30;
    pick("#video-parts").replaceChildren(...Object.keys(item.video_editor.plans).map(key => {
      const node = button(key, () => { part = key; expanded = -1; render(); });
      node.setAttribute("aria-current", String(key === part));
      return node;
    }));
    let tab = "2d";
    pick("#video-stages").replaceChildren(...plan.map((step, index) => {
      const prior = tab;
      if (step.action.tab !== "keep") tab = step.action.tab;
      const activeTab = tab;
      const card = make("details", "", "video-stage");
      card.open = index === expanded;
      const summary = make("summary");
      const caption = make("strong", (index + 1) + ". " + step.title);
      const info = make("span", `${item.video_editor.tabs[tab]} · ${step.duration} с`, "quiet");
      summary.append(caption, info);
      card.append(summary);
      card.addEventListener("toggle", () => {
        if (card.open) {
          expanded = index;
          for (const other of pick("#video-stages").querySelectorAll("details[open]")) {
            if (other !== card) other.open = false;
          }
        } else if (expanded === index) expanded = -1;
      });
      const body = make("div", "", "video-stage-body");
      const controls = make("div", "", "actions video-actions");
      const move = delta => {
        [plan[index], plan[index + delta]] = [plan[index + delta], plan[index]];
        expanded = index + delta;
        reconcile(plan);
        update(plan);
      };
      controls.append(button("Выше", () => move(-1), index === 0),
        button("Ниже", () => move(1), index === plan.length - 1),
        button("Удалить этап", () => {
          plan.splice(index, 1);
          expanded = Math.min(index, plan.length - 1);
          reconcile(plan);
          update(plan);
        }, plan.length === 1));
      const fields = make("div", "", "fields");
      const title = make("input");
      Object.assign(title, {value: step.title, maxLength: 64, required: true});
      title.addEventListener("change", () => {
        step.title = title.value;
        caption.textContent = (index + 1) + ". " + step.title;
        update(plan, false);
      });
      fields.append(field("Название этапа", title),
        numeric("Длительность этапа, с", step.duration, .5, 180, value => {
          step.duration = value;
          info.textContent = `${item.video_editor.tabs[activeTab]} · ${value} с`;
          update(plan, false);
        }));
      body.append(fields, actionFields(step.action, prior, plan));
      const events = Object.fromEntries(Object.entries(item.video_editor.events).filter(([key]) => !hiddenEvents(key)));
      for (const [cueIndex, trigger] of step.triggers.entries()) {
        const box = make("fieldset", "", "video-trigger");
        box.append(make("legend", "Триггер " + (cueIndex + 1)),
          selectField("При событии", events, trigger.event, event => { trigger.event = event; update(plan, false); }),
          numeric("Задержка после события, с", trigger.delay ?? 0, 0, 30, value => {
            trigger.delay = value;
            update(plan, false);
          }),
          actionFields(trigger.action, activeTab, plan),
          button("Удалить триггер", () => { step.triggers.splice(cueIndex, 1); update(plan); }));
        body.append(box);
      }
      body.append(button("Добавить триггер", () => {
        step.triggers.push({event: Object.keys(events)[0], action: {tab: "keep"}});
        update(plan);
      }, step.triggers.length === 8), controls);
      card.append(body);
      return card;
    }));
  }

  composition.addEventListener("change", () => {
    const preset = item.compositions[composition.value];
    if (!preset) return;
    const form = pick("#config");
    for (const choice of form.querySelectorAll('[name="template"],[name="addons"]')) {
      choice.checked = choice.name === "template" ? preset.template === choice.value : preset.addons.includes(choice.value);
      if (choice.name === "addons") choice.dispatchEvent(new Event("change"));
    }
    for (const key of ["component", "layout", "sign"]) {
      if (form.elements[key]) form.elements[key].value = preset[key] ?? "";
    }
    for (const color of form.querySelectorAll('input[type="color"][name^="color-"]')) {
      const value = preset.colors?.[color.name.slice(6)];
      color.value = value ?? color.defaultValue;
      if (value) color.dataset.changed = "true";
      else delete color.dataset.changed;
    }
  });
  function syncFuelOptions() {
    tanker.disabled = !tanks.checked;
    tanker.checked = tanks.checked && tankerPreference;
    pick("#tanker-requirement").hidden = lab !== "6" || tanks.checked;
  }

  function updateFuelOptions() {
    syncFuelOptions();
    if (!hasTanker()) for (const key of Object.keys(item.video_editor.plans)) {
      const original = loadDraft(key);
      if (original && !loadDraft(draftKey(key))) {
        const plan = structuredClone(original.filter(step => step.action.follow !== "tanker"));
        if (!plan.length) continue;
        const previous = part;
        part = key;
        reconcile(plan);
        save(key, plan);
        part = previous;
      }
    }
    render();
  }
  for (const [input,key] of [[tanks,"anylab-tanks"],[tanker,"anylab-tanker"]]) input.addEventListener("change", () => {
    if (input === tanker) tankerPreference = tanker.checked;
    try { sessionStorage.setItem(key,input.checked ? "on" : "off"); } catch {}
    updateFuelOptions();
  });
  pick("#add-video-stage").addEventListener("click", () => {
    const plan = planFor(part);
    expanded = plan.length;
    plan.push({title: "Новый этап", duration: 6, action: {tab: "keep"}, triggers: []});
    update(plan);
  });
  pick("#randomize-video").addEventListener("click", () => {
    const full=pick("#randomize-video-full").checked;
    const jitter=(value,spread) => Math.round((value+(Math.random()*2-1)*spread)*10)/10;
    const pickOne=items=>items[Math.floor(Math.random()*items.length)];
    const centers={"4.1":[2010,1115],"4.2":[2040,710],"5.1":[275,185],"5.2":[650,410],"6.1":[625,405],"6.2":[625,405]};
    const round=(value,min,max)=>Math.min(max,Math.max(min,value));
    for (const key of Object.keys(item.video_editor.plans)) {
      const base=defaults(key);
      let plan=structuredClone(full ? base : planFor(key));
      if (full && lab !== "6") {
        const shots=plan.slice(2,-1);
        for (let i=shots.length-1;i>0;i--) {
          const j=Math.floor(Math.random()*(i+1));
          [shots[i],shots[j]]=[shots[j],shots[i]];
        }
        plan=[...plan.slice(0,2),...shots,plan.at(-1)];
      }
      let view="2d";
      let last3d=base.find(s=>s.action.tab==="3d" && s.action.position)?.action.position;
      function camera(action, prior, duration, isOverview=false) {
        const tab=action.tab==="keep" ? prior : action.tab;
        if (tab==="logic" || isOverview) return tab;
        const three=tab==="3d";
        const anchor=action.position ?? (action.follow
          ? (three ? [64,76,40] : [0,0]) : three ? last3d : centers[key]);
        if (anchor) action.position=anchor.map((value,i)=>round(
          jitter(value,i===2 ? (action.follow ? 3 : 8) : action.follow ? 8 : 24),-100000,100000));
        if (three && !action.follow && anchor) last3d=anchor;
        action.transition=round(jitter(action.transition ?? 1.1,.7),.2,Math.min(3,duration*.55));
        if (action.rotation && full) action.rotation=action.rotation.map(value=>round(jitter(value,3),-360,360));
        return tab;
      }
      for (const [i,step] of plan.entries()) {
        step.duration=round(jitter(step.duration,Math.min(7,step.duration*.28)),.5,180);
        view=camera(step.action,view,step.duration,i===0 && step.action.tab==="2d" && !step.action.follow);
        if (full && lab!=="6" && view==="3d" && i===2) {
          const follow=pickOne(Object.keys(item.video_editor.targets).filter(target=>target!=="manual"));
          step.triggers.push({event:lab==="5" && follow==="part" ? "part" : lab==="5" && follow==="fragile" ? "fragile" : "arrival",
            action:{tab:"3d",follow,transition:1.2}});
        }
        if (full && lab==="6" && step.action.follow==="hero") {
          const offset=pickOne([[56,79,34],[67,72,37],[59,86,32]]);
          step.triggers.unshift({event:"enter_canopy",action:{tab:"3d",follow:"hero",position:offset,transition:1.2}});
        }
        if (full && lab==="6" && step.action.follow==="background") {
          step.action.position=pickOne([[70,84,38],[76,68,42],[61,83,36]]);
        }
        for (const cue of step.triggers) {
          cue.delay=round(jitter(.55,.55),0,Math.min(1.1,step.duration*.25));
          camera(cue.action,view,step.duration);
        }
      }
      const total=plan.reduce((sum,step)=>sum+step.duration,0);
      if(total>900) for(const step of plan) step.duration=Math.max(.5,Math.floor(step.duration*899/total*10)/10);
      save(key,plan);
    }
    expanded=-1;
    render();
  });
  pick("#reset-video-plan").addEventListener("click", () => {
    const name = draftKey(part);
    drafts.delete(name);
    try { sessionStorage.removeItem("anylab-video-plan-" + name); } catch {}
    expanded = -1;
    render();
  });
  return {
    select(next, key) {
      item = next;
      lab = key;
      const tab = pick('[data-settings="video"]');
      if (!item.video_editor && tab.getAttribute("aria-current") === "true") {
        pick('[data-settings="scene"]').click();
      }
      tab.hidden = !item.video_editor;
      pick("#tanks-option").hidden = lab !== "6";
      pick("#tanker-option").hidden = lab !== "6";
      syncFuelOptions();
      pick("#composition-option").hidden = !item.compositions;
      composition.replaceChildren(new Option("Свои настройки", ""), ...Object.entries(item.compositions ?? {})
        .map(([id, preset]) => new Option(preset.label, id)));
      if (item.video_editor) {
        part = Object.keys(item.video_editor.plans)[0];
        expanded = -1;
        render();
      }
    },
    config() {
      if (!item.video_editor) return {};
      const plans = Object.keys(item.video_editor.plans)
        .map(key => [key, loadDraft(draftKey(key))]).filter(([, plan]) => !!plan);
      return {
        ...(lab === "6" ? {tanks: tanks.checked, tanker: hasTanker()} : {}),
        ...(composition.value ? {composition: composition.value} : {}),
        video_plans: Object.fromEntries(plans),
      };
    },
  };
})();
