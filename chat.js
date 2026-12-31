async function fetchApi(path, init) {
  return window.nyayaFetch(path, init);
}
let isWaiting = false;

const sidebar = document.getElementById("sidebar");
const sidebarToggle = document.getElementById("sidebarToggle");
const sidebarClose = document.getElementById("sidebarClose");
const welcomeState = document.getElementById("welcomeState");
const messagesList = document.getElementById("messagesList");
const typingIndicator = document.getElementById("typingIndicator");
const userInput = document.getElementById("userInput");
const sendBtn = document.getElementById("sendBtn");
const messagesArea = document.getElementById("messagesArea");
const langSelect = document.getElementById("langSelect");
const clearChat = document.getElementById("clearChat");
const attachBtn = document.getElementById("attachBtn");
const chatHistoryEl = document.getElementById("chatHistory");
const historySyncStatus = document.getElementById("historySyncStatus");
const attachmentStatus = document.getElementById("attachmentStatus");
const inputDisclaimer = document.querySelector(".input-disclaimer");
const micBtn = document.getElementById("micBtn");

let currentAttachment = null;
let sessions = [];
let activeSessionId = null;
let persistenceQueue = Promise.resolve();
let isHistoryReady = false;
let historyReadyPromise = Promise.resolve();

const attachmentInput = document.createElement("input");
attachmentInput.type = "file";
attachmentInput.accept = ".txt,.md,text/plain,text/markdown";
attachmentInput.style.display = "none";
document.body.appendChild(attachmentInput);

const attachmentBar = document.createElement("div");
attachmentBar.className = "attachment-bar hidden";
if (attachmentStatus) attachmentStatus.insertAdjacentElement("afterend", attachmentBar);
else if (inputDisclaimer) inputDisclaimer.insertAdjacentElement("afterend", attachmentBar);

document.querySelector(".nav")?.classList.add("solid");

sidebarToggle?.addEventListener("click", () => sidebar.classList.toggle("open"));
sidebarClose?.addEventListener("click", () => sidebar.classList.remove("open"));

document.getElementById("newChatBtn")?.addEventListener("click", () => {
  startNewSession();
  sidebar.classList.remove("open");
});
const newChatButton = document.getElementById("newChatBtn");
if (newChatButton) newChatButton.disabled = true;

clearChat?.addEventListener("click", () => {
  const session = getActiveSession();
  if (!session) return;
  session.messages = [];
  session.title = "New conversation";
  session.updatedAt = Date.now();
  saveSessions();
  renderHistory();
  renderActiveSession();
});

userInput?.addEventListener("input", () => {
  userInput.style.height = "auto";
  userInput.style.height = Math.min(userInput.scrollHeight, 130) + "px";
  sendBtn.disabled = !userInput.value.trim();
});

userInput?.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    if (!sendBtn.disabled) doSend();
  }
});

sendBtn?.addEventListener("click", doSend);
attachBtn?.addEventListener("click", () => attachmentInput.click());

attachmentInput.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const textFile = /\.(txt|md)$/i.test(file.name);
  if (!textFile) {
    if (attachmentStatus) attachmentStatus.textContent = "Only .txt and .md files can be attached.";
    e.target.value = "";
    return;
  }
  if (file.size > 64 * 1024) {
    if (attachmentStatus) attachmentStatus.textContent = "Text attachments must be 64 KB or smaller.";
    e.target.value = "";
    return;
  }
  let text;
  try {
    text = await file.text();
  } catch {
    if (attachmentStatus) attachmentStatus.textContent = "Could not read that text file.";
    e.target.value = "";
    return;
  }
  if (!text.trim()) {
    if (attachmentStatus) attachmentStatus.textContent = "That text file is empty.";
    e.target.value = "";
    return;
  }
  const excerpt = text.slice(0, 5_000);
  const info = {
    name: file.name,
    type: file.type || "text/plain",
    size: file.size,
    excerpt,
  };
  if (attachmentStatus) {
    attachmentStatus.textContent = text.length > excerpt.length
      ? "Only the first 5,000 characters of this attachment will be included."
      : "";
  }
  setAttachment(info);
  e.target.value = "";
});

