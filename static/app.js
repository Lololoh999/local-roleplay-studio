(() => {
  "use strict";

  const WS_PROTOCOL = window.location.protocol === "https:" ? "wss:" : "ws:";
  const WS_BASE = `${WS_PROTOCOL}//${window.location.host}/ws/chat`;
  const ACTIVE_CHAT_KEY = "localRoleplayStudio.activeChat.v1";
  const UI_LANG_KEY = "localRoleplayStudio.uiLanguage.v1";
  const UI_THEME_KEY = "localRoleplayStudio.theme.v1";
  const THEMES = ["violet", "sakura", "ember", "jade"];
  const MAX_AVATAR_BYTES = 5 * 1024 * 1024;
  const FATAL_SOCKET_CODES = new Set([
    "session_required",
    "invalid_session_id",
    "session_not_found",
    "database_unavailable",
  ]);

  const I18N = {
    en: {
      tagline: "Your cast, your stories, your GPU",
      idle: "Idle",
      online: "Online",
      offline: "Offline",
      error: "Error",
      no_active_chat: "No active chat",
      loading_chat: "Loading chat",
      starting_chat: "Starting chat",
      connecting: "Connecting",
      reconnecting: "Reconnecting",
      reconnecting_in: "Reconnecting in {sec}s",
      disconnected: "Disconnected",
      connection_error: "Connection error",
      session_unavailable: "Session unavailable",
      your_cast: "Your cast",
      characters: "Characters",
      loading_cast: "Loading cast…",
      create_character: "Create Character",
      create_character_btn: "Create character",
      edit_character: "Edit Character",
      new_cast_member: "New cast member",
      edit_cast_member: "Edit cast member",
      save_changes: "Save changes",
      saving: "Saving…",
      creating: "Creating…",
      cancel: "Cancel",
      name: "Name",
      description: "Description",
      description_hint: "Used as the character's system prompt. Up to 4,000 characters.",
      initial_scenario: "Initial scenario",
      scenario_hint: "Injected into the prompt before the conversation.",
      choose_avatar: "Choose avatar",
      avatar_hint: "PNG, JPEG, WebP, or GIF. Maximum 5 MB.",
      conversation: "Conversation",
      active_story: "Active story",
      character: "Character",
      choose_character: "Choose a character",
      select_someone: "Select someone from the cast to begin.",
      pick_character: "Pick a character",
      pick_character_hint: "Create a new character or choose someone from the sidebar to start a story.",
      new_chat: "New chat",
      memory: "Memory",
      send: "Send",
      scene_renders: "Scene renders",
      gallery: "Gallery",
      no_scenes_yet: "No scenes yet",
      no_scenes_hint: "Images appear here when the story calls for one.",
      images_count: "{count} image{suffix}",
      rendering_scene: "Rendering scene",
      no_characters_yet: "No characters yet",
      no_characters_hint: "Create someone to begin your first story.",
      original_character: "Original character",
      edit: "Edit",
      del: "Delete",
      you: "You",
      is_writing: "{name} is writing",
      message_placeholder: "Message {name}…",
      message_placeholder_photo: "Message {name} (will render a scene)…",
      connecting_placeholder: "Connecting to the chat…",
      choose_chat_placeholder: "Choose or start a chat to write…",
      no_cast_title: "Your cast is empty",
      no_cast_hint: "Create your first character and begin a new story.",
      start_story_with: "Start a story with {name}",
      start_new_chat: "Start New Chat",
      starting: "Starting…",
      story_begins: "The story begins",
      loading_sessions: "Loading sessions…",
      loading_conversation: "Loading conversation…",
      creating_chat: "Creating a new chat…",
      story_snag: "The story hit a snag",
      try_again: "Try again",
      session_label: "Chat #{id} · {count} msg",
      delete_chat_confirm: "Delete this chat session and all its messages?",
      delete_character_confirm: "Delete {name}? This permanently removes all chats and message history for this character.",
      delete_message_title: "Delete message",
      photo_toggle_title: "Attach scene render (/photo)",
      memory_eyebrow: "Session context",
      memory_title: "Long-term Memory",
      memory_label: "Summary injected into roleplay prompts",
      memory_hint: "Up to 2,500 characters. Clear and save to reset session memory.",
      memory_placeholder: "Long-term memory is updated automatically every few messages, or you can edit it manually here…",
      clear: "Clear",
      save_memory: "Save memory",
      memory_saved: "Long-term memory updated.",
      scene_tags: "Scene tags · {tags}",
      name_required: "Name is required.",
      avatar_too_large: "Avatar must be 5 MB or smaller.",
      not_connected_err: "The chat is not connected yet. Reconnecting…",
      send_failed_err: "The message could not be sent. Reconnecting…",
      theme_violet: "Kobold Violet",
      theme_ember: "Velvet Ember",
      theme_sakura: "Sakura Dusk",
      theme_jade: "Emerald Sanctum",
      open_original: "Open original",
      nav_chat: "Chat",
      nav_characters: "Characters",
      nav_gallery: "Gallery",
      nav_settings: "Settings",
      nav_about: "About",
      local_mode_title: "Local Mode",
      local_mode_desc: "All data stays on your PC",
      showcase_default_mood: "Morning café · Warm sunrise",
      settings_title: "Studio Settings",
      pref_theme: "Visual Theme",
      pref_theme_desc: "Switch glassmorphism accent palette",
      pref_lang: "Interface Language",
      pref_lang_desc: "English / Русский",
      pref_model: "Active RP Model",
      pref_tagger: "Scene Tagger",
      local_badge: "Local",
      about_desc: "100% private local roleplay platform powered by KoboldCpp, llama.cpp prompt tagging, and ComfyUI scene generation. All chats, memories, characters, and generated illustrations stay solely on your PC.",
      status_ready: "Ready · Local inference active",
      status_rendering: "Image generation... (~1–2 min)",
    },
    ru: {
      tagline: "Ваши персонажи, истории и локальный GPU",
      idle: "Ожидание",
      online: "В сети",
      offline: "Оффлайн",
      error: "Ошибка",
      no_active_chat: "Нет активного чата",
      loading_chat: "Загрузка чата",
      starting_chat: "Создание чата",
      connecting: "Подключение",
      reconnecting: "Переподключение",
      reconnecting_in: "Повтор через {sec} с",
      disconnected: "Отключено",
      connection_error: "Ошибка связи",
      session_unavailable: "Сессия недоступна",
      your_cast: "Персонажи",
      characters: "Ростер",
      loading_cast: "Загрузка персонажей…",
      create_character: "Создать персонажа",
      create_character_btn: "Создать",
      edit_character: "Редактировать персонажа",
      new_cast_member: "Новый персонаж",
      edit_cast_member: "Редактирование",
      save_changes: "Сохранить",
      saving: "Сохранение…",
      creating: "Создание…",
      cancel: "Отмена",
      name: "Имя",
      description: "Описание",
      description_hint: "Используется как системный промпт персонажа. До 4 000 символов.",
      initial_scenario: "Начальная сцена",
      scenario_hint: "Подставляется в промпт перед началом диалога.",
      choose_avatar: "Выбрать аватар",
      avatar_hint: "PNG, JPEG, WebP или GIF. Не более 5 МБ.",
      conversation: "Диалог",
      active_story: "Активная история",
      character: "Персонаж",
      choose_character: "Выберите персонажа",
      select_someone: "Выберите персонажа слева, чтобы начать.",
      pick_character: "Выберите персонажа",
      pick_character_hint: "Создайте нового персонажа или выберите существующего в левой панели.",
      new_chat: "Новый чат",
      memory: "Память",
      send: "Отправить",
      scene_renders: "Рендеры сцен",
      gallery: "Галерея",
      no_scenes_yet: "Пока нет изображений",
      no_scenes_hint: "Сцены появятся здесь после /photo или тега [SCENE].",
      images_count: "Изображений: {count}",
      rendering_scene: "Рендер сцены",
      no_characters_yet: "Персонажей пока нет",
      no_characters_hint: "Создайте первого персонажа, чтобы начать историю.",
      original_character: "Оригинальный персонаж",
      edit: "Изм.",
      del: "Удал.",
      you: "Вы",
      is_writing: "{name} печатает",
      message_placeholder: "Написать {name}…",
      message_placeholder_photo: "Написать {name} (со сценой /photo)…",
      connecting_placeholder: "Подключение к чату…",
      choose_chat_placeholder: "Выберите или начните чат…",
      no_cast_title: "Список персонажей пуст",
      no_cast_hint: "Создайте первого персонажа и начните новую историю.",
      start_story_with: "Начать историю с {name}",
      start_new_chat: "Начать новый чат",
      starting: "Запуск…",
      story_begins: "История начинается",
      loading_sessions: "Загрузка сессий…",
      loading_conversation: "Загрузка переписки…",
      creating_chat: "Создание нового чата…",
      story_snag: "Произошёл сбой",
      try_again: "Повторить",
      session_label: "Чат #{id} · {count} сообщ.",
      delete_chat_confirm: "Удалить этот чат и всю его историю сообщений?",
      delete_character_confirm: "Удалить {name}? Это навсегда удалит все чаты и сообщения персонажа.",
      delete_message_title: "Удалить сообщение",
      photo_toggle_title: "Сгенерировать сцену (/photo)",
      memory_eyebrow: "Контекст сессии",
      memory_title: "Долговременная память",
      memory_label: "Сводка, добавляемая в ролевой промпт",
      memory_hint: "До 2 500 символов. Очистите и сохраните, чтобы сбросить память.",
      memory_placeholder: "Память автоматически обновляется каждые несколько сообщений, либо её можно отредактировать вручную…",
      clear: "Очистить",
      save_memory: "Сохранить память",
      memory_saved: "Долговременная память обновлена.",
      scene_tags: "Теги сцены · {tags}",
      name_required: "Укажите имя персонажа.",
      avatar_too_large: "Аватар не должен превышать 5 МБ.",
      not_connected_err: "Чат ещё не подключён. Переподключение…",
      send_failed_err: "Не удалось отправить сообщение. Переподключение…",
      theme_violet: "Кобольд Виолет",
      theme_ember: "Бархатный уголь",
      theme_sakura: "Сумерки сакуры",
      theme_jade: "Изумрудный зал",
      open_original: "Открыть оригинал",
      nav_chat: "Чат",
      nav_characters: "Персонажи",
      nav_gallery: "Галерея",
      nav_settings: "Настройки",
      nav_about: "О программе",
      local_mode_title: "Локальный режим",
      local_mode_desc: "Все данные остаются на вашем ПК",
      showcase_default_mood: "Утреннее кафе · Тёплый рассвет",
      settings_title: "Настройки студии",
      pref_theme: "Визуальная тема",
      pref_theme_desc: "Палитра неоновых акцентов стекла",
      pref_lang: "Язык интерфейса",
      pref_lang_desc: "English / Русский",
      pref_model: "Активная RP модель",
      pref_tagger: "Тэггер сцен",
      local_badge: "Локально",
      about_desc: "Полностью приватная локальная платформа ролевого чата на базе KoboldCpp, llama.cpp и ComfyUI. Все диалоги, память, персонажи и иллюстрации хранятся только на вашем ПК.",
      status_ready: "Готово · Локальный режим активен",
      status_rendering: "Генерация изображения... (~1–2 мин)",
    },
  };

  let uiLang = "en";
  try {
    const savedLang = localStorage.getItem(UI_LANG_KEY);
    if (savedLang === "ru" || savedLang === "en") {
      uiLang = savedLang;
    }
  } catch (error) {
    // ignore storage errors
  }

  let uiTheme = "violet";
  try {
    const savedTheme = localStorage.getItem(UI_THEME_KEY);
    if (savedTheme && THEMES.includes(savedTheme)) {
      uiTheme = savedTheme;
    }
  } catch (error) {
    // ignore storage errors
  }

  function applyTheme(themeName) {
    uiTheme = THEMES.includes(themeName) ? themeName : "violet";
    document.documentElement.setAttribute("data-theme", uiTheme);
    if (dom.themeLabel) {
      dom.themeLabel.textContent = t(`theme_${uiTheme}`);
    }
  }

  function t(key, vars = {}) {
    const table = I18N[uiLang] || I18N.en;
    let text = table[key] ?? I18N.en[key] ?? key;
    for (const [k, v] of Object.entries(vars)) {
      text = text.replaceAll(`{${k}}`, String(v));
    }
    return text;
  }

  function imagePathBasename(value) {
    let text = String(value || "").trim();
    if (!text) {
      return "";
    }
    if (text.toLowerCase().startsWith("file:")) {
      try {
        const parsed = new URL(text);
        try {
          text = decodeURIComponent(parsed.pathname || "");
        } catch (error) {
          text = parsed.pathname || "";
        }
      } catch (error) {
        text = text.replace(/^file:\/*/i, "");
      }
    }
    text = text.replace(/\\/g, "/").replace(/\/+$/, "");
    const parts = text.split("/").filter(Boolean);
    return parts.length ? parts[parts.length - 1] : "";
  }

  function normalizeImageUrl(url) {
    const raw = String(url || "").trim();
    if (!raw) {
      return "";
    }
    if (raw.startsWith("/images/")) {
      return raw;
    }
    if (/^(?:https?:|data:|blob:)/i.test(raw)) {
      return raw;
    }
    const filename = imagePathBasename(raw);
    return filename ? `/images/${encodeURIComponent(filename)}` : raw;
  }

  const dom = {
    brandTagline: document.getElementById("brandTagline"),
    themeToggle: document.getElementById("themeToggle"),
    themeLabel: document.getElementById("themeLabel"),
    langToggle: document.getElementById("langToggle"),
    connectionStatus: document.getElementById("connectionStatus"),
    connectionLabel: document.getElementById("connectionLabel"),
    characterCount: document.getElementById("characterCount"),
    characterList: document.getElementById("characterList"),
    sidebarStatus: document.getElementById("sidebarStatus"),
    openCreateModal: document.getElementById("openCreateModal"),
    chatAvatar: document.getElementById("chatAvatar"),
    chatEyebrow: document.getElementById("chatEyebrow"),
    chatTitle: document.getElementById("chatTitle"),
    chatSubtitle: document.getElementById("chatSubtitle"),
    sessionSelect: document.getElementById("sessionSelect"),
    memoryButton: document.getElementById("memoryButton"),
    memoryButtonLabel: document.getElementById("memoryButtonLabel"),
    newChatButton: document.getElementById("newChatButton"),
    newChatLabel: document.getElementById("newChatLabel"),
    deleteChatButton: document.getElementById("deleteChatButton"),
    chatLog: document.getElementById("chatLog"),
    chatForm: document.getElementById("chatForm"),
    photoToggleButton: document.getElementById("photoToggleButton"),
    messageInput: document.getElementById("messageInput"),
    sendButton: document.getElementById("sendButton"),
    sendButtonLabel: document.getElementById("sendButtonLabel"),
    gallery: document.getElementById("gallery"),
    galleryGrid: document.getElementById("galleryGrid"),
    galleryEmpty: document.getElementById("galleryEmpty"),
    imageCount: document.getElementById("imageCount"),
    createCharacterModal: document.getElementById("createCharacterModal"),
    createCharacterForm: document.getElementById("createCharacterForm"),
    characterModalEyebrow: document.getElementById("characterModalEyebrow"),
    createCharacterTitle: document.getElementById("createCharacterTitle"),
    closeCreateModal: document.getElementById("closeCreateModal"),
    cancelCreate: document.getElementById("cancelCreate"),
    modalError: document.getElementById("modalError"),
    characterName: document.getElementById("characterName"),
    characterDescription: document.getElementById("characterDescription"),
    characterScenario: document.getElementById("characterScenario"),
    characterAvatar: document.getElementById("characterAvatar"),
    avatarPreview: document.getElementById("avatarPreview"),
    submitCharacter: document.getElementById("submitCharacter"),
    submitCharacterLabel: document.getElementById("submitCharacterLabel"),
    memoryModal: document.getElementById("memoryModal"),
    memoryForm: document.getElementById("memoryForm"),
    memoryModalEyebrow: document.getElementById("memoryModalEyebrow"),
    memoryModalTitle: document.getElementById("memoryModalTitle"),
    closeMemoryModal: document.getElementById("closeMemoryModal"),
    cancelMemoryButton: document.getElementById("cancelMemoryButton"),
    clearMemoryButton: document.getElementById("clearMemoryButton"),
    saveMemoryButton: document.getElementById("saveMemoryButton"),
    memoryError: document.getElementById("memoryError"),
    memoryFieldLabel: document.getElementById("memoryFieldLabel"),
    memoryFieldHint: document.getElementById("memoryFieldHint"),
    memorySummaryInput: document.getElementById("memorySummaryInput"),
    imageLightbox: document.getElementById("imageLightbox"),
    lightboxImage: document.getElementById("lightboxImage"),
    lightboxCaption: document.getElementById("lightboxCaption"),
    lightboxOpenLink: document.getElementById("lightboxOpenLink"),
    closeLightbox: document.getElementById("closeLightbox"),
  };

  let characters = [];
  let characterSessions = [];
  let activeCharacter = null;
  let activeSessionId = null;
  let selectionVersion = 0;

  let socket = null;
  let isConnected = false;
  let reconnectAttempt = 0;
  let reconnectTimer = null;

  let typingElement = null;
  let streamingElement = null;
  let streamingText = "";
  let loadingCard = null;
  let renderedImages = 0;
  let imageUrls = new Set();

  let photoMode = false;
  let creatingCharacter = false;
  let editingCharacter = null;
  let avatarObjectUrl = null;
  let lastConnectionState = { state: "idle", key: "idle", vars: {} };

  function makeElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) {
      element.className = className;
    }
    if (text !== undefined) {
      element.textContent = text;
    }
    return element;
  }

  function characterInitial(name) {
    const first = String(name || "?").trim().charAt(0);
    return (first || "?").toUpperCase();
  }

  function fillAvatar(node, character) {
    if (!node) {
      return;
    }

    node.replaceChildren();
    node.classList.add("fallback");
    node.textContent = characterInitial(character?.name);

    const avatarUrl = character?.avatar_url;
    if (!avatarUrl) {
      return;
    }

    const image = document.createElement("img");
    image.src = avatarUrl;
    image.alt = "";
    image.loading = "lazy";
    image.addEventListener("error", () => {
      image.remove();
      node.classList.add("fallback");
      node.textContent = characterInitial(character?.name);
    });

    node.replaceChildren(image);
    node.classList.remove("fallback");
  }

  function resetAvatarPreview() {
    if (avatarObjectUrl) {
      URL.revokeObjectURL(avatarObjectUrl);
      avatarObjectUrl = null;
    }
    dom.avatarPreview.replaceChildren();
    dom.avatarPreview.classList.add("fallback");
    dom.avatarPreview.textContent = "?";
  }

  function previewAvatarFile(file) {
    resetAvatarPreview();
    if (!file) {
      return;
    }

    avatarObjectUrl = URL.createObjectURL(file);
    const image = document.createElement("img");
    image.src = avatarObjectUrl;
    image.alt = "";
    image.addEventListener("error", resetAvatarPreview);
    dom.avatarPreview.replaceChildren(image);
    dom.avatarPreview.classList.remove("fallback");
  }

  function setConnection(state, keyOrLabel, vars = {}) {
    lastConnectionState = { state, key: keyOrLabel, vars };
    dom.connectionStatus.className = `connection is-${state}`;
    dom.connectionLabel.textContent = t(keyOrLabel, vars);
  }

  function updateComposerPlaceholder() {
    if (!dom.messageInput.disabled) {
      const name = activeCharacter?.name || t("character");
      dom.messageInput.placeholder = photoMode
        ? t("message_placeholder_photo", { name })
        : t("message_placeholder", { name });
    } else if (activeSessionId) {
      dom.messageInput.placeholder = t("connecting_placeholder");
    } else {
      dom.messageInput.placeholder = t("choose_chat_placeholder");
    }
  }

  function setComposerEnabled(enabled) {
    const allowed = Boolean(enabled && activeSessionId);
    dom.sendButton.disabled = !allowed;
    dom.messageInput.disabled = !allowed;
    dom.photoToggleButton.disabled = !allowed;
    if (!allowed && photoMode) {
      photoMode = false;
      dom.photoToggleButton.classList.remove("is-active");
      dom.photoToggleButton.setAttribute("aria-pressed", "false");
    }
    updateComposerPlaceholder();
  }

  function applyStaticTranslations() {
    document.documentElement.lang = uiLang;
    dom.langToggle.textContent = uiLang === "ru" ? "RU" : "EN";
    applyTheme(uiTheme);
    if (dom.lightboxOpenLink) {
      dom.lightboxOpenLink.textContent = t("open_original");
    }
    dom.brandTagline.textContent = t("tagline");
    const castEyebrow = document.querySelector("#overlayCharacters .eyebrow");
    if (castEyebrow) castEyebrow.textContent = t("your_cast");
    const charTitleEl = document.getElementById("charactersTitle");
    if (charTitleEl) charTitleEl.textContent = t("characters");
    const createSpan = document.querySelector("#openCreateModal span");
    if (createSpan) createSpan.textContent = t("create_character");
    dom.memoryButtonLabel.textContent = t("memory");
    dom.newChatLabel.textContent = t("new_chat");
    dom.photoToggleButton.title = t("photo_toggle_title");
    dom.sendButtonLabel.textContent = t("send");
    const galEyebrow = document.querySelector("#overlayGallery .eyebrow");
    if (galEyebrow) galEyebrow.textContent = t("scene_renders");
    const galTitleEl = document.getElementById("galleryTitle");
    if (galTitleEl) galTitleEl.textContent = t("gallery");
    const galEmptyP = document.querySelector("#galleryEmpty p");
    if (galEmptyP) galEmptyP.textContent = t("no_scenes_yet");
    const galEmptySpan = document.querySelector("#galleryEmpty span");
    if (galEmptySpan) galEmptySpan.textContent = t("no_scenes_hint");
    document.querySelectorAll("[data-krp-i18n]").forEach((el) => {
      const k = el.getAttribute("data-krp-i18n");
      if (k) el.textContent = t(k);
    });

    // Modal labels
    const nameSpan = dom.characterName.previousElementSibling;
    if (nameSpan) nameSpan.textContent = t("name");
    const descSpan = dom.characterDescription.previousElementSibling;
    if (descSpan) descSpan.textContent = t("description");
    const descHint = dom.characterDescription.nextElementSibling;
    if (descHint) descHint.textContent = t("description_hint");
    const scenSpan = dom.characterScenario.previousElementSibling;
    if (scenSpan) scenSpan.textContent = t("initial_scenario");
    const scenHint = dom.characterScenario.nextElementSibling;
    if (scenHint) scenHint.textContent = t("scenario_hint");
    const avatarLabel = document.querySelector('label[for="characterAvatar"]');
    if (avatarLabel) avatarLabel.textContent = t("choose_avatar");
    const avatarHint = document.querySelector(".avatar-control p");
    if (avatarHint) avatarHint.textContent = t("avatar_hint");
    dom.cancelCreate.textContent = t("cancel");
    setModalMode(editingCharacter);
    setCreating(creatingCharacter);

    // Memory modal
    dom.memoryModalEyebrow.textContent = t("memory_eyebrow");
    dom.memoryModalTitle.textContent = t("memory_title");
    dom.memoryFieldLabel.textContent = t("memory_label");
    dom.memoryFieldHint.textContent = t("memory_hint");
    dom.memorySummaryInput.placeholder = t("memory_placeholder");
    dom.clearMemoryButton.textContent = t("clear");
    dom.cancelMemoryButton.textContent = t("cancel");
    dom.saveMemoryButton.textContent = t("save_memory");

    setConnection(
      lastConnectionState.state,
      lastConnectionState.key,
      lastConnectionState.vars,
    );
    updateImageCount();
    updateChatHeader();
    updateComposerPlaceholder();
    renderSessionSelect();
    renderCharacterList();
  }

  function scrollChat() {
    requestAnimationFrame(() => {
      dom.chatLog.scrollTop = dom.chatLog.scrollHeight;
    });
  }

  function resetComposerInput() {
    dom.messageInput.value = "";
    resizeInput();
  }

  function updateImageCount() {
    const suffix = renderedImages === 1 ? "" : "s";
    dom.imageCount.textContent = t("images_count", {
      count: renderedImages,
      suffix,
    });
  }

  function saveActiveChat(characterId, sessionId) {
    try {
      localStorage.setItem(
        ACTIVE_CHAT_KEY,
        JSON.stringify({ characterId, sessionId }),
      );
    } catch (error) {
      console.warn("Could not save active chat.", error);
    }
  }

  function readActiveChat() {
    try {
      const raw = localStorage.getItem(ACTIVE_CHAT_KEY);
      if (!raw) {
        return null;
      }
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") {
        return null;
      }
      return parsed;
    } catch (error) {
      console.warn("Could not read active chat.", error);
      return null;
    }
  }

  function clearActiveChat() {
    try {
      localStorage.removeItem(ACTIVE_CHAT_KEY);
    } catch (error) {
      console.warn("Could not clear active chat.", error);
    }
  }

  async function api(path, options = {}) {
    const response = await fetch(path, options);
    const contentType = response.headers.get("content-type") || "";
    let payload = null;

    if (contentType.includes("application/json")) {
      try {
        payload = await response.json();
      } catch (error) {
        payload = null;
      }
    }

    if (!response.ok) {
      throw new Error(extractApiError(payload, response.status));
    }
    return payload;
  }

  function extractApiError(payload, status) {
    const detail = payload?.detail ?? payload?.message;
    if (typeof detail === "string") {
      return detail;
    }
    if (Array.isArray(detail)) {
      return detail
        .map((item) => item?.msg || item?.message || String(item))
        .join("; ");
    }
    if (detail && typeof detail === "object") {
      return detail.message || detail.code || "Request failed.";
    }
    return `Request failed (${status}).`;
  }

  function setSidebarStatus(message = "", isError = false) {
    dom.sidebarStatus.hidden = !message;
    dom.sidebarStatus.textContent = message;
    dom.sidebarStatus.classList.toggle("is-error", isError);
  }

  function renderCharacterList() {
    dom.characterList.replaceChildren();
    dom.characterCount.textContent = String(characters.length);

    if (!characters.length) {
      const empty = makeElement("div", "character-empty");
      empty.append(
        makeElement("strong", "", t("no_characters_yet")),
        document.createTextNode(t("no_characters_hint")),
      );
      dom.characterList.append(empty);
      return;
    }

    characters.forEach((character, index) => {
      const isActive = activeCharacter?.id === character.id;
      const entry = makeElement("div", "character-entry");
      entry.style.setProperty("--i", String(Math.min(index, 12)));
      const card = document.createElement("button");
      card.type = "button";
      card.className = `character-card${isActive ? " is-active" : ""}`;
      card.setAttribute("aria-pressed", String(isActive));
      card.title = character.description || character.name;

      const avatar = makeElement("div", "avatar");
      fillAvatar(avatar, character);

      const copy = makeElement("div", "character-copy");
      copy.append(
        makeElement("strong", "", character.name),
        makeElement(
          "span",
          "",
          character.description || character.initial_scenario || t("original_character"),
        ),
      );

      card.append(avatar, copy);
      card.addEventListener("click", () => {
        selectCharacter(character.id).catch((error) => {
          console.error("Character selection failed.", error);
        });
      });

      const actions = makeElement("div", "character-actions");
      const editButton = makeElement("button", "character-action", t("edit"));
      editButton.type = "button";
      editButton.title = `${t("edit")} ${character.name}`;
      editButton.setAttribute("aria-label", `${t("edit")} ${character.name}`);
      editButton.addEventListener("click", () => openEditCharacterModal(character));

      const deleteButton = makeElement("button", "character-action danger", t("del"));
      deleteButton.type = "button";
      deleteButton.title = `${t("del")} ${character.name}`;
      deleteButton.setAttribute("aria-label", `${t("del")} ${character.name}`);
      deleteButton.addEventListener("click", () => {
        deleteCharacter(character).catch((error) => {
          console.error("Character deletion failed.", error);
        });
      });

      actions.append(editButton, deleteButton);
      entry.append(card, actions);
      dom.characterList.append(entry);
    });
  }

  function renderSessionSelect() {
    dom.sessionSelect.replaceChildren();
    if (!activeCharacter || !characterSessions.length || !activeSessionId) {
      dom.sessionSelect.hidden = true;
      return;
    }
    for (const session of characterSessions) {
      const option = document.createElement("option");
      option.value = String(session.id);
      option.textContent = t("session_label", {
        id: session.id,
        count: session.message_count ?? 0,
      });
      option.selected = String(session.id) === String(activeSessionId);
      dom.sessionSelect.append(option);
    }
    dom.sessionSelect.hidden = characterSessions.length < 1;
  }

  function updateShowcase(character) {
    const img = document.getElementById("showcaseImage");
    const nameEl = document.getElementById("showcaseName");
    const moodEl = document.getElementById("showcaseMood");
    if (!img) return;
    const nextSrc = character?.avatar_url || "/static/assets/elf_showcase.jpg";
    if (nameEl) {
      nameEl.textContent = character?.name || "Elara";
    }
    if (moodEl) {
      const rawDesc = String(character?.initial_scenario || character?.description || "").trim();
      moodEl.textContent = rawDesc
        ? rawDesc.slice(0, 48) + (rawDesc.length > 48 ? "…" : "")
        : t("showcase_default_mood");
    }
    if (img.getAttribute("src") !== nextSrc) {
      img.classList.add("is-dissolving");
      setTimeout(() => {
        img.src = nextSrc;
        img.classList.remove("is-dissolving");
      }, 200);
    }
  }

  function updateChatHeader() {
    if (!activeCharacter) {
      dom.chatEyebrow.textContent = t("conversation");
      dom.chatTitle.textContent = t("choose_character");
      dom.chatSubtitle.textContent = t("select_someone");
      dom.newChatButton.hidden = true;
      dom.memoryButton.hidden = true;
      dom.deleteChatButton.hidden = true;
      dom.sessionSelect.hidden = true;
      fillAvatar(dom.chatAvatar, null);
      updateShowcase(null);
      return;
    }

    dom.chatEyebrow.textContent = activeSessionId
      ? t("active_story")
      : t("character");
    dom.chatTitle.textContent = activeCharacter.name;
    dom.chatSubtitle.textContent =
      activeCharacter.description ||
      activeCharacter.initial_scenario ||
      t("select_someone");
    dom.newChatButton.hidden = !activeSessionId;
    dom.memoryButton.hidden = !activeSessionId;
    dom.deleteChatButton.hidden = !activeSessionId;
    renderSessionSelect();
    fillAvatar(dom.chatAvatar, activeCharacter);
    updateShowcase(activeCharacter);
  }

  function clearChat() {
    dom.chatLog.replaceChildren();
  }

  function removeChatPlaceholders() {
    dom.chatLog
      .querySelectorAll(".chat-empty, .chat-loading, .start-chat-card")
      .forEach((element) => element.remove());
  }

  function renderFormattedText(container, text) {
    container.replaceChildren();
    const raw = String(text || "");
    const parts = raw.split(/(\*[^*\n]{1,300}\*)/g);
    for (const part of parts) {
      if (part.length >= 3 && part.startsWith("*") && part.endsWith("*")) {
        const em = document.createElement("em");
        em.className = "rp-action";
        em.textContent = part;
        container.append(em);
      } else if (part) {
        container.append(document.createTextNode(part));
      }
    }
  }

  function openLightbox(url, caption = "") {
    if (!dom.imageLightbox || !url) {
      return;
    }
    dom.lightboxImage.src = url;
    dom.lightboxCaption.textContent = caption || imageFilename({ url });
    dom.lightboxOpenLink.href = url;
    if (typeof dom.imageLightbox.showModal === "function") {
      dom.imageLightbox.showModal();
    } else {
      dom.imageLightbox.setAttribute("open", "");
    }
  }

  function closeLightbox() {
    if (!dom.imageLightbox) {
      return;
    }
    if (typeof dom.imageLightbox.close === "function") {
      dom.imageLightbox.close();
    } else {
      dom.imageLightbox.removeAttribute("open");
    }
  }

  function createMessageNode(role, text, messageId = null) {
    const message = makeElement("article", `message ${role}`);
    if (messageId !== null && messageId !== undefined) {
      message.dataset.messageId = String(messageId);
    }
    const avatarNode = makeElement("div", "avatar avatar-sm fallback");
    if (role === "assistant") {
      fillAvatar(avatarNode, activeCharacter);
    } else {
      avatarNode.textContent = "Y";
    }
    const bubble = makeElement("div", "message-bubble");
    const metaRow = makeElement("div", "message-meta");
    const metaLabel = makeElement(
      "span",
      "",
      role === "user" ? t("you") : activeCharacter?.name || t("character"),
    );
    metaRow.append(metaLabel);
    if (messageId !== null && messageId !== undefined) {
      const delBtn = makeElement("button", "message-delete", "×");
      delBtn.type = "button";
      delBtn.title = t("delete_message_title");
      delBtn.setAttribute("aria-label", t("delete_message_title"));
      delBtn.addEventListener("click", () => {
        deleteSingleMessage(messageId, message);
      });
      metaRow.append(delBtn);
    }
    const body = makeElement("div", "message-body");
    renderFormattedText(body, text);
    const now = new Date();
    const hh = String(now.getHours()).padStart(2, "0");
    const mm = String(now.getMinutes()).padStart(2, "0");
    const timeEl = makeElement(
      "div",
      "message-time",
      role === "user" ? `${hh}:${mm} ✓✓` : `${hh}:${mm}`,
    );
    bubble.append(metaRow, body, timeEl);
    message.append(avatarNode, bubble);
    return message;
  }

  async function deleteSingleMessage(messageId, node) {
    try {
      await api(`/api/messages/${messageId}`, { method: "DELETE" });
      node.remove();
    } catch (error) {
      appendSystem(error.message, "error");
    }
  }

  function appendMessage(role, text, { scroll = true, messageId = null } = {}) {
    const content = String(text || "").trim();
    if (!content) {
      return null;
    }

    removeChatPlaceholders();

    const message = createMessageNode(role, content, messageId);
    dom.chatLog.append(message);

    if (scroll) {
      scrollChat();
    }
    return message;
  }

  function updateStreamingBubble(delta) {
    if (!delta) {
      return;
    }
    hideTyping();
    removeChatPlaceholders();
    streamingText += delta;
    if (!streamingElement) {
      streamingElement = createMessageNode(
        "assistant",
        streamingText.trimStart(),
        null,
      );
      streamingElement.classList.add("streaming");
      dom.chatLog.append(streamingElement);
    } else {
      const body = streamingElement.querySelector(".message-body");
      if (body) {
        renderFormattedText(body, streamingText.trimStart());
      }
    }
    scrollChat();
  }

  function finalizeStreamingBubble(text, messageId) {
    hideTyping();
    if (streamingElement) {
      const el = streamingElement;
      streamingElement = null;
      streamingText = "";
      el.remove();
    }
    return appendMessage("assistant", text, { messageId });
  }

  function clearStreamingBubble() {
    if (streamingElement) {
      streamingElement.remove();
      streamingElement = null;
    }
    streamingText = "";
  }

  function findMessageElement(messageId) {
    if (messageId === null || messageId === undefined) {
      return null;
    }
    const wanted = String(messageId);
    return (
      Array.from(dom.chatLog.querySelectorAll(".message[data-message-id]"))
        .find((element) => element.dataset.messageId === wanted) || null
    );
  }

  function clearInlineImageSkeletons() {
    dom.chatLog
      .querySelectorAll(".chat-image-skeleton")
      .forEach((element) => element.remove());
  }

  function clearInlineImageSkeleton(messageId) {
    const message = findMessageElement(messageId);
    if (!message) {
      return;
    }
    message
      .querySelectorAll(".chat-image-skeleton")
      .forEach((element) => element.remove());
  }

  function showInlineImageSkeleton(messageId) {
    const message = findMessageElement(messageId);
    const body = message?.querySelector(".message-body");
    if (
      !body ||
      body.querySelector(".chat-image-skeleton") ||
      body.querySelector(".chat-message-image")
    ) {
      return;
    }
    const skeleton = makeElement("div", "chat-image-skeleton");
    skeleton.setAttribute("role", "status");
    skeleton.setAttribute("aria-label", t("rendering_scene"));
    skeleton.append(
      makeElement("span", "spinner"),
      makeElement("span", "", t("rendering_scene")),
    );
    body.append(skeleton);
  }

  function addInlineImage(messageId, data) {
    const message = findMessageElement(messageId);
    const url = normalizeImageUrl(data?.url);
    const body = message?.querySelector(".message-body");
    if (!body || !url) {
      return;
    }

    clearInlineImageSkeleton(messageId);
    let link = body.querySelector(".chat-message-image-link");
    let image = link?.querySelector(".chat-message-image");
    if (!link || !image) {
      body
        .querySelectorAll(".chat-message-image-link")
        .forEach((element) => element.remove());
      link = document.createElement("a");
      link.className = "chat-message-image-link";
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.setAttribute("aria-label", "Open generated scene in a new tab");
      image = document.createElement("img");
      image.className = "chat-message-image";
      image.loading = "lazy";
      image.decoding = "async";
      link.append(image);
      body.append(link);
    }

    link.href = url;
    link.onclick = (event) => {
      if (!event.ctrlKey && !event.metaKey && !event.shiftKey) {
        event.preventDefault();
        openLightbox(url, data.tags || imageFilename(data));
      }
    };
    image.src = url;
    image.alt = data.tags ? `Generated scene: ${data.tags}` : "Generated scene";
    image.onerror = () => {
      link.remove();
    };
  }

  function appendSystem(text, kind = "") {
    const content = String(text || "").trim();
    if (!content) {
      return;
    }
    removeChatPlaceholders();
    const message = makeElement(
      "div",
      `system-message${kind ? ` ${kind}` : ""}`,
      content,
    );
    dom.chatLog.append(message);
    scrollChat();
  }

  function showTyping() {
    if (typingElement) {
      return;
    }
    removeChatPlaceholders();

    const name = activeCharacter?.name || t("character");
    const message = makeElement("article", "message assistant typing");
    message.setAttribute("aria-label", t("is_writing", { name }));
    const avatarNode = makeElement("div", "avatar avatar-sm fallback");
    fillAvatar(avatarNode, activeCharacter);
    const bubble = makeElement("div", "message-bubble");
    const meta = makeElement(
      "div",
      "message-meta",
      t("is_writing", { name }),
    );
    const body = makeElement("div", "message-body typing-dots");
    for (let index = 0; index < 3; index += 1) {
      body.append(makeElement("span", ""));
    }
    bubble.append(meta, body);
    message.append(avatarNode, bubble);
    dom.chatLog.append(message);
    typingElement = message;
    scrollChat();
  }

  function hideTyping() {
    if (typingElement) {
      typingElement.remove();
      typingElement = null;
    }
  }

  function updateGalleryEmptyState() {
    dom.galleryEmpty.hidden = renderedImages > 0 || Boolean(loadingCard);
  }

  function finishImageLoading() {
    if (loadingCard) {
      loadingCard.remove();
      loadingCard = null;
    }
    const wrap = document.getElementById("genStatusWrap");
    const txt = document.getElementById("genStatusText");
    if (wrap) wrap.classList.remove("is-rendering");
    if (txt) txt.textContent = t("status_ready");
    updateGalleryEmptyState();
  }

  function resetGallery() {
    finishImageLoading();
    dom.galleryGrid.replaceChildren();
    imageUrls = new Set();
    renderedImages = 0;
    updateImageCount();
    updateGalleryEmptyState();
  }

  function showImageLoading() {
    finishImageLoading();
    const wrap = document.getElementById("genStatusWrap");
    const txt = document.getElementById("genStatusText");
    if (wrap) wrap.classList.add("is-rendering");
    if (txt) txt.textContent = t("status_rendering");

    const card = makeElement("div", "image-card skeleton-card");
    card.setAttribute("aria-label", t("rendering_scene"));
    card.append(makeElement("div", "skeleton"));

    const label = makeElement("div", "skeleton-label");
    label.append(
      makeElement("span", "spinner"),
      makeElement("span", "", t("rendering_scene")),
    );
    card.append(label);

    dom.galleryGrid.prepend(card);
    loadingCard = card;
    dom.galleryEmpty.hidden = true;
  }

  function imageFilename(data) {
    if (data.filename) {
      return String(data.filename);
    }
    const url = normalizeImageUrl(data.url);
    const lastPart = url.split("/").pop() || "scene.png";
    try {
      return decodeURIComponent(lastPart);
    } catch (error) {
      return lastPart;
    }
  }

  function addImage(data, { history = false } = {}) {
    const url = normalizeImageUrl(data?.url);
    if (!url || imageUrls.has(url)) {
      finishImageLoading();
      return;
    }

    finishImageLoading();
    imageUrls.add(url);
    renderedImages += 1;

    const card = makeElement("article", "image-card");
    if (data.tags) {
      card.title = data.tags;
    }

    const link = document.createElement("a");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.setAttribute("aria-label", "Open generated scene in a new tab");
    link.addEventListener("click", (event) => {
      if (!event.ctrlKey && !event.metaKey && !event.shiftKey) {
        event.preventDefault();
        openLightbox(url, data.tags || imageFilename(data));
      }
    });

    const image = document.createElement("img");
    image.src = url;
    image.alt = data.tags ? `Generated scene: ${data.tags}` : "Generated scene";
    image.loading = "lazy";
    image.decoding = "async";

    const meta = makeElement("div", "image-meta");
    meta.append(makeElement("span", "image-name", imageFilename(data)));

    link.append(image);
    card.append(link, meta);
    dom.galleryGrid.prepend(card);

    updateImageCount();
    updateGalleryEmptyState();
    if (!history) {
      dom.gallery.scrollTop = 0;
    }

    image.addEventListener("error", () => {
      card.remove();
      imageUrls.delete(url);
      renderedImages = Math.max(0, renderedImages - 1);
      updateImageCount();
      updateGalleryEmptyState();
      if (!history) {
        appendSystem("The generated image could not be loaded.", "error");
      }
    });
  }

  function showChatLoading(message) {
    clearChat();
    const wrapper = makeElement("div", "chat-loading");
    wrapper.append(
      makeElement("span", "spinner"),
      makeElement("span", "", message),
    );
    dom.chatLog.append(wrapper);
  }

  function showChatError(message, retry) {
    clearChat();
    const empty = makeElement("div", "chat-empty");
    empty.append(
      makeElement("h3", "", t("story_snag")),
      makeElement("p", "", message),
    );
    if (retry) {
      const button = makeElement("button", "primary-button", t("try_again"));
      button.type = "button";
      button.style.marginTop = "16px";
      button.addEventListener("click", retry);
      empty.append(button);
    }
    dom.chatLog.append(empty);
    setComposerEnabled(false);
  }

  function showNoCharacters() {
    activeCharacter = null;
    activeSessionId = null;
    stopSocket();
    clearActiveChat();
    updateChatHeader();
    resetGallery();
    setConnection("idle", "Idle");
    setComposerEnabled(false);

    clearChat();
    const empty = makeElement("div", "chat-empty");
    const orbit = makeElement("div", "empty-orbit");
    orbit.innerHTML =
      '<svg viewBox="0 0 24 24" width="28" height="28" fill="none"><path d="M12 3 4.5 7v10L12 21l7.5-4V7L12 3Z" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="m4.8 7.2 7.2 4 7.2-4M12 11.2V21" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>';
    empty.append(
      orbit,
      makeElement("h3", "", t("no_cast_title")),
      makeElement("p", "", t("no_cast_hint")),
    );
    const button = makeElement("button", "primary-button", t("create_character"));
    button.type = "button";
    button.style.marginTop = "16px";
    button.addEventListener("click", openCreateModal);
    empty.append(button);
    dom.chatLog.append(empty);
  }

  function showStartChatPanel(character) {
    clearChat();
    const card = makeElement("div", "start-chat-card");
    const avatar = makeElement("div", "avatar avatar-xl");
    fillAvatar(avatar, character);

    const scenario =
      character.initial_scenario ||
      character.description ||
      "A new story is waiting to be written.";
    const startButton = makeElement("button", "primary-button", t("start_new_chat"));
    startButton.type = "button";
    startButton.addEventListener("click", async () => {
      startButton.disabled = true;
      startButton.textContent = t("starting");
      await startNewChat();
    });

    card.append(
      avatar,
      makeElement("h3", "", t("start_story_with", { name: character.name })),
      makeElement("p", "", scenario),
      startButton,
    );
    dom.chatLog.append(card);
    setComposerEnabled(false);
  }

  function showSessionIntro(character) {
    clearChat();
    const empty = makeElement("div", "chat-empty");
    const avatar = makeElement("div", "avatar avatar-lg");
    fillAvatar(avatar, character);
    avatar.style.margin = "0 auto 10px";

    const scenario =
      character.initial_scenario ||
      character.description ||
      "The scene is ready.";
    empty.append(
      avatar,
      makeElement("h3", "", t("story_begins")),
      makeElement("p", "", scenario),
    );
    dom.chatLog.append(empty);
  }

  function renderMessages(messages) {
    hideTyping();
    clearChat();
    resetGallery();

    if (!messages.length) {
      if (activeCharacter) {
        showSessionIntro(activeCharacter);
      }
      return;
    }

    for (const message of messages) {
      if (message.role === "user" || message.role === "assistant") {
        appendMessage(message.role, message.content, {
          scroll: false,
          messageId: message.id,
        });
      }
      if (message.role === "assistant" && message.image_url) {
        addImage(
          { url: message.image_url, tags: "" },
          { history: true },
        );
        addInlineImage(message.id, {
          url: message.image_url,
          tags: "",
        });
      }
    }

    scrollChat();
  }

  function stopSocket({ resetBackoff = true } = {}) {
    if (reconnectTimer) {
      window.clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (resetBackoff) {
      reconnectAttempt = 0;
    }

    if (socket) {
      socket.shouldReconnect = false;
      const previous = socket;
      socket = null;
      try {
        previous.close(1000, "switching chat");
      } catch (error) {
        console.warn("Could not close previous WebSocket.", error);
      }
    }

    isConnected = false;
    setComposerEnabled(false);
    hideTyping();
    clearStreamingBubble();
    finishImageLoading();
    clearInlineImageSkeletons();
  }

  function scheduleReconnect(sessionId) {
    if (!activeSessionId || activeSessionId !== sessionId || reconnectTimer) {
      return;
    }

    reconnectAttempt += 1;
    const delay = Math.min(
      1000 * 2 ** Math.min(reconnectAttempt - 1, 3),
      10000,
    );
    setConnection("connecting", "reconnecting_in", { sec: Math.ceil(delay / 1000) });
    reconnectTimer = window.setTimeout(() => {
      reconnectTimer = null;
      if (activeSessionId === sessionId) {
        connectSocket(sessionId, {
          isReconnect: true,
          refreshOnConnect: true,
        });
      }
    }, delay);
  }

  function connectSocket(sessionId, options = {}) {
    stopSocket({ resetBackoff: !options.isReconnect });

    const ws = new WebSocket(
      `${WS_BASE}?session_id=${encodeURIComponent(sessionId)}`,
    );
    socket = ws;
    ws.shouldReconnect = true;
    ws.refreshOnConnect = Boolean(options.refreshOnConnect);

    setConnection("connecting", options.isReconnect ? "reconnecting" : "connecting");

    ws.addEventListener("open", () => {
      if (socket !== ws) {
        return;
      }
      // The server sends "connected" only after it has loaded session history.
    });

    ws.addEventListener("message", (event) => {
      if (socket !== ws) {
        return;
      }
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (error) {
        console.warn("Ignoring malformed WebSocket message.", error);
        return;
      }
      if (data && typeof data === "object") {
        handleSocketMessage(data, ws);
      }
    });

    ws.addEventListener("close", () => {
      if (socket !== ws) {
        return;
      }

      socket = null;
      isConnected = false;
      setComposerEnabled(false);
      hideTyping();
      clearStreamingBubble();
      finishImageLoading();
      clearInlineImageSkeletons();
      updateGalleryEmptyState();

      if (ws.shouldReconnect && activeSessionId === sessionId) {
        setConnection("connecting", "disconnected");
        scheduleReconnect(sessionId);
      } else {
        setConnection("offline", "offline");
      }
    });

    ws.addEventListener("error", () => {
      if (socket === ws) {
        setConnection("connecting", "connection_error");
      }
    });
  }

  async function refreshCurrentMessages() {
    const sessionId = activeSessionId;
    const version = selectionVersion;
    if (!sessionId) {
      return;
    }

    try {
      const messages = await api(`/api/sessions/${sessionId}/messages`);
      if (
        version !== selectionVersion ||
        sessionId !== activeSessionId
      ) {
        return;
      }
      renderMessages(messages);
    } catch (error) {
      appendSystem(`Could not refresh the chat: ${error.message}`, "error");
    }
  }

  function handleSocketMessage(data, ws) {
    switch (data.type) {
      case "connected":
        isConnected = true;
        reconnectAttempt = 0;
        setConnection("online", "online");
        setComposerEnabled(true);
        dom.messageInput.focus();
        if (ws.refreshOnConnect) {
          ws.refreshOnConnect = false;
          setComposerEnabled(false);
          refreshCurrentMessages().finally(() => {
            if (socket === ws && isConnected) {
              setComposerEnabled(true);
            }
          });
        }
        break;

      case "status":
        if (data.status === "generating") {
          clearStreamingBubble();
          showTyping();
        }
        break;

      case "chat_delta":
        updateStreamingBubble(data.delta);
        break;

      case "chat":
        finalizeStreamingBubble(data.message, data.message_id);
        break;

      case "tags_ready":
        if (data.tags) {
          console.log("Danbooru tags:", data.tags);
          appendSystem(t("scene_tags", { tags: data.tags }), "tags");
        }
        break;

      case "image_generating":
        showImageLoading();
        showInlineImageSkeleton(data.message_id);
        break;

      case "image_ready":
        addImage(data);
        addInlineImage(data.message_id, data);
        break;

      case "image_error":
        finishImageLoading();
        clearInlineImageSkeleton(data.message_id);
        updateGalleryEmptyState();
        appendSystem(data.message || "Image generation failed.", "error");
        break;

      case "tags_error":
        hideTyping();
        appendSystem(data.message || "The prompt maker failed.", "error");
        break;

      case "session_required":
        ws.shouldReconnect = false;
        isConnected = false;
        setComposerEnabled(false);
        setConnection("offline", "session_unavailable");
        appendSystem(
          data.message || "This chat session is no longer available.",
          "error",
        );
        break;

      case "error":
        hideTyping();
        clearStreamingBubble();
        if (FATAL_SOCKET_CODES.has(data.code)) {
          ws.shouldReconnect = false;
          isConnected = false;
          setComposerEnabled(false);
          setConnection("offline", "session_unavailable");
        }
        appendSystem(data.message || "Something went wrong.", "error");
        break;

      case "pong":
        break;

      default:
        break;
    }
  }

  async function loadCharacters() {
    setSidebarStatus(t("loading_cast"));
    dom.characterList.replaceChildren();

    try {
      const data = await api("/api/characters");
      if (!Array.isArray(data)) {
        throw new Error("The character list was not valid.");
      }
      characters = data;
      setSidebarStatus("");
      renderCharacterList();
      return characters;
    } catch (error) {
      characters = [];
      renderCharacterList();
      setSidebarStatus(`Could not load characters: ${error.message}`, true);
      throw error;
    }
  }

  async function selectCharacter(characterId, preferredSessionId = null) {
    const character = characters.find((entry) => entry.id === characterId);
    if (!character) {
      return;
    }

    const version = ++selectionVersion;
    activeCharacter = character;
    activeSessionId = null;
    characterSessions = [];
    resetComposerInput();
    stopSocket();
    setConnection("idle", "idle");
    updateChatHeader();
    renderCharacterList();
    resetGallery();
    showChatLoading(t("loading_sessions"));
    setComposerEnabled(false);
    saveActiveChat(character.id, null);

    try {
      const sessions = await api(`/api/characters/${character.id}/sessions`);
      if (version !== selectionVersion) {
        return;
      }
      characterSessions = Array.isArray(sessions) ? sessions : [];

      let session = null;
      if (preferredSessionId !== null && preferredSessionId !== undefined) {
        session =
          characterSessions.find(
            (entry) => String(entry.id) === String(preferredSessionId),
          ) || null;
      }
      if (!session && characterSessions.length) {
        session = characterSessions[0];
      }

      if (!session) {
        setConnection("idle", "no_active_chat");
        showStartChatPanel(character);
        return;
      }

      await openSession(character, session, version);
    } catch (error) {
      if (version !== selectionVersion) {
        return;
      }
      setConnection("offline", "error");
      showChatError(
        `Could not load ${character.name}'s sessions: ${error.message}`,
        () => selectCharacter(character.id, preferredSessionId),
      );
    }
  }

  async function openSession(character, session, version) {
    if (version !== selectionVersion) {
      return;
    }

    activeCharacter = character;
    activeSessionId = session.id;
    stopSocket();
    updateChatHeader();
    renderCharacterList();
    resetGallery();
    showChatLoading(t("loading_conversation"));
    setComposerEnabled(false);
    setConnection("connecting", "loading_chat");

    try {
      const messages = await api(`/api/sessions/${session.id}/messages`);
      if (
        version !== selectionVersion ||
        activeSessionId !== session.id
      ) {
        return;
      }
      renderMessages(messages);
      saveActiveChat(character.id, session.id);
      connectSocket(session.id);
    } catch (error) {
      if (version !== selectionVersion) {
        return;
      }
      setConnection("offline", "error");
      showChatError(
        `Could not load this conversation: ${error.message}`,
        () => openSession(character, session, version),
      );
    }
  }

  async function startNewChat() {
    const character = activeCharacter;
    if (!character) {
      return;
    }

    const version = ++selectionVersion;
    dom.newChatButton.disabled = true;
    resetComposerInput();
    stopSocket();
    activeSessionId = null;
    updateChatHeader();
    setComposerEnabled(false);
    resetGallery();
    showChatLoading(t("creating_chat"));
    setConnection("connecting", "starting_chat");

    try {
      const session = await api(
        `/api/characters/${character.id}/sessions`,
        { method: "POST" },
      );
      if (version !== selectionVersion || activeCharacter?.id !== character.id) {
        return;
      }
      characterSessions = [
        { ...session, message_count: 0 },
        ...characterSessions,
      ];
      await openSession(character, session, version);
    } catch (error) {
      if (version !== selectionVersion) {
        return;
      }
      setConnection("offline", "error");
      showChatError(
        `Could not start a new chat: ${error.message}`,
        startNewChat,
      );
    } finally {
      dom.newChatButton.disabled = false;
    }
  }

  async function deleteActiveSession() {
    if (!activeCharacter || !activeSessionId) {
      return;
    }
    if (!window.confirm(t("delete_chat_confirm"))) {
      return;
    }
    const deletedId = activeSessionId;
    try {
      await api(`/api/sessions/${deletedId}`, { method: "DELETE" });
    } catch (error) {
      appendSystem(error.message, "error");
      return;
    }
    await selectCharacter(activeCharacter.id, null);
  }

  function resizeInput() {
    dom.messageInput.style.height = "auto";
    dom.messageInput.style.height = `${Math.min(
      dom.messageInput.scrollHeight,
      150,
    )}px`;
  }

  function sendCurrentMessage() {
    let message = dom.messageInput.value.trim();
    if (!message) {
      return;
    }
    if (photoMode && !/\/photo\b/i.test(message)) {
      message = `/photo ${message}`;
    }

    if (
      !activeSessionId ||
      !isConnected ||
      !socket ||
      socket.readyState !== WebSocket.OPEN
    ) {
      appendSystem(t("not_connected_err"), "error");
      return;
    }

    appendMessage("user", message);

    try {
      socket.send(JSON.stringify({ type: "chat", message }));
    } catch (error) {
      appendSystem(t("send_failed_err"), "error");
      socket.close();
      return;
    }

    photoMode = false;
    dom.photoToggleButton.classList.remove("is-active");
    dom.photoToggleButton.setAttribute("aria-pressed", "false");
    dom.messageInput.value = "";
    updateComposerPlaceholder();
    resizeInput();
    dom.messageInput.focus();
  }

  function showModalError(message) {
    dom.modalError.textContent = message;
    dom.modalError.hidden = !message;
  }

  function setModalMode(character) {
    const isEdit = Boolean(character);
    dom.characterModalEyebrow.textContent = isEdit
      ? t("edit_cast_member")
      : t("new_cast_member");
    dom.createCharacterTitle.textContent = isEdit
      ? t("edit_character")
      : t("create_character");
  }

  function setCreating(value) {
    creatingCharacter = value;
    dom.submitCharacter.disabled = value;
    dom.closeCreateModal.disabled = value;
    dom.cancelCreate.disabled = value;
    dom.createCharacterForm
      .querySelectorAll("input, textarea")
      .forEach((field) => {
        field.disabled = value;
      });
    dom.submitCharacterLabel.textContent = value
      ? editingCharacter
        ? t("saving")
        : t("creating")
      : editingCharacter
        ? t("save_changes")
        : t("create_character_btn");
  }

  function openCreateModal() {
    editingCharacter = null;
    dom.createCharacterForm.reset();
    showModalError("");
    resetAvatarPreview();
    setModalMode(null);
    setCreating(false);

    if (typeof dom.createCharacterModal.showModal === "function") {
      dom.createCharacterModal.showModal();
    } else {
      dom.createCharacterModal.setAttribute("open", "");
    }

    window.setTimeout(() => dom.characterName.focus(), 30);
  }

  function openEditCharacterModal(character) {
    editingCharacter = character;
    dom.createCharacterForm.reset();
    showModalError("");
    resetAvatarPreview();
    dom.characterName.value = character.name || "";
    dom.characterDescription.value = character.description || "";
    dom.characterScenario.value = character.initial_scenario || "";
    fillAvatar(dom.avatarPreview, character);
    setModalMode(character);
    setCreating(false);

    if (typeof dom.createCharacterModal.showModal === "function") {
      dom.createCharacterModal.showModal();
    } else {
      dom.createCharacterModal.setAttribute("open", "");
    }

    window.setTimeout(() => dom.characterName.focus(), 30);
  }

  async function deleteCharacter(character) {
    const confirmed = window.confirm(
      t("delete_character_confirm", { name: character.name }),
    );
    if (!confirmed) {
      return;
    }

    const wasActive = activeCharacter?.id === character.id;
    try {
      await api(`/api/characters/${character.id}`, { method: "DELETE" });
    } catch (error) {
      setSidebarStatus(
        `Could not delete ${character.name}: ${error.message}`,
        true,
      );
      return;
    }

    if (wasActive) {
      activeCharacter = null;
      activeSessionId = null;
      characterSessions = [];
      stopSocket();
      resetGallery();
      clearActiveChat();
      clearChat();
      updateChatHeader();
      setConnection("idle", "idle");
      setComposerEnabled(false);
    }

    try {
      await loadCharacters();
      if (!characters.length) {
        showNoCharacters();
        return;
      }
      if (wasActive) {
        await selectCharacter(characters[0].id);
      } else {
        renderCharacterList();
      }
    } catch (error) {
      setConnection("offline", "offline");
      setSidebarStatus(
        `Character was deleted, but the cast could not be refreshed: ${error.message}`,
        true,
      );
    }
  }

  function closeCreateModal() {
    if (creatingCharacter) {
      return;
    }
    if (typeof dom.createCharacterModal.close === "function") {
      dom.createCharacterModal.close();
    } else {
      dom.createCharacterModal.removeAttribute("open");
      editingCharacter = null;
      setModalMode(null);
      resetAvatarPreview();
      dom.createCharacterForm.reset();
      showModalError("");
    }
  }

  async function submitCharacterForm(event) {
    event.preventDefault();
    if (creatingCharacter) {
      return;
    }

    const name = dom.characterName.value.trim();
    if (!name) {
      showModalError(t("name_required"));
      dom.characterName.focus();
      return;
    }

    const avatarFile = dom.characterAvatar.files?.[0] || null;
    if (avatarFile && avatarFile.size > MAX_AVATAR_BYTES) {
      showModalError(t("avatar_too_large"));
      return;
    }

    showModalError("");
    setCreating(true);

    const wasEditing = Boolean(editingCharacter);
    const editingId = wasEditing ? editingCharacter.id : null;
    const preferredSessionId =
      wasEditing && activeCharacter?.id === editingId ? activeSessionId : null;

    try {
      let avatarUrl = wasEditing ? editingCharacter.avatar_url || "" : "";
      if (avatarFile) {
        const formData = new FormData();
        formData.append("file", avatarFile);
        const upload = await api("/api/upload_avatar", {
          method: "POST",
          body: formData,
        });
        avatarUrl = upload?.avatar_url || avatarUrl;
      }

      const savedCharacter = await api(
        wasEditing
          ? `/api/characters/${editingId}`
          : "/api/characters",
        {
          method: wasEditing ? "PUT" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name,
            description: dom.characterDescription.value.trim(),
            initial_scenario: dom.characterScenario.value.trim(),
            avatar_url: avatarUrl,
          }),
        },
      );

      setCreating(false);
      if (typeof dom.createCharacterModal.close === "function") {
        dom.createCharacterModal.close();
      } else {
        dom.createCharacterModal.removeAttribute("open");
        editingCharacter = null;
        setModalMode(null);
      }

      try {
        await loadCharacters();
        await selectCharacter(
          savedCharacter.id,
          wasEditing ? preferredSessionId : null,
        );
      } catch (refreshError) {
        setConnection("offline", "Offline");
        showChatError(
          `Character ${wasEditing ? "saved" : "created"}, but the cast could not be refreshed: ${refreshError.message}. Refresh the page to see it.`,
        );
      }
    } catch (error) {
      showModalError(error.message);
      setCreating(false);
    }
  }

  async function openMemoryModal() {
    if (!activeSessionId) {
      return;
    }
    dom.memoryError.hidden = true;
    dom.memoryError.textContent = "";
    dom.memorySummaryInput.value = "";
    if (typeof dom.memoryModal.showModal === "function") {
      dom.memoryModal.showModal();
    } else {
      dom.memoryModal.setAttribute("open", "");
    }
    try {
      const payload = await api(`/api/sessions/${activeSessionId}/memory`);
      dom.memorySummaryInput.value = payload?.summary || "";
    } catch (error) {
      dom.memoryError.textContent = error.message;
      dom.memoryError.hidden = false;
    }
  }

  function closeMemoryModal() {
    if (typeof dom.memoryModal.close === "function") {
      dom.memoryModal.close();
    } else {
      dom.memoryModal.removeAttribute("open");
    }
  }

  async function saveMemoryForm(event) {
    event.preventDefault();
    if (!activeSessionId) {
      return;
    }
    dom.memoryError.hidden = true;
    dom.saveMemoryButton.disabled = true;
    try {
      await api(`/api/sessions/${activeSessionId}/memory`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          summary: dom.memorySummaryInput.value.trim(),
        }),
      });
      closeMemoryModal();
      appendSystem(t("memory_saved"), "tags");
    } catch (error) {
      dom.memoryError.textContent = error.message;
      dom.memoryError.hidden = false;
    } finally {
      dom.saveMemoryButton.disabled = false;
    }
  }

  async function bootstrap() {
    try {
      const cfg = await api("/api/ui-config");
      const hasSavedLang = Boolean(localStorage.getItem(UI_LANG_KEY));
      if (!hasSavedLang && (cfg?.ui_language === "ru" || cfg?.ui_language === "en")) {
        uiLang = cfg.ui_language;
      }
      const modelBadge = document.getElementById("modelBadge");
      const setModelEl = document.getElementById("settingsModelName");
      const setTaggerEl = document.getElementById("settingsTaggerName");
      if (modelBadge) {
        modelBadge.textContent = `Model: ${cfg?.rp_model_name || "Local LLM"}`;
      }
      if (setModelEl) {
        setModelEl.textContent = cfg?.rp_model_name || "Local LLM (KoboldCpp)";
      }
      if (setTaggerEl) {
        setTaggerEl.textContent = cfg?.tagger_model_name || "Prompt Tagger (llama-server)";
      }
    } catch (error) {
      // ignore if optional config endpoint fails
    }
    applyStaticTranslations();

    try {
      await loadCharacters();
      if (!characters.length) {
        showNoCharacters();
        return;
      }

      const saved = readActiveChat();
      const savedCharacter =
        saved &&
        characters.find((character) => character.id === saved.characterId);
      const target = savedCharacter || characters[0];
      const preferredSession =
        savedCharacter && saved ? saved.sessionId : null;
      await selectCharacter(target.id, preferredSession);
    } catch (error) {
      setConnection("offline", "offline");
      showChatError(
        "Could not load the local cast. Make sure the server is running.",
        bootstrap,
      );
    }
  }

  function setupEvents() {
    if (dom.themeToggle) {
      dom.themeToggle.addEventListener("click", () => {
        const nextIndex = (THEMES.indexOf(uiTheme) + 1) % THEMES.length;
        applyTheme(THEMES[nextIndex]);
        try {
          localStorage.setItem(UI_THEME_KEY, uiTheme);
        } catch (error) {
          // ignore
        }
      });
    }

    if (dom.closeLightbox) {
      dom.closeLightbox.addEventListener("click", closeLightbox);
    }
    if (dom.imageLightbox) {
      dom.imageLightbox.addEventListener("click", (event) => {
        if (event.target === dom.imageLightbox) {
          closeLightbox();
        }
      });
    }

    dom.langToggle.addEventListener("click", () => {
      uiLang = uiLang === "ru" ? "en" : "ru";
      try {
        localStorage.setItem(UI_LANG_KEY, uiLang);
      } catch (error) {
        // ignore
      }
      applyStaticTranslations();
    });

    dom.photoToggleButton.addEventListener("click", () => {
      if (dom.photoToggleButton.disabled) {
        return;
      }
      photoMode = !photoMode;
      dom.photoToggleButton.classList.toggle("is-active", photoMode);
      dom.photoToggleButton.setAttribute("aria-pressed", String(photoMode));
      updateComposerPlaceholder();
      dom.messageInput.focus();
    });

    dom.sessionSelect.addEventListener("change", () => {
      if (!activeCharacter) {
        return;
      }
      const nextId = Number(dom.sessionSelect.value);
      const found = characterSessions.find((s) => s.id === nextId);
      if (found && found.id !== activeSessionId) {
        const version = ++selectionVersion;
        openSession(activeCharacter, found, version).catch((error) => {
          console.error("Failed to switch session.", error);
        });
      }
    });

    dom.memoryButton.addEventListener("click", () => {
      openMemoryModal();
    });
    dom.closeMemoryModal.addEventListener("click", closeMemoryModal);
    dom.cancelMemoryButton.addEventListener("click", closeMemoryModal);
    dom.clearMemoryButton.addEventListener("click", () => {
      dom.memorySummaryInput.value = "";
      dom.memorySummaryInput.focus();
    });
    dom.memoryForm.addEventListener("submit", saveMemoryForm);
    dom.memoryModal.addEventListener("click", (event) => {
      if (event.target === dom.memoryModal) {
        closeMemoryModal();
      }
    });

    dom.deleteChatButton.addEventListener("click", () => {
      deleteActiveSession().catch((error) => {
        console.error("Could not delete session.", error);
      });
    });

    dom.chatForm.addEventListener("submit", (event) => {
      event.preventDefault();
      sendCurrentMessage();
    });

    dom.messageInput.addEventListener("input", resizeInput);
    dom.messageInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        dom.chatForm.requestSubmit();
      }
    });

    dom.openCreateModal.addEventListener("click", openCreateModal);
    dom.closeCreateModal.addEventListener("click", closeCreateModal);
    dom.cancelCreate.addEventListener("click", closeCreateModal);
    dom.createCharacterForm.addEventListener("submit", submitCharacterForm);
    dom.characterAvatar.addEventListener("change", () => {
      previewAvatarFile(dom.characterAvatar.files?.[0] || null);
    });
    dom.newChatButton.addEventListener("click", () => {
      startNewChat().catch((error) => {
        console.error("Could not start a new chat.", error);
      });
    });

    dom.createCharacterModal.addEventListener("close", () => {
      editingCharacter = null;
      if (creatingCharacter) {
        setCreating(false);
      }
      dom.createCharacterForm.reset();
      showModalError("");
      resetAvatarPreview();
      setModalMode(null);
    });

    dom.createCharacterModal.addEventListener("cancel", (event) => {
      if (creatingCharacter) {
        event.preventDefault();
      }
    });

    dom.createCharacterModal.addEventListener("click", (event) => {
      if (event.target === dom.createCharacterModal) {
        closeCreateModal();
      }
    });

    window.addEventListener("online", () => {
      if (
        activeSessionId &&
        !socket &&
        !reconnectTimer &&
        !isConnected
      ) {
        connectSocket(activeSessionId, {
          isReconnect: true,
          refreshOnConnect: true,
        });
      }
    });

    window.addEventListener("beforeunload", () => {
      if (socket) {
        socket.shouldReconnect = false;
        socket.close();
      }
    });
  }

  function setupKoboldExtras() {
    const navBtns = Array.from(document.querySelectorAll("#sidebarNav .nav-item"));
    const pill = document.getElementById("navActivePill");
    const overlays = Array.from(document.querySelectorAll(".stage-overlay"));
    const badge = document.getElementById("showcaseBadge");

    function selectNav(key) {
      let activeIdx = 0;
      navBtns.forEach((btn, idx) => {
        const match = btn.dataset.nav === key;
        btn.classList.toggle("is-active", match);
        if (match) activeIdx = idx;
      });
      if (pill) {
        pill.style.transform = `translateY(${activeIdx * 48}px)`;
      }
      overlays.forEach((ov) => {
        ov.classList.toggle("is-open", ov.dataset.overlay === key);
      });
      if (badge) {
        badge.style.opacity = key === "chat" ? "1" : "0";
      }
    }

    navBtns.forEach((btn) =>
      btn.addEventListener("click", () => selectNav(btn.dataset.nav)),
    );

    // Clicking a character in Characters overlay cross-dissolves back to Chat showcase
    if (dom.characterList) {
      dom.characterList.addEventListener("click", (e) => {
        if (e.target.closest(".character-card")) {
          selectNav("chat");
        }
      });
    }

    // Emoji & quick RP action popover
    const emojiBtn = document.getElementById("emojiButton");
    const emojiPop = document.getElementById("emojiPopover");
    if (emojiBtn && emojiPop) {
      emojiBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        emojiPop.hidden = !emojiPop.hidden;
      });
      emojiPop.addEventListener("click", (e) => {
        const pick = e.target.closest("[data-emoji]");
        if (!pick || dom.messageInput.disabled) return;
        const val = pick.dataset.emoji;
        const sep = dom.messageInput.value && !dom.messageInput.value.endsWith(" ") ? " " : "";
        dom.messageInput.value += sep + val;
        resizeInput();
        dom.messageInput.focus();
        emojiPop.hidden = true;
      });
      document.addEventListener("click", () => {
        emojiPop.hidden = true;
      });
    }

    // Delicate glowing particle canvas
    const pCanvas = document.getElementById("particleCanvas");
    if (pCanvas) {
      const ctx = pCanvas.getContext("2d");
      const pts = Array.from({ length: 38 }, () => ({
        x: Math.random(),
        y: Math.random(),
        r: 1 + Math.random() * 2.1,
        vx: (Math.random() - 0.5) * 0.00018,
        vy: -0.00012 - Math.random() * 0.00022,
        a: 0.25 + Math.random() * 0.55,
      }));
      function drawParticles() {
        const w = (pCanvas.width = window.innerWidth);
        const h = (pCanvas.height = window.innerHeight);
        ctx.clearRect(0, 0, w, h);
        for (const p of pts) {
          p.x += p.vx;
          p.y += p.vy;
          if (p.y < -0.02) { p.y = 1.02; p.x = Math.random(); }
          if (p.x < -0.02) p.x = 1.02;
          if (p.x > 1.02) p.x = -0.02;
          const g = ctx.createRadialGradient(p.x * w, p.y * h, 0, p.x * w, p.y * h, p.r * 4.2);
          g.addColorStop(0, `rgba(216, 180, 254, ${p.a})`);
          g.addColorStop(1, "rgba(139, 92, 246, 0)");
          ctx.fillStyle = g;
          ctx.beginPath();
          ctx.arc(p.x * w, p.y * h, p.r * 4.2, 0, Math.PI * 2);
          ctx.fill();
        }
        requestAnimationFrame(drawParticles);
      }
      requestAnimationFrame(drawParticles);
    }
  }

  setupEvents();
  setupKoboldExtras();
  bootstrap();
})();
