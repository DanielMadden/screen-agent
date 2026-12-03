let LAST_COMMAND_ID = null;

function bridgeRequest(path, options = {}) {
  return new Promise((resolve, reject) => {
    chrome.runtime.sendMessage({
      type: "screen-agent-bridge-request",
      path,
      method: options.method || "GET",
      body: options.body
    }, (response) => {
      if (chrome.runtime.lastError) {
        reject(new Error("local bridge extension is unavailable"));
        return;
      }
      if (!response?.ok) {
        reject(new Error(response?.error || "local bridge request failed"));
        return;
      }
      resolve(response.payload);
    });
  });
}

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
  const inputType = element instanceof HTMLInputElement
    ? (element.getAttribute("type") || "text").toLowerCase()
    : null;
  const safeValue = ["button", "submit", "reset"].includes(inputType)
    ? element.getAttribute("value")
    : null;
  const associatedLabel = element.labels && element.labels.length
    ? Array.from(element.labels).map((label) => label.textContent || "").join(" ")
    : null;
  const placeholder = element.getAttribute("placeholder");
  const name = element.getAttribute("name");
  const text = element.innerText || element.textContent;
  return (aria || associatedLabel || title || placeholder || name || safeValue || text || "")
    .trim()
    .replace(/\s+/g, " ")
    .slice(0, 160);
}

function isSubmitCapable(element) {
  if (!element) return false;
  if (element instanceof HTMLFormElement) return true;
  if (element instanceof HTMLButtonElement) {
    return (element.getAttribute("type") || "submit").toLowerCase() === "submit";
  }
  if (element instanceof HTMLInputElement) {
    return ["submit", "image"].includes((element.getAttribute("type") || "text").toLowerCase());
  }
  return false;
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
        inputType: element.tagName.toLowerCase() === "input"
          ? element.getAttribute("type") || "text"
          : null,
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
    await bridgeRequest("/report", {
      method: "POST",
      body: JSON.stringify({
        url: location.href,
        title: document.title,
        timestamp: new Date().toISOString(),
        last_command_id: LAST_COMMAND_ID,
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
    executed: Boolean(result.executed ?? result.clicked),
    clicked: Boolean(result.clicked),
    result_status: result.result_status || null,
    element: result.element || null,
    error: result.error || null,
    reported_at: new Date().toISOString()
  };
  const body = JSON.stringify(payload);
  try {
    await bridgeRequest("/command-result", {
      method: "POST",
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
    const command = await bridgeRequest(`/command?${params.toString()}`);
    const element = command.selector ? document.querySelector(command.selector) : null;
    const needsElement = ["click", "type", "select", "press", "submit"].includes(command.action);
    if (needsElement && !element) {
      await reportCommandResult(command, {
        executed: false,
        result_status: "missing-selector",
        error: "selector did not match an element"
      });
      return;
    }
    const snapshot = elementSnapshot(element);
    switch (command.action) {
      case "click":
        if (isSubmitCapable(element) && !command.allow_consequential) {
          await reportCommandResult(command, {
            executed: false,
            result_status: "consequential-approval-required",
            error: "target is submission-capable"
          });
          break;
        }
        await reportCommandResult(command, {
          executed: true,
          clicked: true,
          result_status: "clicked",
          element: snapshot
        });
        element.click();
        break;
      case "type": {
        const editable = element instanceof HTMLInputElement
          || element instanceof HTMLTextAreaElement
          || element.isContentEditable;
        if (!editable) {
          await reportCommandResult(command, {
            executed: false,
            result_status: "invalid-target",
            error: "target is not editable"
          });
          break;
        }
        element.focus();
        if (element.isContentEditable) {
          element.textContent = command.value;
        } else {
          const prototype = element instanceof HTMLTextAreaElement
            ? HTMLTextAreaElement.prototype
            : HTMLInputElement.prototype;
          Object.getOwnPropertyDescriptor(prototype, "value").set.call(element, command.value);
        }
        element.dispatchEvent(new InputEvent("input", {
          bubbles: true,
          inputType: "insertText",
          data: null
        }));
        element.dispatchEvent(new Event("change", { bubbles: true }));
        await reportCommandResult(command, {
          executed: true,
          result_status: "typed",
          element: snapshot
        });
        break;
      }
      case "select": {
        if (!(element instanceof HTMLSelectElement)) {
          await reportCommandResult(command, {
            executed: false,
            result_status: "invalid-target",
            error: "target is not a select"
          });
          break;
        }
        const option = Array.from(element.options).find(
          (item) => item.value === command.value || item.text === command.value
        );
        if (!option) {
          await reportCommandResult(command, {
            executed: false,
            result_status: "missing-option",
            error: "option not found"
          });
          break;
        }
        element.value = option.value;
        element.dispatchEvent(new Event("input", { bubbles: true }));
        element.dispatchEvent(new Event("change", { bubbles: true }));
        await reportCommandResult(command, {
          executed: true,
          result_status: "selected",
          element: snapshot
        });
        break;
      }
      case "scroll":
        if (command.selector && element) {
          element.scrollIntoView({ behavior: "instant", block: "center" });
        } else {
          window.scrollBy({
            top: command.direction === "up" ? -command.pixels : command.pixels,
            behavior: "instant"
          });
        }
        await reportCommandResult(command, {
          executed: true,
          result_status: "scrolled",
          element: snapshot
        });
        break;
      case "press": {
        if (command.key === "Enter" && !command.allow_consequential) {
          await reportCommandResult(command, {
            executed: false,
            result_status: "consequential-approval-required",
            error: "Enter may submit a form"
          });
          break;
        }
        element.focus();
        const keydown = new KeyboardEvent("keydown", {
          key: command.key,
          bubbles: true,
          cancelable: true
        });
        element.dispatchEvent(keydown);
        if (!keydown.defaultPrevented && command.key === "Enter") element.click();
        element.dispatchEvent(new KeyboardEvent("keyup", {
          key: command.key,
          bubbles: true
        }));
        await reportCommandResult(command, {
          executed: true,
          result_status: "pressed",
          element: snapshot
        });
        break;
      }
      case "navigate":
        await reportCommandResult(command, { executed: true, result_status: "navigating" });
        location.assign(command.destination_url);
        break;
      case "submit": {
        const form = element instanceof HTMLFormElement
          ? element
          : element.form || element.closest("form");
        if (!form) {
          await reportCommandResult(command, {
            executed: false,
            result_status: "missing-form",
            error: "target has no form"
          });
          break;
        }
        await reportCommandResult(command, {
          executed: true,
          result_status: "submitted",
          element: snapshot
        });
        const submitter = element instanceof HTMLButtonElement || element instanceof HTMLInputElement
          ? element
          : undefined;
        form.requestSubmit(submitter);
        break;
      }
    }
    // Refresh the bridge immediately after a mutation so the next
    // observe/decide cycle sees the post-action page instead of waiting for
    // the periodic report. Navigation reports from the newly loaded page.
    if (command.action !== "navigate") {
      LAST_COMMAND_ID = command.command_id;
      await report();
    }
  } catch (_) {
    // Local bridge is optional and may not be running.
  }
}

setInterval(report, 1500);
setInterval(pollCommand, 500);
report();