document.querySelectorAll(".topic-chip, .suggestion-card").forEach((btn) => {
  btn.addEventListener("click", () => {
    const q = btn.dataset.q;
    if (!q) return;
    userInput.value = q;
    sendBtn.disabled = false;
    doSend();
    sidebar.classList.remove("open");
  });
});

const tp = new URLSearchParams(location.search).get("topic");
if (tp) {
  const map = {
    labour: "What are my rights as a worker under Indian labour law?",
    consumer: "How do I file a consumer court complaint in India?",
    women: "What legal protections do women have under Indian law?",
    constitution: "What are my fundamental rights under the Indian Constitution?",
    schemes: "What government welfare schemes am I eligible for?",
    property: "What are my rights as a tenant in India?",
  };
  if (map[tp]) {
    setTimeout(() => {
      void historyReadyPromise.then(() => {
        userInput.value = map[tp];
        sendBtn.disabled = false;
        doSend();
      });
    }, 700);
  }
}

historyReadyPromise = initializeHistory();

function readCurrentUser() {
  try {
    return JSON.parse(localStorage.getItem("nyayamithra_user") || "null");
  } catch {
    return null;
  }
}

function historyStorageKey() {
  const user = readCurrentUser();
  const email = (user?.email || "guest").trim().toLowerCase();
  return `nyayamithra_chat_sessions_${email}`;
}

function loadSessions() {
  try {
    const raw = JSON.parse(localStorage.getItem(historyStorageKey()) || "[]");
    return Array.isArray(raw) ? raw : [];
  } catch {
    return [];
  }
}

function saveSessions() {
  const session = getActiveSession();
  if (sessionStorage.getItem("nyayamithra_access_token")) {
    if (session) {
      const snapshot = JSON.parse(JSON.stringify(session));
      persistenceQueue = persistenceQueue.then(() => persistSession(snapshot));
    }
  } else {
    localStorage.setItem(historyStorageKey(), JSON.stringify(sessions));
  }
}

async function persistSession(session) {
  try {
    const response = await fetchApi(`/api/conversations/${encodeURIComponent(session.id)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: session.title || "New conversation",
        messages: session.messages,
      }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.detail || "Conversation could not be saved.");
    }
    if (historySyncStatus) historySyncStatus.textContent = "Saved to your account";
  } catch (error) {
    if (historySyncStatus) {
      historySyncStatus.textContent = error instanceof Error
        ? `History sync failed: ${error.message}`
        : "History sync failed. Check your connection.";
    }
  }
}

function createSession(initialTitle = "New conversation") {
  return {
    id: `s_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    title: initialTitle,
    createdAt: Date.now(),
    updatedAt: Date.now(),
    messages: [],
  };
}

async function initializeHistory() {
  const hasSession = Boolean(sessionStorage.getItem("nyayamithra_access_token"));
  sessions = hasSession ? [] : loadSessions();
  if (hasSession) {
    try {
      const response = await fetchApi("/api/conversations");
      if (response.status === 401) {
        sessionStorage.removeItem("nyayamithra_access_token");
        localStorage.removeItem("nyayamithra_user");
        sessions = loadSessions();
      } else if (!response.ok) {
        throw new Error("Could not load saved conversations.");
      } else {
        const data = await response.json();
        sessions = (data.conversations || []).map((item) => ({
          id: item.id,
          title: item.title,
          createdAt: item.createdAt,
          updatedAt: item.updatedAt,
          messages: [],
        }));
        if (historySyncStatus) historySyncStatus.textContent = "History sync is on";
      }
    } catch (error) {
      if (historySyncStatus) {
        historySyncStatus.textContent = error instanceof Error
          ? error.message
          : "Could not load saved conversations.";
      }
    }
  }
  const requestedSessionId = new URLSearchParams(location.search).get("conversation");
  if (requestedSessionId && sessions.some((item) => item.id === requestedSessionId)) {
    activeSessionId = requestedSessionId;
  }
  if (!sessions.length) {
    const first = createSession();
    sessions.push(first);
    activeSessionId = first.id;
    saveSessions();
  } else {
    const latest = [...sessions].sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0))[0];
    activeSessionId = latest?.id || null;
  }
  if (activeSessionId && sessionStorage.getItem("nyayamithra_access_token")) {
    await loadRemoteSession(activeSessionId);
  }
  renderHistory();
  renderActiveSession();
  isHistoryReady = true;
  if (newChatButton) newChatButton.disabled = false;
  sendBtn.disabled = !userInput.value.trim();
}

