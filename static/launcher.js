(() => {
  const I18N = {
    ru: {
      nav_home: "Обзор",
      brand_sub: "Менеджер движков",
      local_mode_title: "Local Mode",
      local_mode_desc: "Все данные остаются на вашем ПК",
      local_status_line: "Local Mode · Все данные и модели хранятся только на вашем ПК",
      nav_search: "Модели",
      nav_engines: "Движки",
      nav_settings: "Настройки",
      telemetry_title: "Нагрузка системы · live",
      see_engines: "К движкам",
      dial_title: "Режим GPU",
      dial_desc_auto: "Автовыбор: RTX CUDA / AMD Vulkan / CPU",
      dial_desc_cuda: "Принудительно NVIDIA RTX (CUDA 12.4)",
      dial_desc_vulkan: "Принудительно AMD / Intel (Vulkan)",
      dial_desc_cpu: "Только процессор (без GPU)",
      tiles_title: "Быстрые движки",
      short_tagger: "Тэггер",
      short_images: "Картинки",
      launch_card_title: "Открыть студию",
      launch_card_desc: "Запустить FastAPI и открыть ролевой чат.",
      open_studio: "Открыть студию",
      auto_install: "Авто-установка",
      auto_installing: "Установка...",
      hero_ready: "KoboldRP готова",
      hero_running: "Движки активны",
      hero_summary_idle: "Настроено компонентов: {count} · Порт {port}",
      hero_summary_active: "Работает {running} из {total} движков · Порт {port}",
      search_header: "Каталог GGUF-моделей",
      search_hw_tpl: "{hw} · оптимально до {max}",
      preset_fit: "✨ Под мой ПК",
      preset_rp: "🎭 Ролевые (RP)",
      preset_tagger: "🏷 Тэггер (Image/Prompt)",
      preset_ru: "🇷🇺 Русский RP",
      search_button: "Искать",
      filter_size: "Размер:",
      size_any: "Любой",
      search_language: "Язык:",
      lang_any: "Все",
      search_sort: "Сортировка:",
      sort_downloads: "Скачивания",
      sort_likes: "Лайки",
      results_header: "Найденные репозитории",
      search_idle: "Выберите пресет или введите запрос",
      searching: "Поиск на Hugging Face...",
      search_found: "Найдено: {count}",
      search_none: "Ничего не найдено",
      files_header: "Файлы GGUF",
      files_select_repo: "Кликните модель слева, чтобы выбрать квантизацию",
      files_loading: "Загрузка GGUF-файлов...",
      files_none: "GGUF-файлы в репозитории не найдены",
      target_engine: "Назначение при установке:",
      role_rp: "RP Чат (KoboldCpp)",
      role_tagger: "Тэггер промптов",
      browse: "Обзор",
      auto_assign_toggle: "Автоматически подключить к движку после загрузки",
      download_btn: "Скачать",
      recommended: "Рекомендуем",
      fit_great: "Отлично для ПК",
      fit_tight: "На пределе VRAM",
      fit_heavy: "Тяжело для ПК",
      engines_header: "Управление движками",
      engines_subtitle: "Запуск, остановка и журнал локальных сервисов",
      start_all: "Запустить все",
      stop_all: "Остановить все",
      logs_header: "Журнал событий",
      clear_log: "Очистить",
      settings_header: "Настройки студии",
      settings_subtitle: "Пути к движкам, модели, порты и поведение лаунчера",
      save_settings: "Сохранить настройки",
      paths_header: "Движки и выбранные модели",
      path_koboldcpp_exe: "RP Чат — движок KoboldCpp (.exe)",
      path_rp_model: "Модель для RP чата (.gguf)",
      path_llama_exe: "Тэггер промптов — сервер llama.cpp (.exe)",
      path_tagger_model: "Модель тэггера / анализатора сцен (.gguf)",
      tagger_hint: "Подойдёт любая компактная GGUF-модель для авто-тегов (BooruNL 0.8B, Qwen-GGUF и др.)",
      path_comfyui_path: "Генератор картинок — ComfyUI (main.py или .bat)",
      ports_header: "Порты локальных сервисов",
      port_tagger: "Тэггер (llama-server)",
      port_studio: "Веб-студия (FastAPI)",
      settings_note: "Изменения портов и путей применяются при следующем запуске движков.",
      behavior_header: "Оборудование и поведение",
      gpu_backend_label: "GPU-бэкенд",
      minimize_to_tray: "Сворачивать в трей при закрытии",
      stop_engines_on_studio_close: "Останавливать движки при закрытии студии",
      status_running: "Работает",
      status_stopped: "Остановлен",
      btn_start: "Запустить",
      btn_stop: "Остановить",
      path_ok: "Найден",
      path_empty: "Не указан",
      path_missing: "Файл не найден",
      eng_kobold_title: "RP Чат (KoboldCpp)",
      eng_kobold_desc: "Основной локальный движок диалогов и ролевой игры",
      eng_tagger_title: "Тэггер промптов (llama-server)",
      eng_tagger_desc: "Лёгкая модель для преобразования сцены в теги изображения",
      eng_comfy_title: "Генератор картинок (ComfyUI)",
      eng_comfy_desc: "Локальный пайплайн рендера сцен и портретов персонажей",
      eng_fastapi_title: "Веб-студия (FastAPI)",
      eng_fastapi_desc: "Локальный сервер чата, памяти и веб-интерфейса",
    },
    en: {
      nav_home: "Overview",
      brand_sub: "Engine Manager",
      local_mode_title: "Local Mode",
      local_mode_desc: "All data stays on your PC",
      local_status_line: "Local Mode · All data and models stay on your PC",
      nav_search: "Models",
      nav_engines: "Engines",
      nav_settings: "Settings",
      telemetry_title: "System load · live",
      see_engines: "See engines",
      dial_title: "GPU mode",
      dial_desc_auto: "Auto-detects RTX CUDA / AMD Vulkan / CPU",
      dial_desc_cuda: "Forced NVIDIA RTX (CUDA 12.4)",
      dial_desc_vulkan: "Forced AMD / Intel (Vulkan)",
      dial_desc_cpu: "CPU-only inference",
      tiles_title: "Quick engines",
      short_tagger: "Tagger",
      short_images: "Images",
      launch_card_title: "Open Studio",
      launch_card_desc: "Start FastAPI server & open the chat interface.",
      open_studio: "Open Studio",
      auto_install: "Auto-install",
      auto_installing: "Installing...",
      hero_ready: "KoboldRP Ready",
      hero_running: "Engines Active",
      hero_summary_idle: "{count} components configured · Port {port}",
      hero_summary_active: "{running} of {total} engines running · Port {port}",
      search_header: "GGUF Model Catalog",
      search_hw_tpl: "{hw} · sweet-spot up to {max}",
      preset_fit: "✨ Fit my PC",
      preset_rp: "🎭 Roleplay (RP)",
      preset_tagger: "🏷 Prompt Tagger",
      preset_ru: "🇷🇺 Russian / Multi RP",
      search_button: "Search",
      filter_size: "Size:",
      size_any: "Any",
      search_language: "Language:",
      lang_any: "All",
      search_sort: "Sort:",
      sort_downloads: "Downloads",
      sort_likes: "Likes",
      results_header: "Repositories",
      search_idle: "Pick a preset or type a query",
      searching: "Searching Hugging Face...",
      search_found: "Found {count}",
      search_none: "No matching models",
      files_header: "GGUF Files",
      files_select_repo: "Click a model on the left to browse quantizations",
      files_loading: "Loading GGUF files...",
      files_none: "No .gguf files found",
      target_engine: "Assign after download:",
      role_rp: "RP Chat (KoboldCpp)",
      role_tagger: "Prompt Tagger",
      browse: "Browse",
      auto_assign_toggle: "Automatically assign model to engine after download",
      download_btn: "Download",
      recommended: "Recommended",
      fit_great: "Great fit",
      fit_tight: "Tight VRAM",
      fit_heavy: "Heavy for PC",
      engines_header: "Engine Control",
      engines_subtitle: "Start, stop, and inspect local inference services",
      start_all: "Start All",
      stop_all: "Stop All",
      logs_header: "Event Log",
      clear_log: "Clear",
      settings_header: "Studio Settings",
      settings_subtitle: "Engine paths, models, ports, and launcher behavior",
      save_settings: "Save Settings",
      paths_header: "Engines & Selected Models",
      path_koboldcpp_exe: "RP Chat — KoboldCpp executable (.exe)",
      path_rp_model: "RP Chat Model (.gguf)",
      path_llama_exe: "Prompt Tagger — llama.cpp server (.exe)",
      path_tagger_model: "Prompt Tagger / Scene Analyzer Model (.gguf)",
      tagger_hint: "Any compact GGUF tagger/prompt model works here (e.g. BooruNL 0.8B, Qwen-GGUF, etc.)",
      path_comfyui_path: "Image Generator — ComfyUI (main.py or .bat)",
      ports_header: "Local Service Ports",
      port_tagger: "Tagger (llama-server)",
      port_studio: "Web Studio (FastAPI)",
      settings_note: "Port and path changes apply the next time each engine starts.",
      behavior_header: "Hardware & Behavior",
      gpu_backend_label: "GPU backend",
      minimize_to_tray: "Minimize to tray when closing",
      stop_engines_on_studio_close: "Stop launcher engines when Studio closes",
      status_running: "Running",
      status_stopped: "Stopped",
      btn_start: "Start",
      btn_stop: "Stop",
      path_ok: "Ready",
      path_empty: "Not set",
      path_missing: "Missing",
      eng_kobold_title: "RP Chat (KoboldCpp)",
      eng_kobold_desc: "Primary local roleplay & dialogue LLM engine",
      eng_tagger_title: "Prompt Tagger (llama-server)",
      eng_tagger_desc: "Compact model translating narrative scenes into image tags",
      eng_comfy_title: "Image Generator (ComfyUI)",
      eng_comfy_desc: "Local image pipeline for scenes and character portraits",
      eng_fastapi_title: "Web Studio (FastAPI)",
      eng_fastapi_desc: "Local web server for chat, memory, and UI",
    },
  };

  let appState = null;
  let lang = "ru";
  let activePage = "home";
  let settingsDirty = false;
  let lastToastId = 0;
  let animPhase = 0;
  let localLogClearedAt = 0;

  let searchFilters = {
    range: "",
    language: "any",
    sort: "downloads",
    preset: "",
  };
  let selectedRepo = "";
  let downloadTargetKey = "rp_model";
  let folderInitialized = false;

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function t(key, vars = {}) {
    const table = I18N[lang] || I18N.ru;
    let out = table[key] ?? I18N.ru[key] ?? key;
    for (const [k, v] of Object.entries(vars)) {
      out = out.replaceAll(`{${k}}`, String(v));
    }
    return out;
  }

  function showToast(text, kind = "info") {
    if (!text) return;
    const host = $("#toast-host");
    const el = document.createElement("div");
    el.className = `toast ${kind === "error" ? "error" : ""}`;
    el.textContent = text;
    host.appendChild(el);
    setTimeout(() => {
      el.style.transition = "opacity 240ms ease, transform 240ms ease";
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      setTimeout(() => el.remove(), 260);
    }, 3400);
  }

  async function apiGet(url) {
    const res = await fetch(url, { cache: "no-store" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function apiPost(url, body = {}) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  // ==================== NAVIGATION & CROSS-DISSOLVE ====================
  function selectPage(pageKey) {
    activePage = pageKey;
    const btns = $$(".nav-btn");
    let activeIdx = 0;
    btns.forEach((btn, idx) => {
      const match = btn.dataset.page === pageKey;
      btn.classList.toggle("is-active", match);
      if (match) activeIdx = idx;
    });
    const indicator = $("#nav-indicator");
    if (indicator) {
      indicator.style.transform = `translateY(${activeIdx * 50}px)`;
    }
    $$(".page-view").forEach((view) => {
      view.classList.toggle("is-active", view.dataset.page === pageKey);
    });
  }

  function applyI18n() {
    $$("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key) el.textContent = t(key);
    });
    $("#lang-toggle-btn").textContent = lang.toUpperCase();
    if (appState) renderState(appState, { forceSettings: false });
  }

  // ==================== CANVASES (RADAR / DIAL / SPARKLINE) ====================
  function drawRadar() {
    const canvas = $("#radar-canvas");
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 40 || rect.height < 40) return;
    const dpr = window.devicePixelRatio || 1;
    const w = Math.floor(rect.width * dpr);
    const h = Math.floor(rect.height * dpr);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    const ctx = canvas.getContext("2d");
    ctx.save();
    ctx.scale(dpr, dpr);
    const cw = rect.width;
    const ch = rect.height;
    ctx.clearRect(0, 0, cw, ch);

    const cx = cw * 0.5;
    const cy = ch * 0.54;
    const maxRx = Math.min(cw * 0.44, 320);
    const maxRy = Math.min(ch * 0.41, 132);

    // Radial spokes
    ctx.strokeStyle = "rgba(38, 120, 82, 0.28)";
    ctx.lineWidth = 1;
    for (let i = 0; i < 16; i++) {
      const a = (i / 16) * Math.PI * 2;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(cx + Math.cos(a) * maxRx, cy + Math.sin(a) * maxRy);
      ctx.stroke();
    }

    // Concentric perspective rings
    [0.24, 0.44, 0.66, 0.88, 1.04].forEach((scale, idx) => {
      ctx.strokeStyle =
        idx % 2 === 0 ? "rgba(52, 211, 153, 0.25)" : "rgba(30, 84, 58, 0.42)";
      ctx.beginPath();
      ctx.ellipse(cx, cy, maxRx * scale, maxRy * scale, 0, 0, Math.PI * 2);
      ctx.stroke();
    });

    // Sweeping radar beam
    const sweepStart = (animPhase * 0.9) % (Math.PI * 2);
    const grad = ctx.createRadialGradient(cx, cy, 10, cx, cy, maxRx * 0.85);
    grad.addColorStop(0, "rgba(74, 222, 128, 0.22)");
    grad.addColorStop(1, "rgba(74, 222, 128, 0)");
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.ellipse(cx, cy, maxRx * 0.88, maxRy * 0.88, 0, sweepStart, sweepStart + 0.72);
    ctx.closePath();
    ctx.fill();

    // Central pulsing orb
    const pulse = 1 + 0.08 * Math.sin(animPhase * 2.1);
    const glow = ctx.createRadialGradient(cx, cy, 2, cx, cy, 38 * pulse);
    glow.addColorStop(0, "#a7f3d0");
    glow.addColorStop(0.35, "rgba(52, 211, 153, 0.65)");
    glow.addColorStop(1, "rgba(52, 211, 153, 0)");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(cx, cy, 38 * pulse, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = "#4ade80";
    ctx.beginPath();
    ctx.arc(cx, cy, 12 * pulse, 0, Math.PI * 2);
    ctx.fill();

    // 4 Beacons
    const engState = appState?.engines || {};
    const ports = appState?.ports || {};
    const nodes = [
      ["koboldcpp", "KoboldCpp", -0.34, -0.25],
      ["llama_server", t("short_tagger"), 0.34, -0.25],
      ["comfyui", "ComfyUI", -0.32, 0.27],
      ["fastapi", "Studio", 0.32, 0.27],
    ];

    nodes.forEach(([key, label, dx, dy], idx) => {
      const nx = cx + cw * dx;
      const ny = cy + ch * dy;
      const running = Boolean(engState[key]);

      ctx.strokeStyle = running ? "rgba(74, 222, 128, 0.58)" : "rgba(42, 92, 68, 0.35)";
      ctx.lineWidth = running ? 1.8 : 1;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(nx, ny);
      ctx.stroke();

      if (running) {
        const pos = ((animPhase * 0.45) + idx * 0.25) % 1;
        const px = nx + (cx - nx) * pos;
        const py = ny + (cy - ny) * pos;
        ctx.fillStyle = "#a7f3d0";
        ctx.beginPath();
        ctx.arc(px, py, 3.2, 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.fillStyle = running ? "#4ade80" : "#1e3d2f";
      ctx.strokeStyle = running ? "#d1fae5" : "#2f5f49";
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(nx, ny - 10);
      ctx.lineTo(nx + 8, ny);
      ctx.lineTo(nx, ny + 10);
      ctx.lineTo(nx - 8, ny);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = running ? "#dff8eb" : "#6f897c";
      ctx.font = `${running ? "600" : "500"} 11px "Segoe UI", sans-serif`;
      ctx.textAlign = "center";
      ctx.fillText(`${label} :${ports[key] ?? "?"}`, nx, ny + 22);
    });

    ctx.restore();
  }

  function drawDial(backend) {
    const canvas = $("#dial-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    const cx = w * 0.5;
    const cy = h * 0.56;
    const r = 54;
    const map = { auto: 0.68, cuda: 1.0, vulkan: 0.82, cpu: 0.36 };
    const activeCount = Math.round(28 * (map[backend] ?? 0.68));

    for (let i = 0; i < 28; i++) {
      const ang = ((218 - (i / 27) * 256) * Math.PI) / 180;
      const x1 = cx + Math.cos(ang) * (r - 6);
      const y1 = cy - Math.sin(ang) * (r - 6);
      const x2 = cx + Math.cos(ang) * (r + 5);
      const y2 = cy - Math.sin(ang) * (r + 5);
      ctx.strokeStyle = i < activeCount ? "#a78bfa" : "rgba(138, 132, 168, 0.25)";
      ctx.lineWidth = i < activeCount ? 2.6 : 2;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }

    const knobGrad = ctx.createRadialGradient(cx, cy - 6, 4, cx, cy, 34);
    knobGrad.addColorStop(0, "#4c3582");
    knobGrad.addColorStop(1, "#14162c");
    ctx.fillStyle = knobGrad;
    ctx.strokeStyle = "rgba(196, 181, 253, 0.55)";
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.arc(cx, cy, 30, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = "#f5f3ff";
    ctx.font = '700 13px "Segoe UI", sans-serif';
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(backend.toUpperCase(), cx, cy);
  }

  function drawSparkline(telemetry) {
    const canvas = $("#spark-canvas");
    if (!canvas || !telemetry) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 40 || rect.height < 24) return;
    const dpr = window.devicePixelRatio || 1;
    const w = Math.floor(rect.width * dpr);
    const h = Math.floor(rect.height * dpr);
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    const ctx = canvas.getContext("2d");
    ctx.save();
    ctx.scale(dpr, dpr);
    const cw = rect.width;
    const ch = rect.height;
    ctx.clearRect(0, 0, cw, ch);

    [0.25, 0.5, 0.75].forEach((f) => {
      ctx.strokeStyle = "rgba(110, 231, 183, 0.08)";
      ctx.beginPath();
      ctx.moveTo(0, ch * f);
      ctx.lineTo(cw, ch * f);
      ctx.stroke();
    });

    const plot = (arr, color, fillTop) => {
      if (!arr || arr.length < 2) return;
      const pts = arr.map((v, i) => [
        (i / (arr.length - 1)) * (cw - 8) + 4,
        ch - 8 - (Math.max(2, Math.min(98, v)) / 100) * (ch - 14),
      ]);
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      for (let i = 1; i < pts.length; i++) {
        const mx = (pts[i - 1][0] + pts[i][0]) / 2;
        const my = (pts[i - 1][1] + pts[i][1]) / 2;
        ctx.quadraticCurveTo(pts[i - 1][0], pts[i - 1][1], mx, my);
      }
      ctx.lineTo(pts[pts.length - 1][0], pts[pts.length - 1][1]);
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.2;
      ctx.stroke();

      if (fillTop) {
        ctx.lineTo(pts[pts.length - 1][0], ch);
        ctx.lineTo(pts[0][0], ch);
        ctx.closePath();
        const g = ctx.createLinearGradient(0, 0, 0, ch);
        g.addColorStop(0, fillTop);
        g.addColorStop(1, "rgba(0,0,0,0)");
        ctx.fillStyle = g;
        ctx.fill();
      }
    };

    plot(telemetry.ram_history, "rgba(56, 189, 248, 0.6)", null);
    plot(telemetry.cpu_history, "#a78bfa", "rgba(139, 92, 246, 0.22)");
    ctx.restore();
  }

  // ==================== STATE RENDERING ====================
  function renderState(state, opts = {}) {
    appState = state;
    if (state.language && state.language !== lang && !opts.skipLangSync) {
      lang = state.language;
      applyI18n();
      return;
    }

    const hw = state.hardware || {};
    const hwText = lang === "ru" ? hw.label_ru : hw.label_en;
    $("#home-hw-text").textContent = hwText || "";
    $("#search-hw-hint").textContent = t("search_hw_tpl", {
      hw: hwText || "...",
      max: hw.recommended_max_b || "8B",
    });

    const engines = state.engines || {};
    const runningCount = Object.values(engines).filter(Boolean).length;
    const configuredCount = [
      state.paths?.koboldcpp_exe,
      state.paths?.llama_exe,
      state.paths?.comfyui_path,
      state.paths?.rp_model,
      state.paths?.boorunl_model,
    ].filter((x) => Boolean(String(x || "").trim())).length;

    const fastapiPort = state.ports?.fastapi ?? 8000;
    $("#hero-title").textContent = runningCount > 0 ? t("hero_running") : t("hero_ready");
    $("#hero-sub").textContent =
      runningCount > 0
        ? t("hero_summary_active", { running: runningCount, total: 4, port: fastapiPort })
        : t("hero_summary_idle", { count: configuredCount, port: fastapiPort });

    // GPU Dial
    const gpuMode = (state.gpu_backend || "auto").toLowerCase();
    $("#dial-badge").textContent = gpuMode.toUpperCase();
    $("#dial-desc").textContent = t(`dial_desc_${gpuMode}`);
    $$("#gpu-pills .seg-pill").forEach((b) =>
      b.classList.toggle("is-active", b.dataset.gpu === gpuMode)
    );
    drawDial(gpuMode);

    // Hero node pills
    const ports = state.ports || {};
    $$("[data-node]").forEach((pill) => {
      const k = pill.dataset.node;
      pill.classList.toggle("is-running", Boolean(engines[k]));
      const pEl = $(`[data-node-port="${k}"]`);
      if (pEl) pEl.textContent = `:${ports[k] ?? "?"}`;
    });

    // Quick tiles
    $$(".eng-tile").forEach((tile) => {
      const k = tile.dataset.toggleEngine;
      const on = Boolean(engines[k]);
      tile.classList.toggle("is-running", on);
      const st = $(`[data-eng-state="${k}"]`);
      if (st) st.textContent = on ? "ON" : "OFF";
    });

    // Telemetry
    const tel = state.telemetry || {};
    $("#cpu-now-lbl").textContent = `CPU ${Math.round(tel.cpu_now || 0)}%`;
    $("#ram-now-lbl").textContent = `RAM ${Math.round(tel.ram_now || 0)}%`;
    drawSparkline(tel);

    // Auto-install button state
    const bootBtn = $("#auto-install-btn");
    const bootSpan = bootBtn.querySelector("span");
    if (state.bootstrap?.active) {
      bootBtn.disabled = true;
      bootSpan.textContent = t("auto_installing");
    } else {
      bootBtn.disabled = false;
      bootSpan.textContent = t("auto_install");
    }

    // Download folder initial value
    if (!folderInitialized && state.models_dir) {
      $("#download-folder-input").value = state.models_dir;
      folderInitialized = true;
    }

    // Active download progress
    const dl = state.download || {};
    const dlCard = $("#download-progress-card");
    if (dl.active || (dl.saved_path && dl.percent === 100)) {
      dlCard.hidden = false;
      $("#dl-filename").textContent = dl.filename || "";
      $("#dl-percent").textContent = `${dl.percent || 0}%`;
      $("#dl-bar-fill").style.width = `${dl.percent || 0}%`;
      $("#dl-sub").textContent = dl.total_mb
        ? `${dl.done_mb} MB / ${dl.total_mb} MB`
        : `${dl.done_mb} MB`;
    } else {
      dlCard.hidden = true;
    }

    // Engines page cards
    renderEngineCards(state);

    // Logs
    const logs = (state.logs || []).slice(localLogClearedAt);
    const term = $("#log-terminal");
    const nearBottom = term.scrollHeight - term.scrollTop - term.clientHeight < 48;
    term.textContent = logs.join("\n");
    if (nearBottom) term.scrollTop = term.scrollHeight;

    // Settings fields (only populate when user isn't currently editing)
    if (opts.forceSettings || !settingsDirty) {
      populateSettings(state);
    }
    updatePathStatusPills(state);

    if (state.toast && state.toast.id > lastToastId) {
      lastToastId = state.toast.id;
      showToast(state.toast.text, state.toast.kind);
    }
  }

  function renderEngineCards(state) {
    const grid = $("#engines-cards-grid");
    const engines = state.engines || {};
    const ports = state.ports || {};
    const meta = [
      ["koboldcpp", t("eng_kobold_title"), t("eng_kobold_desc")],
      ["llama_server", t("eng_tagger_title"), t("eng_tagger_desc")],
      ["comfyui", t("eng_comfy_title"), t("eng_comfy_desc")],
      ["fastapi", t("eng_fastapi_title"), t("eng_fastapi_desc")],
    ];
    grid.innerHTML = meta
      .map(([key, title, desc]) => {
        const on = Boolean(engines[key]);
        return `
          <div class="glass-card engine-card">
            <div class="engine-card-info">
              <h3>${title} <span class="muted-text">:${ports[key] ?? "?"}</span></h3>
              <p>${desc}</p>
              <div class="engine-status-badge ${on ? "is-on" : ""}">
                <span>${on ? "●" : "○"}</span>
                <span>${on ? t("status_running") : t("status_stopped")}</span>
              </div>
            </div>
            <button class="${on ? "pill-glass danger-hover" : "pill-glow-purple"}"
                    type="button"
                    data-card-engine="${key}"
                    data-card-action="${on ? "stop" : "start"}">
              ${on ? t("btn_stop") : t("btn_start")}
            </button>
          </div>
        `;
      })
      .join("");
  }

  function updatePathStatusPills(state) {
    const statuses = state.path_status || {};
    const paths = state.paths || {};
    ["koboldcpp_exe", "rp_model", "llama_exe", "boorunl_model", "comfyui_path"].forEach(
      (key) => {
        const pill = $(`#status-${key}`);
        if (!pill) return;
        const val = String(($(`#set-path-${key}`)?.value ?? paths[key] ?? "")).trim();
        if (!val) {
          pill.className = "status-pill";
          pill.textContent = t("path_empty");
        } else if (statuses[key] && val === paths[key]) {
          pill.className = "status-pill ok";
          pill.textContent = t("path_ok");
        } else {
          pill.className = "status-pill missing";
          pill.textContent = val === paths[key] ? t("path_missing") : "•";
        }
      }
    );
  }

  function populateSettings(state) {
    const ports = state.ports || {};
    const paths = state.paths || {};
    Object.keys(ports).forEach((k) => {
      const el = $(`#set-port-${k}`);
      if (el) el.value = String(ports[k] ?? "");
    });
    ["koboldcpp_exe", "rp_model", "llama_exe", "boorunl_model", "comfyui_path"].forEach(
      (k) => {
        const el = $(`#set-path-${k}`);
        if (el) el.value = String(paths[k] ?? "");
      }
    );
    const gpuMode = (state.gpu_backend || "auto").toLowerCase();
    $$("#settings-gpu-pills .seg-pill").forEach((b) =>
      b.classList.toggle("is-active", b.dataset.setGpu === gpuMode)
    );
    $("#set-minimize-tray").checked = Boolean(state.minimize_to_tray);
    $("#set-stop-close").checked = Boolean(state.stop_engines_on_studio_close);
  }

  // ==================== MODEL SEARCH & GGUF DRAWER ====================
  function formatCompact(n) {
    if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
    if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
    return String(n || 0);
  }

  async function runModelSearch(presetOverride = "") {
    searchFilters.preset = presetOverride;
    $$("#search-presets .preset-chip").forEach((c) =>
      c.classList.toggle("is-active", c.dataset.preset === presetOverride && presetOverride !== "")
    );
    const q = $("#search-query").value.trim();
    $("#search-status-text").textContent = t("searching");
    const listEl = $("#models-list");
    listEl.innerHTML = "";

    const qs = new URLSearchParams({
      q,
      params: searchFilters.range,
      lang: searchFilters.language,
      sort: searchFilters.sort,
      preset: presetOverride,
    });
    try {
      const data = await apiGet(`/api/hf/search?${qs.toString()}`);
      if (data.query && !q) {
        $("#search-query").value = data.query;
      }
      const items = data.items || [];
      $("#search-status-text").textContent = items.length
        ? t("search_found", { count: items.length })
        : t("search_none");
      renderModelsList(items);
    } catch (err) {
      $("#search-status-text").textContent = err.message;
      showToast(err.message, "error");
    }
  }

  function renderModelsList(items) {
    const listEl = $("#models-list");
    if (!items.length) {
      listEl.innerHTML = `<div class="muted-text" style="padding:18px;text-align:center;">${t("search_none")}</div>`;
      return;
    }
    listEl.innerHTML = items
      .map((item, idx) => {
        const [author, ...rest] = item.repo_id.split("/");
        const shortName = rest.join("/") || item.repo_id;
        const fitCls =
          item.fit === "great"
            ? "fit-great"
            : item.fit === "tight"
              ? "fit-tight"
              : item.fit === "heavy"
                ? "fit-heavy"
                : "";
        const fitText =
          item.fit === "great"
            ? t("fit_great")
            : item.fit === "tight"
              ? t("fit_tight")
              : item.fit === "heavy"
                ? t("fit_heavy")
                : "";
        const tagsHtml = (item.tags || [])
          .filter((tg) => !["gguf", "endpoints_compatible", "region:us"].includes(tg))
          .slice(0, 4)
          .map((tg) => `<span class="badge">${escapeHtml(tg)}</span>`)
          .join("");
        return `
          <div class="model-card ${selectedRepo === item.repo_id ? "is-selected" : ""}"
               data-repo="${escapeHtml(item.repo_id)}"
               style="animation-delay:${Math.min(idx * 22, 220)}ms">
            <div class="model-card-top">
              <div>
                <div class="model-name">${escapeHtml(shortName)}</div>
                <div class="model-author">${escapeHtml(author)}</div>
              </div>
              <div class="badge-row">
                ${item.params_label && item.params_label !== "?" ? `<span class="badge">${escapeHtml(item.params_label)}</span>` : ""}
                ${fitText ? `<span class="badge ${fitCls}">${fitText}</span>` : ""}
              </div>
            </div>
            <div class="badge-row">
              <span class="badge">⬇ ${formatCompact(item.downloads)}</span>
              <span class="badge">♥ ${formatCompact(item.likes)}</span>
              ${tagsHtml}
            </div>
          </div>
        `;
      })
      .join("");
  }

  async function selectRepo(repoId) {
    selectedRepo = repoId;
    $$(".model-card").forEach((c) =>
      c.classList.toggle("is-selected", c.dataset.repo === repoId)
    );
    const drawerInner = $("#drawer-inner");
    drawerInner.classList.add("is-switching");
    setTimeout(async () => {
      $("#selected-repo-title").textContent = repoId.split("/").pop() || repoId;
      $("#selected-repo-sub").textContent = t("files_loading");
      $("#files-list").innerHTML = "";
      drawerInner.classList.remove("is-switching");

      // Smart role suggestion from repo name
      const lower = repoId.toLowerCase();
      if (lower.includes("booru") || lower.includes("tagger") || lower.includes("tag")) {
        setTargetRole("boorunl_model");
      } else {
        setTargetRole("rp_model");
      }

      try {
        const data = await apiGet(`/api/hf/files?repo=${encodeURIComponent(repoId)}`);
        const files = data.files || [];
        $("#selected-repo-sub").textContent = files.length
          ? `${repoId} · ${files.length} GGUF`
          : t("files_none");
        $("#files-list").innerHTML = files
          .map(
            (f, idx) => `
            <div class="gguf-row" style="animation-delay:${Math.min(idx * 24, 180)}ms">
              <div class="gguf-main">
                <div class="gguf-top">
                  <span class="quant-pill">${escapeHtml(f.quantization)}</span>
                  ${f.recommended ? `<span class="rec-pill">★ ${t("recommended")}</span>` : ""}
                </div>
                <div class="gguf-name" title="${escapeHtml(f.filename)}">${escapeHtml(f.filename)}</div>
              </div>
              <button class="pill-glow-purple gguf-dl-btn" type="button" data-dl-file="${escapeHtml(f.filename)}">
                ⬇ ${t("download_btn")}
              </button>
            </div>
          `
          )
          .join("");
      } catch (err) {
        $("#selected-repo-sub").textContent = err.message;
        showToast(err.message, "error");
      }
    }, 140);
  }

  function setTargetRole(roleKey) {
    downloadTargetKey = roleKey;
    $$("#target-role-pills .seg-pill").forEach((b) =>
      b.classList.toggle("is-active", b.dataset.role === roleKey)
    );
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  async function browseNative(kind, currentVal) {
    if (!window.pywebview?.api?.browse) {
      showToast("Диалог обзора доступен только в окне приложения", "error");
      return "";
    }
    try {
      return await window.pywebview.api.browse(kind, currentVal || "");
    } catch {
      return "";
    }
  }

  // ==================== EVENT WIRING ====================
  function bindEvents() {
    $$(".nav-btn").forEach((btn) =>
      btn.addEventListener("click", () => selectPage(btn.dataset.page))
    );

    $("#goto-engines-btn").addEventListener("click", () => selectPage("engines"));

    $("#lang-toggle-btn").addEventListener("click", async () => {
      lang = lang === "ru" ? "en" : "ru";
      applyI18n();
      try {
        await apiPost("/api/language", { language: lang });
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    // GPU Dial pills
    $$("#gpu-pills .seg-pill").forEach((btn) =>
      btn.addEventListener("click", async () => {
        try {
          const next = await apiPost("/api/gpu", { backend: btn.dataset.gpu });
          renderState(next, { forceSettings: true });
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );

    // Quick Engine Tiles
    $$(".eng-tile").forEach((tile) =>
      tile.addEventListener("click", async () => {
        try {
          await apiPost("/api/engine", {
            action: "toggle",
            engine: tile.dataset.toggleEngine,
          });
        } catch (err) {
          showToast(err.message, "error");
        }
      })
    );

    // Open Studio & Auto-install
    const triggerStudio = async () => {
      try {
        await apiPost("/api/studio/open");
        showToast(lang === "ru" ? "Запускаем студию..." : "Launching Studio...");
      } catch (err) {
        showToast(err.message, "error");
      }
    };
    $("#open-studio-btn").addEventListener("click", triggerStudio);
    $("#open-studio-orb").addEventListener("click", triggerStudio);
    $("#auto-install-btn").addEventListener("click", async () => {
      try {
        await apiPost("/api/bootstrap/run");
        showToast(lang === "ru" ? "Авто-установка запущена..." : "Auto-install started...");
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    // Search Presets & Filters
    $$("#search-presets .preset-chip").forEach((chip) =>
      chip.addEventListener("click", () => {
        $("#search-query").value = "";
        runModelSearch(chip.dataset.preset);
      })
    );

    $$("#size-filter-pills .mini-pill").forEach((p) =>
      p.addEventListener("click", () => {
        searchFilters.range = p.dataset.range || "";
        $$("#size-filter-pills .mini-pill").forEach((x) =>
          x.classList.toggle("is-active", x === p)
        );
        runModelSearch(searchFilters.preset);
      })
    );

    $$("#lang-filter-pills .mini-pill").forEach((p) =>
      p.addEventListener("click", () => {
        searchFilters.language = p.dataset.lang || "any";
        $$("#lang-filter-pills .mini-pill").forEach((x) =>
          x.classList.toggle("is-active", x === p)
        );
        runModelSearch(searchFilters.preset);
      })
    );

    $$("#sort-filter-pills .mini-pill").forEach((p) =>
      p.addEventListener("click", () => {
        searchFilters.sort = p.dataset.sort || "downloads";
        $$("#sort-filter-pills .mini-pill").forEach((x) =>
          x.classList.toggle("is-active", x === p)
        );
        runModelSearch(searchFilters.preset);
      })
    );

    $("#search-submit-btn").addEventListener("click", () => runModelSearch(""));
    $("#search-query").addEventListener("keydown", (e) => {
      if (e.key === "Enter") runModelSearch("");
    });

    $("#models-list").addEventListener("click", (e) => {
      const card = e.target.closest(".model-card");
      if (card?.dataset.repo) selectRepo(card.dataset.repo);
    });

    $$("#target-role-pills .seg-pill").forEach((b) =>
      b.addEventListener("click", () => setTargetRole(b.dataset.role))
    );

    $("#download-folder-browse").addEventListener("click", async () => {
      const folder = await browseNative("folder", $("#download-folder-input").value);
      if (folder) $("#download-folder-input").value = folder;
    });

    $("#files-list").addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-dl-file]");
      if (!btn || !selectedRepo) return;
      try {
        await apiPost("/api/hf/download", {
          repo_id: selectedRepo,
          filename: btn.dataset.dlFile,
          folder: $("#download-folder-input").value.trim(),
          target_key: downloadTargetKey,
          auto_assign: $("#auto-assign-check").checked,
        });
        showToast(
          lang === "ru"
            ? `Скачивание началось: ${btn.dataset.dlFile}`
            : `Downloading ${btn.dataset.dlFile}`
        );
      } catch (err) {
        showToast(err.message, "error");
      }
    });

    // Engines Page
    $("#start-all-btn").addEventListener("click", () =>
      apiPost("/api/engine", { action: "start_all" })
    );
    $("#stop-all-btn").addEventListener("click", () =>
      apiPost("/api/engine", { action: "stop_all" })
    );
    $("#engines-cards-grid").addEventListener("click", (e) => {
      const btn = e.target.closest("[data-card-engine]");
      if (!btn) return;
      apiPost("/api/engine", {
        action: btn.dataset.cardAction,
        engine: btn.dataset.cardEngine,
      });
    });
    $("#clear-logs-btn").addEventListener("click", () => {
      localLogClearedAt = (appState?.logs || []).length;
      $("#log-terminal").textContent = "";
    });

    // Settings Page
    $$('.settings-card input').forEach((inp) =>
      inp.addEventListener("input", () => {
        settingsDirty = true;
      })
    );
    $$('.settings-card input[type="checkbox"]').forEach((inp) =>
      inp.addEventListener("change", () => {
        settingsDirty = true;
      })
    );
    $$("#settings-gpu-pills .seg-pill").forEach((b) =>
      b.addEventListener("click", () => {
        settingsDirty = true;
        $$("#settings-gpu-pills .seg-pill").forEach((x) =>
          x.classList.toggle("is-active", x === b)
        );
      })
    );

    $$("[data-browse]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const input = $(`#${btn.dataset.target}`);
        const picked = await browseNative(btn.dataset.browse, input?.value || "");
        if (picked && input) {
          input.value = picked;
          settingsDirty = true;
          updatePathStatusPills(appState || {});
        }
      })
    );

    $("#save-settings-btn").addEventListener("click", async () => {
      const gpuBtn = $("#settings-gpu-pills .seg-pill.is-active");
      const payload = {
        ports: {
          koboldcpp: $("#set-port-koboldcpp").value,
          llama_server: $("#set-port-llama_server").value,
          comfyui: $("#set-port-comfyui").value,
          fastapi: $("#set-port-fastapi").value,
        },
        paths: {
          koboldcpp_exe: $("#set-path-koboldcpp_exe").value,
          rp_model: $("#set-path-rp_model").value,
          llama_exe: $("#set-path-llama_exe").value,
          boorunl_model: $("#set-path-boorunl_model").value,
          comfyui_path: $("#set-path-comfyui_path").value,
        },
        gpu_backend: gpuBtn?.dataset.setGpu || "auto",
        minimize_to_tray: $("#set-minimize-tray").checked,
        stop_engines_on_studio_close: $("#set-stop-close").checked,
      };
      try {
        const next = await apiPost("/api/settings", payload);
        settingsDirty = false;
        renderState(next, { forceSettings: true });
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  // ==================== LOOP ====================
  // Delicate ambient glowing particles
  const pCanvas = $("#particle-canvas");
  const pCtx = pCanvas ? pCanvas.getContext("2d") : null;
  const particles = Array.from({ length: 34 }, () => ({
    x: Math.random(),
    y: Math.random(),
    r: 1 + Math.random() * 2.0,
    vx: (Math.random() - 0.5) * 0.00018,
    vy: -0.0001 - Math.random() * 0.00022,
    a: 0.2 + Math.random() * 0.5,
  }));

  function animate() {
    animPhase += 0.03;
    if (pCtx && pCanvas) {
      const w = (pCanvas.width = window.innerWidth);
      const h = (pCanvas.height = window.innerHeight);
      pCtx.clearRect(0, 0, w, h);
      for (const p of particles) {
        p.x += p.vx;
        p.y += p.vy;
        if (p.y < -0.02) { p.y = 1.02; p.x = Math.random(); }
        if (p.x < -0.02) p.x = 1.02;
        if (p.x > 1.02) p.x = -0.02;
        const g = pCtx.createRadialGradient(p.x * w, p.y * h, 0, p.x * w, p.y * h, p.r * 4.2);
        g.addColorStop(0, `rgba(216, 180, 254, ${p.a})`);
        g.addColorStop(1, "rgba(139, 92, 246, 0)");
        pCtx.fillStyle = g;
        pCtx.beginPath();
        pCtx.arc(p.x * w, p.y * h, p.r * 4.2, 0, Math.PI * 2);
        pCtx.fill();
      }
    }
    requestAnimationFrame(animate);
  }

  async function poll() {
    try {
      const state = await apiGet("/api/state");
      renderState(state);
    } catch {
      // Transient retry
    }
  }

  bindEvents();
  applyI18n();
  poll().then(() => {
    selectPage("home");
  });
  setInterval(poll, 900);
  requestAnimationFrame(animate);
})();
