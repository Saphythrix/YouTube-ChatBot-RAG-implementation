const API_BASE = "http://127.0.0.1:8000";
const statusEl = document.getElementById("status");
const chatBox = document.getElementById("chat-box");
const inputEl = document.getElementById("question-input");
const sendBtn = document.getElementById("send-btn");

let currentVideoId = null;

function appendMessage(text, sender) {
  const div = document.createElement("div");
  div.className = `msg ${sender}`;
  div.textContent = text;
  chatBox.appendChild(div);
  chatBox.scrollTop = chatBox.scrollHeight;
}

async function init() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });

  // Enforce YouTube watch page only
  if (!tab || !tab.url || !tab.url.includes("youtube.com/watch")) {
    statusEl.textContent = "Open a YouTube video (youtube.com/watch) to use this extension.";
    return;
  }

  const urlParams = new URL(tab.url).searchParams;
  currentVideoId = urlParams.get("v");

  if (!currentVideoId) {
    statusEl.textContent = "Could not detect a valid YouTube video ID.";
    return;
  }

  statusEl.textContent = `Reading & indexing transcript (${currentVideoId})...`;

  try {
    const res = await fetch(`${API_BASE}/ingest`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ video_id: currentVideoId })
    });

    const data = await res.json();
    if (!res.ok) {
      statusEl.textContent = `Error: ${data.detail || "Failed to load transcript."}`;
      return;
    }

    statusEl.textContent = "Ready! Ask anything about this video.";
    inputEl.disabled = false;
    sendBtn.disabled = false;
    inputEl.focus();
  } catch (err) {
    statusEl.textContent = "Cannot connect to local Python server (port 8000).";
  }
}

async function sendQuestion() {
  const question = inputEl.value.trim();
  if (!question || !currentVideoId) return;

  appendMessage(question, "user");
  inputEl.value = "";
  inputEl.disabled = true;
  sendBtn.disabled = true;

  try {
    const res = await fetch(`${API_BASE}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ video_id: currentVideoId, question })
    });

    const data = await res.json();
    if (!res.ok) {
      appendMessage(`Error: ${data.detail}`, "bot");
    } else {
      appendMessage(data.answer, "bot");
    }
  } catch (err) {
    appendMessage("Error communicating with backend.", "bot");
  } finally {
    inputEl.disabled = false;
    sendBtn.disabled = false;
    inputEl.focus();
  }
}

sendBtn.addEventListener("click", sendQuestion);
inputEl.addEventListener("keypress", (e) => {
  if (e.key === "Enter") sendQuestion();
});

init();