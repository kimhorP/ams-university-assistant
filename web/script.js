const API_BASE = window.API_BASE || "/api";
const STORAGE_KEY = "itc-assistant-chats";
const TITLE_MAX = 48;

const SUGGESTIONS = [
  "What courses do I take in Year 3 Semester 1?",
  "Tell me about the AMS curriculum in year 5",
  "What are the attendance regulations?",
  "Give me the statistics exercise files",
];

const BRAND_MARK = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="5" stroke="currentColor" stroke-width="1.8"/><path d="M12 1v6M12 17v6M1 12h6M17 12h6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`;
const TRASH_ICON = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>`;

const state = {
  chats: [],
  activeId: null,
  pending: null, // { chatId } while a request is in flight
  persist: true,
};

const el = {
  app: document.getElementById("app"),
  chatBox: document.getElementById("chat-box"),
  list: document.getElementById("chat-list"),
  form: document.getElementById("composer"),
  input: document.getElementById("user-input"),
  send: document.getElementById("send-btn"),
  newChat: document.getElementById("new-chat"),
  menu: document.getElementById("menu-btn"),
  scrim: document.getElementById("scrim"),
  title: document.getElementById("topbar-title"),
};

/* Storage */

function loadChats() {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveChats() {
  if (state.persist) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state.chats));
  }
}

function makeId() {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

function getChat(id) {
  return state.chats.find((chat) => chat.id === id) || null;
}

function activeChat() {
  return getChat(state.activeId);
}

/* Conversation actions */

function startNewChat() {
  state.activeId = null;
  closeNavOnMobile();
  renderAll();
  el.input.focus();
}

function openChat(id) {
  state.activeId = id;
  closeNavOnMobile();
  renderAll();
}

function deleteChat(id) {
  if (!window.confirm("Delete this conversation?")) return;
  state.chats = state.chats.filter((chat) => chat.id !== id);
  if (state.activeId === id) state.activeId = null;
  saveChats();
  renderAll();
}

function addMessage(chatId, message, placeholderNode = null) {
  const chat = getChat(chatId);
  if (!chat) return; // conversation was deleted while the request was in flight

  chat.messages.push(message);
  chat.updatedAt = Date.now();
  if (message.role === "user" && chat.messages.filter((m) => m.role === "user").length === 1) {
    chat.title = truncate(message.text, TITLE_MAX);
  }

  state.chats.sort((a, b) => b.updatedAt - a.updatedAt);
  saveChats();
  renderSidebar();

  if (state.activeId !== chatId) return;
  if (placeholderNode && placeholderNode.parentNode === el.chatBox) {
    placeholderNode.replaceWith(buildMessage(message));
  } else if (chat.messages.length === 1) {
    renderMessages();
  } else {
    el.chatBox.appendChild(buildMessage(message));
  }
  scrollToBottom();
  el.title.textContent = chat.title;
}

async function sendQuery(preset) {
  const text = (preset ?? el.input.value).trim();
  if (!text || state.pending) return;

  let chat = activeChat();
  if (!chat) {
    chat = { id: makeId(), title: "New chat", updatedAt: Date.now(), messages: [] };
    state.chats.unshift(chat);
    state.activeId = chat.id;
  }
  const chatId = chat.id;

  el.input.value = "";
  resizeInput();
  const bot = createBotPlaceholder();
  state.pending = { chatId, bot };
  el.send.disabled = true;
  addMessage(chatId, { role: "user", text });
  attachPending();

  let intent = null;
  try {
    const response = await fetch(`${API_BASE}/ask/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ query: text, thread_id: chatId }),
    });
    if (!response.ok || !response.body) {
      throw new Error(`HTTP error! status: ${response.status}`);
    }
    await readEventStream(response.body, (event, data) => {
      if (event === "meta") {
        intent = data.intent;
        bot.setIntent(intent);
      } else if (event === "token") {
        bot.append(data.text);
      } else if (event === "error") {
        throw new Error(data.message);
      }
    });
    finishRequest(chatId, { role: "bot", text: bot.text, intent });
  } catch (error) {
    console.error("Error:", error);
    const note = bot.text
      ? "\n\nThe response was interrupted. Please try again."
      : "I couldn't get an answer from the server. Make sure the backend is running, then try again.";
    finishRequest(chatId, { role: "bot", text: bot.text + note, intent });
  }
}

function finishRequest(chatId, message) {
  const placeholder = state.pending ? state.pending.bot.node : null;
  state.pending = null;
  el.send.disabled = false;
  addMessage(chatId, message, placeholder);
}

