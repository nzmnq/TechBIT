// Small DOM helpers. h() and svg() build nodes, patch() updates the page in place.

const SVG_NS = "http://www.w3.org/2000/svg";

function fill(node, attrs, children) {
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    node.setAttribute(name, value === true ? "" : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false || child === "") continue;
    node.append(child.nodeType ? child : String(child));
  }
  return node;
}

/** h("p.note", { id: "x" }, "text", node). Strings become text, so a name from the server is never markup. */
export function h(spec, attrs, ...children) {
  const [tag, ...classes] = spec.split(".");
  const node = document.createElement(tag);
  if (classes.length) node.className = classes.join(" ");
  return fill(node, attrs, children);
}

export function svg(tag, attrs, ...children) {
  return fill(document.createElementNS(SVG_NS, tag), attrs, children);
}

/** Pairs the same thing before and after a change, so the browser can move it instead of redrawing it. */
export function sameThing(node, name) {
  node.style.setProperty("view-transition-name", name);
  return node;
}

const keyOf = (node) => (node.nodeType === Node.ELEMENT_NODE ? node.getAttribute("data-key") : null);

function morph(old, fresh) {
  if (old.nodeName !== fresh.nodeName || keyOf(old) !== keyOf(fresh)) {
    old.replaceWith(fresh);
    return;
  }
  if (old.nodeType !== Node.ELEMENT_NODE) {
    if (old.data !== fresh.data) old.data = fresh.data;
    return;
  }
  // A form that a person is filling in and the chart look after their own content
  if (old.hasAttribute("data-own") && fresh.hasAttribute("data-own")) return;

  for (const { name } of [...old.attributes]) {
    if (!fresh.hasAttribute(name)) old.removeAttribute(name);
  }
  for (const { name, value } of [...fresh.attributes]) {
    if (old.getAttribute(name) === value) continue;
    // The content policy forbids style attributes, but not changes made through the style object
    if (name === "style") old.style.cssText = fresh.style.cssText;
    else old.setAttribute(name, value);
  }
  morphChildren(old, fresh);
}

function morphChildren(old, fresh) {
  const keyed = new Map();
  for (const node of old.childNodes) {
    if (keyOf(node) !== null) keyed.set(keyOf(node), node);
  }
  let cursor = old.firstChild;
  for (const next of [...fresh.childNodes]) {
    const key = keyOf(next);
    let match = null;
    if (key !== null) {
      match = keyed.get(key) || null;
      keyed.delete(key);
    } else {
      match = cursor;
      while (match && (keyOf(match) !== null || match.nodeName !== next.nodeName)) match = match.nextSibling;
    }
    if (!match) {
      old.insertBefore(next, cursor);
      continue;
    }
    if (match === cursor) cursor = cursor.nextSibling;
    else old.insertBefore(match, cursor);
    morph(match, next);
  }
  while (cursor) {
    const extra = cursor;
    cursor = cursor.nextSibling;
    extra.remove();
  }
}

/** Makes the content of `host` equal to `content` and keeps nodes that did not change: focus, hover and typed text survive. */
export function patch(host, ...content) {
  const active = document.activeElement;
  const inside = active !== host && host.contains(active);
  const fields = [...host.querySelectorAll('input[id]:not([type="file"])')];
  morphChildren(host, h("div", null, ...content));
  // A truck that turns from yellow to red gets another card. What a person was typing there moves along.
  const successor = (old) => (old.id && !host.contains(old) ? document.getElementById(old.id) : null);
  for (const field of fields) {
    const next = successor(field);
    if (next) next.value = field.value;
  }
  if (!inside || active === document.activeElement) return;
  // When the button itself is gone, the next Tab goes on from the headline and not from the end of the page
  const target = host.contains(active) ? active : successor(active) || host.querySelector("h1");
  if (target) target.focus({ preventScroll: true });
}

const ICONS = {
  phone: "M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 5a2 2 0 0 1 2-2Z",
  pin: "M12 21s7-6.2 7-11a7 7 0 1 0-14 0c0 4.8 7 11 7 11ZM14.5 10a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z",
  forward: "m9 5 7 7-7 7",
  back: "m15 5-7 7 7 7",
  plus: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  close: "m5 5 14 14M19 5 5 19",
};

export function icon(name) {
  return svg("svg", { class: "icon", viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[name] }));
}
