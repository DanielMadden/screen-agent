const BRIDGE_ORIGIN = "http://127.0.0.1:8765";

function cssSelector(element) {
  if (element.id) {
    return `#${CSS.escape(element.id)}`;
  }
  const parts = [];
  let current = element;
  while (current && current.nodeType === Node.ELEMENT_NODE && parts.length < 5) {
    let part = current.nodeName.toLowerCase();
    if (current.classList.length > 0) {
      part += `.${CSS.escape(current.classList[0])}`;
    }
    const parent = current.parentElement;
    if (parent) {
      const siblings = Array.from(parent.children).filter((child) => child.nodeName === current.nodeName);
      if (siblings.length > 1) {
        part += `:nth-of-type(${siblings.indexOf(current) + 1})`;
      }
    }
    parts.unshift(part);
    current = parent;
  }
  return parts.join(" > ");
}

function labelFor(element) {
  const aria = element.getAttribute("aria-label");
  const title = element.getAttribute("title");
  const value = element.getAttribute("value");
  const text = element.innerText || element.textContent;
  return (aria || title || value || text || "").trim().replace(/\s+/g, " ").slice(0, 160);
}

function isCandidate(element) {
  const tag = element.tagName.toLowerCase();
  const role = element.getAttribute("role");
  const interactiveTags = ["a", "button", "input", "select", "textarea", "summary"];
  if (interactiveTags.includes(tag)) return true;
  if (["button", "link", "checkbox", "menuitem", "tab"].includes(role)) return true;
  if (element.tabIndex >= 0) return true;
  return false;
}

function collectCandidates() {
  return Array.from(document.querySelectorAll("a,button,input,select,textarea,summary,[role],[tabindex]"))
    .filter(isCandidate)
    .map((element) => {
      const rect = element.getBoundingClientRect();
      return {
        label: labelFor(element),
        selector: cssSelector(element),
        tag: element.tagName.toLowerCase(),
        role: element.getAttribute("role") || element.tagName.toLowerCase(),
        bounds: {
          x: rect.x,
          y: rect.y,
          width: rect.width,
          height: rect.height
        }
      };
    })
    .filter((item) => item.label && item.bounds.width > 0 && item.bounds.height > 0)
    .slice(0, 400);
}

async function report() {
  try {
    await fetch(`${BRIDGE_ORIGIN}/report`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: location.href,
        title: document.title,
        timestamp: new Date().toISOString(),
        candidates: collectCandidates()
      })
    });
  } catch (_) {
    // Local bridge is optional and may not be running.
  }
}

async function pollCommand() {
  try {
    const params = new URLSearchParams({
      url: location.href,
      title: document.title
    });
    const response = await fetch(`${BRIDGE_ORIGIN}/command?${params.toString()}`);
    const command = await response.json();
    if (command.action === "click" && command.selector) {
      const element = document.querySelector(command.selector);
      if (element) element.click();
    }
  } catch (_) {
    // Local bridge is optional and may not be running.
  }
}

setInterval(report, 1500);
setInterval(pollCommand, 500);
report();
