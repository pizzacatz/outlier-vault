// Background service worker — handles localhost requests cleanly without page CSP issues.

const DEFAULT_ENDPOINT = "http://127.0.0.1:3847";

async function getConfig() {
  const stored = await chrome.storage.local.get(["endpoint", "token"]);
  return {
    endpoint: (stored.endpoint || DEFAULT_ENDPOINT).replace(/\/+$/, ""),
    token: stored.token || "",
  };
}

async function postLocal(path, payload) {
  const { endpoint, token } = await getConfig();
  const headers = { "Content-Type": "application/json" };
  if (token) headers["X-Vault-Token"] = token;

  const resp = await fetch(`${endpoint}${path}`, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
  });
  const data = await resp.json().catch(() => ({ ok: false, error: `HTTP ${resp.status}` }));
  if (!resp.ok) {
    return { ok: false, error: data.error || `HTTP ${resp.status}` };
  }
  return data;
}

async function checkHealth() {
  const { endpoint } = await getConfig();
  try {
    const resp = await fetch(`${endpoint}/health`);
    return await resp.json();
  } catch (err) {
    return { ok: false, error: "Clipper server offline (run `outlier-vault serve`)" };
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message.type === "HEALTH") {
    checkHealth().then(sendResponse);
    return true;
  }
  if (message.type === "SAVE_CLIP") {
    postLocal("/clip", message.payload).then(sendResponse);
    return true;
  }
  if (message.type === "SAVE_BATCH") {
    postLocal("/clips/batch", message.payload).then(sendResponse);
    return true;
  }
  return false;
});
