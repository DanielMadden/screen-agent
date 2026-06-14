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

function locatorCandidates(element) {
  const label = labelFor(element);
  const candidates = [];
  if (element.id) candidates.push({ strategy: "id", value: `#${CSS.escape(element.id)}`, score: 0.95 });
  const testId = element.getAttribute("data-testid") || element.getAttribute("data-test");
  if (testId) candidates.push({ strategy: "test-id", value: testId, score: 0.95 });
  const role = element.getAttribute("role") || element.tagName.toLowerCase();
  if (role && label) candidates.push({ strategy: "role-name", role, name: label, score: 0.85 });
  if (label) candidates.push({ strategy: "label", value: label, score: 0.7 });
  candidates.push({ strategy: "css", value: cssSelector(element), score: element.id ? 0.9 : 0.55 });
  return candidates.slice(0, 8);
}

function ancestry(element) {
  const path = [];
  let current = element.parentElement;
  while (current && current.nodeType === Node.ELEMENT_NODE && path.length < 4) {
    path.push({
      tag: current.tagName.toLowerCase(),
      id: current.id || null,
      role: current.getAttribute("role") || null,
      testId: current.getAttribute("data-testid") || current.getAttribute("data-test") || null
    });
    current = current.parentElement;
  }
  return path;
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
        id: element.id || null,
        testId: element.getAttribute("data-testid") || element.getAttribute("data-test") || null,
        locatorCandidates: locatorCandidates(element),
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

function elementSnapshot(element) {
  if (!element) return null;
  const rect = element.getBoundingClientRect();
  const style = window.getComputedStyle(element);
  return {
    label: labelFor(element),
    selector: cssSelector(element),
    tag: element.tagName.toLowerCase(),
    role: element.getAttribute("role") || element.tagName.toLowerCase(),
    id: element.id || null,
    classes: Array.from(element.classList).slice(0, 6),
    ariaLabel: element.getAttribute("aria-label") || null,
    title: element.getAttribute("title") || null,
    testId: element.getAttribute("data-testid") || element.getAttribute("data-test") || null,
    inputType: element.tagName.toLowerCase() === "input" ? element.getAttribute("type") || "text" : null,
    visible: style.visibility !== "hidden" && style.display !== "none" && rect.width > 0 && rect.height > 0,
    enabled: !element.disabled,
    inViewport: rect.bottom >= 0 && rect.right >= 0 && rect.top <= window.innerHeight && rect.left <= window.innerWidth,
    locatorCandidates: locatorCandidates(element),
    ancestry: ancestry(element),
    viewport: {
      width: window.innerWidth,
      height: window.innerHeight,
      devicePixelRatio: window.devicePixelRatio
    },
    scroll: {
      x: window.scrollX,
      y: window.scrollY
    },
    bounds: {
      x: rect.x,
      y: rect.y,
      width: rect.width,
      height: rect.height
    }
  };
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

async function reportCommandResult(command, result) {
  const payload = {
    action: command.action,
    command_id: command.command_id,
    artifact_requested: command.artifact_requested,
    selector: command.selector,
    target_url: command.target_url,
    target_title: command.target_title,
    target: command.target || null,
    clicked: result.clicked,
    element: result.element || null,
    error: result.error || null,
    reported_at: new Date().toISOString()
  };
  const body = JSON.stringify(payload);
  try {
    if (navigator.sendBeacon) {
      const blob = new Blob([body], { type: "application/json" });
      navigator.sendBeacon(`${BRIDGE_ORIGIN}/command-result`, blob);
    }
  } catch (_) {
    // Fall back to fetch below.
  }
  try {
    await fetch(`${BRIDGE_ORIGIN}/command-result`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      keepalive: true,
      body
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
      if (element) {
        const snapshot = elementSnapshot(element);
        await reportCommandResult(command, { clicked: true, element: snapshot });
        element.click();
      } else {
        await reportCommandResult(command, {
          clicked: false,
          error: "selector did not match an element"
        });
      }
    }
  } catch (_) {
    // Local bridge is optional and may not be running.
  }
}

setInterval(report, 1500);
setInterval(pollCommand, 500);
report();