/* Rendering */

function renderAll() {
  renderSidebar();
  renderMessages();
  const chat = activeChat();
  el.title.textContent = chat ? chat.title : "ITC Info Assistant";
}

function renderSidebar() {
  el.list.innerHTML = "";

  if (state.chats.length === 0) {
    const empty = document.createElement("p");
    empty.className = "history-empty";
    empty.textContent = "No conversations yet";
    el.list.appendChild(empty);
    return;
  }

  const groups = new Map();
  state.chats.forEach((chat) => {
    const label = groupLabel(chat.updatedAt);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(chat);
  });

  groups.forEach((chats, label) => {
    const heading = document.createElement("p");
    heading.className = "group-label";
    heading.textContent = label;
    el.list.appendChild(heading);

    const list = document.createElement("ul");
    list.className = "chat-items";
    chats.forEach((chat) => list.appendChild(buildChatItem(chat)));
    el.list.appendChild(list);
  });
}

function buildChatItem(chat) {
  const item = document.createElement("li");
  item.className = "chat-item";
  if (chat.id === state.activeId) item.setAttribute("aria-current", "true");

  const open = document.createElement("button");
  open.type = "button";
  open.className = "chat-open";
  open.textContent = chat.title;
  open.addEventListener("click", () => openChat(chat.id));

  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "chat-delete";
  remove.setAttribute("aria-label", `Delete conversation: ${chat.title}`);
  remove.innerHTML = TRASH_ICON;
  remove.addEventListener("click", () => deleteChat(chat.id));

  item.append(open, remove);
  return item;
}

function renderMessages() {
  el.chatBox.innerHTML = "";
  const chat = activeChat();

  if (!chat || chat.messages.length === 0) {
    renderEmptyState();
  } else {
    chat.messages.forEach((message) => el.chatBox.appendChild(buildMessage(message)));
  }

  attachPending();
  scrollToBottom();
}

function attachPending() {
  if (!state.pending || state.pending.chatId !== state.activeId) return;
  el.chatBox.appendChild(state.pending.bot.node);
  scrollToBottom();
}

function buildMessage(message) {
  const wrap = document.createElement("div");

  if (message.role === "user") {
    wrap.className = "message user-message";
    wrap.textContent = message.text;
    return wrap;
  }

  wrap.className = "message bot-message";

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.innerHTML = BRAND_MARK;

  const content = document.createElement("div");
  content.className = "bot-content";

  if (message.intent) {
    const meta = document.createElement("p");
    meta.className = "bot-meta";
    meta.textContent = message.intent;
    content.appendChild(meta);
  }

  const body = document.createElement("div");
  body.className = "bot-body";
  body.innerHTML = formatBotMessage(escapeHtml(message.text));
  content.appendChild(body);

  wrap.append(avatar, content);
  return wrap;
}

function renderEmptyState() {
  const wrap = document.createElement("div");
  wrap.className = "empty-state";

  const title = document.createElement("h1");
  title.className = "empty-title";
  title.textContent = "How can I help you today?";

  const sub = document.createElement("p");
  sub.className = "empty-sub";
  sub.textContent = "Ask about courses, regulations, or downloadable files.";

  const list = document.createElement("ul");
  list.className = "suggestions";
  SUGGESTIONS.forEach((text) => {
    const li = document.createElement("li");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "suggestion-btn";
    btn.textContent = text;
    btn.addEventListener("click", () => sendQuery(text));
    li.appendChild(btn);
    list.appendChild(li);
  });

  wrap.append(title, sub, list);
  el.chatBox.appendChild(wrap);
}

/* Streaming */

function createBotPlaceholder() {
  const node = document.createElement("div");
  node.className = "message bot-message";
  node.innerHTML = `
    <div class="avatar">${BRAND_MARK}</div>
    <div class="bot-content">
      <div class="bot-body">
        <div class="typing-dots" aria-hidden="true"><span></span><span></span><span></span></div>
        <span class="sr-only">Assistant is typing</span>
      </div>
    </div>
  `;
  const content = node.querySelector(".bot-content");
  const body = node.querySelector(".bot-body");
  let text = "";
  let started = false;

  return {
    node,
    get text() {
      return text;
    },
    setIntent(intent) {
      if (!intent) return;
      const meta = document.createElement("p");
      meta.className = "bot-meta";
      meta.textContent = intent;
      content.insertBefore(meta, body);
    },
    append(chunk) {
      if (!started) {
        body.innerHTML = "";
        started = true;
      }
      text += chunk;
      body.textContent = text;
      scrollToBottom();
    },
  };
}

