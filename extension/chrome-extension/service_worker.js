const BRIDGE_ORIGIN = "http://127.0.0.1:8765";
const BRIDGE_HEADER_VALUE = "extension-v1";
const MAX_BODY_BYTES = 128 * 1024;
const ALLOWED_REQUESTS = new Map([
  ["GET /command", true],
  ["POST /command-result", true],
  ["POST /report", true]
]);

chrome.runtime.onInstalled.addListener(() => {});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (
    sender.id !== chrome.runtime.id
    || !sender.tab
    || !message
    || message.type !== "screen-agent-bridge-request"
  ) {
    return false;
  }

  const method = message.method === "POST" ? "POST" : "GET";
  let target;
  try {
    target = new URL(message.path, BRIDGE_ORIGIN);
  } catch (_) {
    sendResponse({ ok: false, error: "invalid bridge path" });
    return false;
  }
  if (
    target.origin !== BRIDGE_ORIGIN
    || !ALLOWED_REQUESTS.has(`${method} ${target.pathname}`)
  ) {
    sendResponse({ ok: false, error: "bridge route is not allowed" });
    return false;
  }

  const body = typeof message.body === "string" ? message.body : undefined;
  if (body && new TextEncoder().encode(body).byteLength > MAX_BODY_BYTES) {
    sendResponse({ ok: false, error: "bridge request is too large" });
    return false;
  }

  fetch(target.toString(), {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-Screen-Agent-Bridge": BRIDGE_HEADER_VALUE
    },
    ...(method === "POST" ? { body } : {})
  })
    .then(async (response) => {
      const payload = await response.json();
      sendResponse(response.ok
        ? { ok: true, status: response.status, payload }
        : { ok: false, status: response.status, error: payload.error || "bridge request failed" });
    })
    .catch(() => sendResponse({ ok: false, error: "local bridge is unavailable" }));
  return true;
});
