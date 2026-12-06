/* ictdesigntools.draw: optional interactivity for drawings written with to_svg(interactive=True).
 *
 * Parts that carry a Meta id (data-id) become focusable and selectable:
 *   - hover or focus marks a part with the class "is-hover", and any element on the page with
 *     data-draw-ref="<id>" (a table row, a list item) with "is-linked", and the other way round;
 *   - click, Enter or Space selects a part ("is-selected") and the <svg> fires a bubbling
 *     "draw:select" CustomEvent with detail {id, kind, data} (null detail when cleared);
 *     Escape clears the selection;
 *   - with data-draw-zoom on the <svg>, the wheel zooms about the pointer, dragging pans and a
 *     double click resets the view.
 * Nothing is styled here: style .is-hover, .is-selected and .is-linked in the page's CSS.
 * No dependencies and no inline code, so it runs under a strict Content-Security-Policy.
 * Drawings added later (e.g. by htmx) are picked up on "htmx:load", or call ictDraw.init(svg).
 */
(function () {
  "use strict";

  function partData(el) {
    const data = {};
    for (const [key, value] of Object.entries(el.dataset)) {
      if (key !== "id" && key !== "kind") data[key] = value;
    }
    return { id: el.dataset.id, kind: el.dataset.kind || "", data };
  }

  function refs(id) {
    return document.querySelectorAll(`[data-draw-ref="${CSS.escape(id)}"]`);
  }

  function mark(svg, id, on) {
    svg.querySelectorAll(`[data-id="${CSS.escape(id)}"]`).forEach((el) => el.classList.toggle("is-hover", on));
    refs(id).forEach((el) => el.classList.toggle("is-linked", on));
  }

  function select(svg, part) {
    const current = svg.querySelector(".is-selected");
    if (!current && !part) return; // nothing to clear
    if (current) current.classList.remove("is-selected");
    if (current) current.setAttribute("aria-pressed", "false");
    const same = part && current === part;
    if (part && !same) {
      part.classList.add("is-selected");
      part.setAttribute("aria-pressed", "true");
    }
    svg.dispatchEvent(new CustomEvent("draw:select", {
      bubbles: true, detail: part && !same ? partData(part) : null,
    }));
  }

  function zoomable(svg) {
    const start = svg.getAttribute("viewBox").split(/[ ,]+/).map(Number);
    let view = start.slice();
    let drag = null;
    const apply = () => svg.setAttribute("viewBox", view.join(" "));
    const point = (event) => {
      const box = svg.getBoundingClientRect();
      return [view[0] + ((event.clientX - box.left) / box.width) * view[2],
              view[1] + ((event.clientY - box.top) / box.height) * view[3]];
    };
    svg.addEventListener("wheel", (event) => {
      event.preventDefault();
      const [px, py] = point(event);
      const k = Math.exp(Math.sign(event.deltaY) * 0.15);
      const w = Math.min(start[2] * 4, Math.max(start[2] / 40, view[2] * k));
      const h = w * (view[3] / view[2]);
      view = [px - ((px - view[0]) * w) / view[2], py - ((py - view[1]) * h) / view[3], w, h];
      apply();
    }, { passive: false });
    svg.addEventListener("pointerdown", (event) => {
      if (event.target.closest("[data-id]")) return;
      drag = { x: event.clientX, y: event.clientY, view: view.slice() };
      svg.setPointerCapture(event.pointerId);
    });
    svg.addEventListener("pointermove", (event) => {
      if (!drag) return;
      const box = svg.getBoundingClientRect();
      view[0] = drag.view[0] - ((event.clientX - drag.x) / box.width) * view[2];
      view[1] = drag.view[1] - ((event.clientY - drag.y) / box.height) * view[3];
      apply();
    });
    svg.addEventListener("pointerup", () => { drag = null; });
    svg.addEventListener("dblclick", () => { view = start.slice(); apply(); });
  }

  function init(svg) {
    if (svg.dataset.drawReady) return;
    svg.dataset.drawReady = "1";
    svg.setAttribute("role", "group");
    svg.querySelectorAll("[data-id]").forEach((part) => {
      part.setAttribute("tabindex", "0");
      part.setAttribute("role", "button");
      part.setAttribute("aria-pressed", "false");
      const title = part.querySelector(":scope > title");
      if (title) part.setAttribute("aria-label", title.textContent);
    });
    const partOf = (event) => event.target.closest && event.target.closest("[data-id]");
    svg.addEventListener("pointerover", (e) => { const p = partOf(e); if (p) mark(svg, p.dataset.id, true); });
    svg.addEventListener("pointerout", (e) => { const p = partOf(e); if (p) mark(svg, p.dataset.id, false); });
    svg.addEventListener("focusin", (e) => { const p = partOf(e); if (p) mark(svg, p.dataset.id, true); });
    svg.addEventListener("focusout", (e) => { const p = partOf(e); if (p) mark(svg, p.dataset.id, false); });
    svg.addEventListener("click", (e) => select(svg, partOf(e) || null));
    svg.addEventListener("keydown", (e) => {
      const part = partOf(e);
      if (part && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); select(svg, part); }
      if (e.key === "Escape") select(svg, null);
    });
    if ("drawZoom" in svg.dataset) zoomable(svg);
  }

  // Hovering a linked element outside the drawing marks its part.
  document.addEventListener("pointerover", (e) => {
    const ref = e.target.closest && e.target.closest("[data-draw-ref]");
    if (!ref) return;
    document.querySelectorAll("svg[data-draw-interactive]").forEach((svg) => mark(svg, ref.dataset.drawRef, true));
  });
  document.addEventListener("pointerout", (e) => {
    const ref = e.target.closest && e.target.closest("[data-draw-ref]");
    if (!ref) return;
    document.querySelectorAll("svg[data-draw-interactive]").forEach((svg) => mark(svg, ref.dataset.drawRef, false));
  });

  function initAll(root) {
    (root || document).querySelectorAll("svg[data-draw-interactive]").forEach(init);
  }

  window.ictDraw = { init, initAll };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => initAll());
  else initAll();
  document.addEventListener("htmx:load", (e) => initAll(e.target));
})();