async function readEventStream(stream, onEvent) {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const parsed = parseSSEBlock(block);
      if (parsed) onEvent(parsed.event, parsed.data);
      boundary = buffer.indexOf("\n\n");
    }
  }
}

function parseSSEBlock(block) {
  let event = "message";
  const dataLines = [];
  block.split("\n").forEach((line) => {
    if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).replace(/^ /, ""));
    }
  });
  if (dataLines.length === 0) return null;
  return { event, data: JSON.parse(dataLines.join("\n")) };
}

function scrollToBottom() {
  el.chatBox.scrollTop = el.chatBox.scrollHeight;
}

/* Input */

function resizeInput() {
  el.input.style.height = "auto";
  const height = Math.min(el.input.scrollHeight, 200);
  el.input.style.height = `${height}px`;
  el.input.style.overflowY = el.input.scrollHeight > 200 ? "auto" : "hidden";
}

/* Navigation (sidebar) */

const isMobile = () => window.matchMedia("(max-width: 800px)").matches;

function toggleSidebar() {
  if (isMobile()) {
    el.app.classList.toggle("nav-open");
  } else {
    el.app.classList.toggle("nav-hidden");
  }
}

function closeNavOnMobile() {
  if (isMobile()) el.app.classList.remove("nav-open");
}

/* Helpers */

function groupLabel(timestamp) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const day = new Date(timestamp);
  day.setHours(0, 0, 0, 0);
  const days = Math.round((today - day) / 86400000);

  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days <= 7) return "Previous 7 days";
  return "Older";
}

function truncate(text, max) {
  return text.length > max ? `${text.slice(0, max - 1).trimEnd()}…` : text;
}

function escapeHtml(text) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatBotMessage(text) {
  // Extract "filename: url" lines into download cards first, linkifying only
  // the plain text around them. Linkifying up front would wrap the URL in an
  // <a> tag and break the card pattern.
  const pattern = /([^:\n]+):\s*(https?:\/\/[^\s<]+)/g;
  let out = "";
  let last = 0;
  let match;

  while ((match = pattern.exec(text)) !== null) {
    out += linkify(text.slice(last, match.index).trimEnd());
    out += `<div class="file-download"><span class="file-name">${match[1].trim()}</span><a href="${match[2]}" target="_blank" rel="noopener" class="download-link">Download</a></div>`;
    last = match.index + match[0].length;
  }

  out += linkify(text.slice(last).trim());
  return out;
}

function linkify(text) {
  return text.replace(
    /(https?:\/\/[^\s<]+)/g,
    '<a href="$1" target="_blank" rel="noopener">$1</a>'
  );
}

/* Wiring */

el.form.addEventListener("submit", (event) => {
  event.preventDefault();
  sendQuery();
});

el.input.addEventListener("input", resizeInput);
window.addEventListener("resize", resizeInput);
el.input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    el.form.requestSubmit();
  }
});

el.newChat.addEventListener("click", startNewChat);
el.menu.addEventListener("click", toggleSidebar);
el.scrim.addEventListener("click", closeNavOnMobile);

document.addEventListener("DOMContentLoaded", () => {
  state.persist = !new URLSearchParams(window.location.search).has("demo");

  if (state.persist) {
    state.chats = loadChats();
    state.activeId = null;
  } else {
    loadDemoConversation();
  }

  renderAll();
});

function loadDemoConversation() {
  const now = Date.now();
  const chat = {
    id: makeId(),
    title: "Statistics files",
    updatedAt: now,
    messages: [
      { role: "user", text: "What courses do I take in Year 3 Semester 1?" },
      {
        role: "bot",
        intent: "General Information",
        text: "Year 3, Semester 1 includes:\n\nStatistics\nObject-Oriented Programming\nMathematical Modeling\nIntroduction to Data Science\nDiscrete Mathematics\nOptimization\nFrench\nEnglish",
      },
      { role: "user", text: "Can I get the statistics exercise files?" },
      {
        role: "bot",
        intent: "Document Request",
        text:
          "You have requested the following files:\n\n" +
          "Statistics_Exercise_Week3.pdf: https://example.com/files/statistics_exercise_week3.pdf\n" +
          "Statistics_Exercise_Week4.pdf: https://example.com/files/statistics_exercise_week4.pdf\n\n" +
          "Please click on the links to download the files.",
      },
    ],
  };
  state.chats = [chat];
  state.activeId = chat.id;
}
