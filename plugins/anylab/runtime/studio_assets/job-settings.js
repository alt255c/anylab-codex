"use strict";

window.jobSettings = (() => {
  const panel = document.querySelector("#job-settings");
  const details = document.querySelector("#job-settings-details");
  const content = document.querySelector("#job-settings-content");
  const modes = {full: "Полный комплект", prepare: "Подготовка моделей", preview: "3D-предпросмотр",
    cashier_preview: "Предпросмотр касс 6.2"};
  const languages = {ru:"Русский",en:"English",ja:"日本語"};
  const choiceLabels = {metro_station: "Станция метро", mall: "Торговый центр (4.2)", layout: "Трасса конвейера",
    component: "Деталь"};
  const colorLabels = {metro_walls: "Стены метро", metro_accent: "Пути и акценты метро",
    mall_floor: "Пол ТЦ", mall_facade: "Фасад ТЦ", ordinary: "Обычная коробка", fragile: "Хрупкая коробка",
    manual: "Ручная коробка", sheet: "Лист", tape: "Лента", rollers: "Ролики",
    station_roof: "Крыша", station_walls: "Стены", station_trim: "Стойки и окантовка"};
  const number = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 6});
  let fingerprint;

  function element(tag, text) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function color(value, label = value) {
    const swatch = document.createDocumentFragment();
    if (/^#[0-9a-f]{6}$/i.test(value)) {
      const chip = element("span");
      chip.className = "setting-color";
      chip.style.backgroundColor = value;
      chip.setAttribute("aria-hidden", "true");
      swatch.append(chip);
    }
    swatch.append(document.createTextNode(label));
    return swatch;
  }

  function section(title, rows) {
    if (!rows.length) return;
    const group = element("div");
    const list = element("dl");
    list.className = "saved-settings";
    for (const [label, value] of rows) {
      const cell = element("dd");
      cell.append(value);
      list.append(element("dt", label), cell);
    }
    group.append(element("h3", title), list);
    content.append(group);
  }

  function addonRows(config, course) {
    const enabled = config.addons ?? [];
    const groups = Object.entries(course.addon_groups ?? {});
    const known = new Set(groups.flatMap(([, keys]) => keys));
    groups.push(["Другие дополнения", enabled.filter(key => !known.has(key))]);
    return groups.flatMap(([title, keys]) => {
      const list = element("ul");
      for (const key of keys.filter(key => enabled.includes(key))) {
        const row = element("li", course.addons?.[key] ?? key);
        const picked = config.addon_options?.[key] ?? {};
        const values = element("ul");
        for (const [id, value] of Object.entries(picked)) {
          const spec = course.addon_fields?.[key]?.[id];
          const option = element("li", (spec?.label ?? id) + " – ");
          option.append(spec?.type === "color" ? color(value) : String(value || "По умолчанию"));
          values.append(option);
        }
        if (values.children.length) row.append(values);
        list.append(row);
      }
      return list.children.length ? [[title, list]] : [];
    });
  }

  function describeAction(action, video) {
    const parts = [video.tabs?.[action.tab] ?? action.tab ?? "Текущая вкладка"];
    if (action.follow) parts.push("Сопровождение – " + (video.targets?.[action.follow] ?? action.follow));
    if (action.position) parts.push((action.follow ? "Смещение" : "Координаты") +
      " – " + action.position.map(value => number.format(value)).join(" / "));
    if (action.rotation) parts.push("Поворот – " + action.rotation.map(value => number.format(value) + "°").join(" / "));
    if (action.follow || action.position || action.rotation || action.transition) {
      parts.push(action.transition ? "Переход – " + number.format(action.transition) + " с" : "Мгновенный переход");
    }
    return parts.join(" · ");
  }

  function route(plan, video) {
    if (!plan?.length) return "Базовый сценарий";
    const card = element("details");
    card.className = "saved-route";
    card.append(element("summary", "Свой сценарий · этапов: " + plan.length));
    const list = element("ol");
    for (const step of plan) {
      const item = element("li");
      item.append(element("strong", step.title + " · " + number.format(step.duration) + " с"),
        element("div", describeAction(step.action,video)));
      if (step.triggers?.length) {
        const cues = element("ul");
        for (const cue of step.triggers) {
          cues.append(element("li", (video.events?.[cue.event] ?? cue.event) +
            (cue.delay ? " · через " + number.format(cue.delay) + " с" : "") + " → " + describeAction(cue.action,video)));
        }
        item.append(cues);
      }
      list.append(item);
    }
    card.append(list);
    return card;
  }

  function render(status, catalog, codex) {
    const c = status.config;
    const key = JSON.stringify([status.id, status.mode, status.native_approval, status.has_report_photo, c]);
    if (fingerprint === key) return;
    fingerprint = key;
    content.replaceChildren();
    const course = catalog[c.lab] ?? {};
    const early = Number(c.lab) <= 3;
    section("Задание", [
      ["Лабораторная", "ЛР" + c.lab + (course.title ? " · " + course.title : "")],
      ["Режим сборки", modes[status.mode] ?? status.mode ?? "Режим не сохранён"],
      ...(c.variant ? [["Вариант", c.variant]] : []),
      ["Язык подписей ALP",languages[c.model_language ?? "ru"]],
      ["Язык отчёта",languages[c.report_language ?? "ru"]],
    ]);
    if (!early) {
      const scene = [
        ...(c.composition ? [["Компоновка", course.compositions?.[c.composition]?.label ?? c.composition]] : []),
        ...(c.template ? [["Оформление", course.templates?.[c.template] ?? c.template]] : []),
      ];
      for (const [id, label] of Object.entries(choiceLabels)) {
        if (c[id]) scene.push([label, course.choices?.[id]?.[c[id]] ?? c[id]]);
      }
      if (c.station) scene.push(["Текст станции", c.station]);
      if (c.sign) scene.push(["Текст вывески", c.sign]);
      if (String(c.lab) === "6") {
        scene.push(["Резервуары", c.tanks === false ? "Отключены · прямая подача" : "Включены"]);
        scene.push(["Бензовоз", c.tanker === false ? "Отключён" : "Включён"]);
      }
      for (const [id, value] of Object.entries(c.colors ?? {})) scene.push([colorLabels[id] ?? id, color(value)]);
      for (const [fuel, id] of Object.entries(c.car_colors ?? {})) {
        const label = course.car_colors?.fuels?.[fuel]?.[0] ?? fuel;
        const option = course.car_colors?.palette?.[id];
        scene.push(["Цвет машин · " + label, color(option?.hex ?? "", option?.label ?? id)]);
      }
      section("Сцена", scene);
      const addons = addonRows(c, course);
      section("Дополнения", addons.length ? addons : [["Выбрано", "Без дополнений"]]);
      const video = course.video_editor ?? {};
      const rows = [];
      if (Object.hasOwn(c, "hold") && String(c.lab) !== "6") rows.push(["Выдержка камеры", c.hold ? c.hold + " с" : "По сценарию"]);
      for (const part of course.tasks ?? Object.keys(c.video_plans ?? {})) {
        rows.push(["Задание " + part, route(c.video_plans?.[part],video)]);
      }
      section("Запись видео", rows);
    }
    section("Симуляция и отчёт", [
      ["Скорость демонстрации", c.speed ? number.format(c.speed) + "×" : "По сценарию"],
      ["Студент", c.student ?? "—"],
      ["Группа", c.group ?? "—"],
      ["Преподаватель", c.teacher || "Не указан"],
      ...(c.seed == null ? [] : [["Зерно оформления", String(c.seed)]]),
      ["Фото для отчёта", status.has_report_photo ? c.photo_name || "Добавлено" : "Без фото"],
      ...(c.notes ? [["Примечания к отчёту", c.notes]] : []),
    ]);
    const model = c.codex?.model;
    section("Codex и запуск AnyLogic", [
      ["Модель CLI", model ? codex?.models?.[model]?.title ?? model : "Из настроек Codex CLI"],
      ...(c.codex?.effort ? [["Усилие рассуждения", codex?.efforts?.[c.codex.effort] ?? c.codex.effort]] : []),
      ["Режим CLI", c.codex?.fast ? "С ускорением" : model ? "Обычный" : "Из настроек Codex CLI"],
      ["Разрешение запуска", status.native_approval === true ? "Разрешён" :
        status.native_approval === false ? "Галочка снята" : "Не сохранено"],
      ...(c.idea ? [["Пожелания к модели", c.idea]] : []),
    ]);
    panel.hidden = false;
  }

  return {
    render,
    clear() {
      fingerprint = undefined;
      details.open = true;
      content.replaceChildren();
      panel.hidden = true;
    },
  };
})();