async function loadRemoteSession(sessionId) {
  try {
    const response = await fetchApi(`/api/conversations/${encodeURIComponent(sessionId)}`);
    if (!response.ok) throw new Error("Could not load this conversation.");
    const conversation = await response.json();
    const index = sessions.findIndex((item) => item.id === sessionId);
    if (index !== -1) sessions[index] = conversation;
  } catch (error) {
    if (historySyncStatus) {
      historySyncStatus.textContent = error instanceof Error
        ? error.message
        : "Could not load this conversation.";
    }
  }
}

function getActiveSession() {
  return sessions.find((s) => s.id === activeSessionId) || null;
}

function startNewSession() {
  const session = createSession();
  sessions.unshift(session);
  activeSessionId = session.id;
  saveSessions();
  renderHistory();
  renderActiveSession();
}

function touchSession(session) {
  session.updatedAt = Date.now();
  sessions = [session, ...sessions.filter((s) => s.id !== session.id)];
}

function titleFromMessage(text) {
  const t = String(text || "").trim().replace(/\s+/g, " ");
  if (!t) return "New conversation";
  return t.length > 56 ? `${t.slice(0, 56)}...` : t;
}

function renderHistory() {
  if (!chatHistoryEl) return;
  const ordered = [...sessions].sort((a, b) => (b.updatedAt || 0) - (a.updatedAt || 0));
  chatHistoryEl.innerHTML = ordered
    .map((s) => {
      const cls = s.id === activeSessionId ? "history-item active" : "history-item";
      return `<div class="${cls}" data-id="${esc(s.id)}">
        <button type="button" class="history-open">${esc(s.title || "New conversation")}</button>
        <button type="button" class="history-delete" aria-label="Delete conversation">×</button>
      </div>`;
    })
    .join("");

  chatHistoryEl.querySelectorAll(".history-open").forEach((button) => {
    button.addEventListener("click", () => {
      activeSessionId = button.closest(".history-item").dataset.id;
      void (async () => {
        if (sessionStorage.getItem("nyayamithra_access_token")) {
          await loadRemoteSession(activeSessionId);
        }
        renderHistory();
        renderActiveSession();
        sidebar.classList.remove("open");
      })();
    });
  });
  chatHistoryEl.querySelectorAll(".history-delete").forEach((button) => {
    button.addEventListener("click", () => {
      void deleteSession(button.closest(".history-item").dataset.id);
    });
  });
}

async function deleteSession(sessionId) {
  const session = sessions.find((item) => item.id === sessionId);
  if (!session || !window.confirm("Delete this conversation permanently?")) return;

  if (sessionStorage.getItem("nyayamithra_access_token")) {
    try {
      const response = await fetchApi(`/api/conversations/${encodeURIComponent(sessionId)}`, {
        method: "DELETE",
      });
      if (!response.ok) {
        const errorBody = await response.json().catch(() => ({}));
        throw new Error(errorBody.detail || "Could not delete this conversation.");
      }
    } catch (error) {
      if (historySyncStatus) {
        historySyncStatus.textContent = error instanceof Error
          ? error.message
          : "Could not delete this conversation.";
      }
      return;
    }
  }

  sessions = sessions.filter((item) => item.id !== sessionId);
  let createdNewSession = false;
  if (activeSessionId === sessionId) {
    if (sessions.length) activeSessionId = sessions[0].id;
    else {
      const newSession = createSession();
      sessions.push(newSession);
      activeSessionId = newSession.id;
      createdNewSession = true;
    }
  }
  saveSessions();
  if (sessionStorage.getItem("nyayamithra_access_token") && !createdNewSession) {
    await loadRemoteSession(activeSessionId);
  }
  renderHistory();
  renderActiveSession();
}

function renderActiveSession() {
  const session = getActiveSession();
  messagesList.innerHTML = "";
  if (!session || !session.messages.length) {
    welcomeState.classList.remove("hidden");
    return;
  }

  welcomeState.classList.add("hidden");
  session.messages.forEach((m) => {
    if (m.role === "user") {
      addUserMsg(m.display || m.content, m.time);
    } else {
      addBotMsg(m.payload || { answer: m.content, laws_cited: [], suggested_actions: [], confidence: 0 }, m.time);
    }
  });
  scrollBottom();
}

function buildApiHistory(session) {
  return session.messages
    .filter((m) => m.role === "user" || m.role === "assistant")
    .map((m) => ({ role: m.role, content: m.content }))
    .slice(-10);
}

function doSend() {
  if (!isHistoryReady) {
    if (historySyncStatus) historySyncStatus.textContent = "Loading conversation history…";
    return;
  }
  const text = userInput.value.trim();
  if (!text || isWaiting) return;
  userInput.value = "";
  userInput.style.height = "auto";
  sendBtn.disabled = true;

  const payload = buildPayloadText(text);
  const display = currentAttachment ? `${text}\n\n[Attachment: ${currentAttachment.name}]` : text;
  sendMessage(payload, display);
  setAttachment(null);
}

async function sendMessage(text, displayText = text) {
  let session = getActiveSession();
  if (!session) {
    startNewSession();
    session = getActiveSession();
    if (!session) return;
  }

  welcomeState.classList.add("hidden");
  isWaiting = true;

  addUserMsg(displayText);
  session.messages.push({
    role: "user",
    content: text,
    display: displayText,
    time: Date.now(),
  });
  if (!session.messages || session.messages.length === 1) {
    session.title = titleFromMessage(displayText);
  }
  touchSession(session);
  saveSessions();
  renderHistory();

  typingIndicator.classList.remove("hidden");
  scrollBottom();

  try {
    const res = await fetchApi("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: text,
        language: langSelect.value,
        history: buildApiHistory(session),
      }),
    });
    if (!res.ok) {
      const errorBody = await res.json().catch(() => ({}));
      throw new Error(errorBody.detail || errorBody.message || "The legal assistant is unavailable.");
    }

    const data = await res.json();
    typingIndicator.classList.add("hidden");
    addBotMsg(data);

    session.messages.push({
      role: "assistant",
      content: data.answer,
      payload: data,
      time: Date.now(),
    });
  } catch (error) {
    typingIndicator.classList.add("hidden");
    addErrorMsg(error instanceof Error ? error.message : "The legal assistant is unavailable.");
  }

  touchSession(session);
  saveSessions();
  renderHistory();
  isWaiting = false;
  sendBtn.disabled = !userInput.value.trim();
  scrollBottom();
}

function addUserMsg(text, timeMs = Date.now()) {
  const row = document.createElement("div");
  row.className = "message-row user";
  const time = new Date(timeMs).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
  row.innerHTML = `
    <div class="msg-avatar user">USER</div>
    <div class="msg-body">
      <div class="msg-bubble">${esc(text)}</div>
      <div class="msg-meta">${time}</div>
    </div>`;
  messagesList.appendChild(row);
}

function addBotMsg(d, timeMs = Date.now()) {
  const row = document.createElement("div");
  row.className = "message-row bot";
  const time = new Date(timeMs).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
  const answer = esc(d.answer || "").replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>").replace(/\n/g, "<br>");
  const laws = d.laws_cited?.length
    ? `<div class="law-citations">${d.laws_cited.map((l) => `<span class="law-pill">LAW ${esc(l)}</span>`).join("")}</div>`
    : "";
  const actions = d.suggested_actions?.length
    ? `<div class="msg-actions">${d.suggested_actions
        .map((a) => {
          const cls = a.type === "document" ? "fire" : "";
          const href = a.type === "document" ? `document.html?template=${a.template}` : "aid.html";
          const icon = a.type === "document" ? "DOC" : "AID";
          return `<a href="${href}" class="msg-action-btn ${cls}">${icon} ${esc(a.label)}</a>`;
        })
        .join("")}</div>`
    : "";
  const conf = d.confidence ? `<span style="color:var(--teal)"> - ${Math.round(d.confidence * 100)}%</span>` : "";
  row.innerHTML = `
    <div class="msg-avatar bot">LAW</div>
    <div class="msg-body">
      <div class="msg-bubble">${answer}${laws}${actions}</div>
      <div class="msg-meta">${time} - NyayaMithra${conf}</div>
    </div>`;
  messagesList.appendChild(row);
}

function addErrorMsg(message) {
  const row = document.createElement("div");
  row.className = "message-row bot";
  const body = document.createElement("div");
  body.className = "msg-body";
  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  bubble.setAttribute("role", "alert");
  bubble.textContent = `${message} Your question is still in this conversation; please retry when the service is available.`;
  body.appendChild(bubble);
  row.appendChild(body);
  messagesList.appendChild(row);
}

function scrollBottom() {
  setTimeout(() => {
    messagesArea.scrollTop = messagesArea.scrollHeight;
  }, 60);
}

function esc(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function setAttachment(fileInfo) {
  currentAttachment = fileInfo;
  if (!attachmentBar) return;
  if (!fileInfo) {
    attachmentBar.classList.add("hidden");
    attachmentBar.innerHTML = "";
    if (attachmentStatus) attachmentStatus.textContent = "";
    return;
  }
  attachmentBar.classList.remove("hidden");
  attachmentBar.innerHTML = `
    <span class="attachment-name">${esc(fileInfo.name)}</span>
    <span class="attachment-size">${formatSize(fileInfo.size)}</span>
    <button type="button" class="attachment-remove" title="Remove attachment">Remove</button>
  `;
  attachmentBar.querySelector(".attachment-remove")?.addEventListener("click", () => setAttachment(null), { once: true });
}

function buildPayloadText(message) {
  if (!currentAttachment) return message;
  const extra = [
    "[Attached file metadata]",
    `File name: ${currentAttachment.name}`,
    `File type: ${currentAttachment.type}`,
    `File size: ${currentAttachment.size} bytes`,
  ];
  if (currentAttachment.excerpt) {
    extra.push("File excerpt:");
    extra.push(currentAttachment.excerpt);
  }
  return `${message}\n\n${extra.join("\n")}`;
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

const RECOG_LANG_MAP = {
  en: "en-IN",
  as: "hi-IN",
  bn: "bn-IN",
  brx: "hi-IN",
  doi: "hi-IN",
  gu: "gu-IN",
  hi: "hi-IN",
  kn: "kn-IN",
  ks: "ur-IN",
  kok: "hi-IN",
  mai: "hi-IN",
  ml: "ml-IN",
  mni: "bn-IN",
  mr: "mr-IN",
  ne: "hi-IN",
  or: "hi-IN",
  pa: "pa-IN",
  sa: "hi-IN",
  sat: "hi-IN",
  sd: "ur-IN",
  ta: "ta-IN",
  te: "te-IN",
  ur: "ur-IN",
};

if ("SpeechRecognition" in window || "webkitSpeechRecognition" in window) {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const recog = new SR();
  recog.continuous = false;
  recog.interimResults = true;
  let recording = false;

  recog.onresult = (e) => {
    userInput.value = [...e.results].map((r) => r[0].transcript).join("");
    userInput.style.height = "auto";
    userInput.style.height = Math.min(userInput.scrollHeight, 130) + "px";
    sendBtn.disabled = !userInput.value.trim();
  };

  recog.onend = () => {
    recording = false;
    micBtn?.classList.remove("recording");
  };

  micBtn?.addEventListener("click", () => {
    if (recording) {
      recog.stop();
      return;
    }
    recog.lang = RECOG_LANG_MAP[langSelect.value] || "en-IN";
    try {
      recog.start();
      recording = true;
      micBtn?.classList.add("recording");
    } catch {
      recog.lang = "en-IN";
      try {
        recog.start();
        recording = true;
        micBtn?.classList.add("recording");
      } catch {}
    }
  });
} else if (micBtn) {
  micBtn.disabled = true;
  micBtn.title = "Voice input not supported in this browser";
}
