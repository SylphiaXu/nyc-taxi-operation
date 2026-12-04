(() => {
  "use strict";
  const root = document.querySelector(".taxi-homepage");
  if (!root || root.dataset.homepageReady) return;
  root.dataset.homepageReady = "true";

  const illustrations = /* HOME_SVG */ [];
  for (const placeholder of root.querySelectorAll("[data-home-svg]")) {
    const fragment = document.createElement("template");
    fragment.innerHTML = illustrations[Number(placeholder.dataset.homeSvg)];
    placeholder.replaceWith(fragment.content);
  }

  const boroughButtons = [...root.querySelectorAll("[data-map-borough]")];
  const zones = [...root.querySelectorAll(".taxi-zone")];
  const canvas = root.querySelector(".map-canvas");
  const map = canvas.querySelector("svg");
  const coverage = root.querySelector("#map-coverage");
  const readViewBox = () => map.getAttribute("viewBox").split(/[ ,]+/).map(Number);
  const writeViewBox = box => map.setAttribute("viewBox", box.join(" "));
  const fullView = readViewBox();
  const aspect = fullView[2] / fullView[3];
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const boroughs = new Map();

  // Measure the original SVG paths while all boroughs are visible.
  for (const button of boroughButtons.slice(1)) {
    const borough = button.dataset.mapBorough;
    const members = zones.filter(zone => zone.dataset.borough === borough);
    const boxes = members.map(zone => zone.getBBox());
    const left = Math.min(...boxes.map(box => box.x));
    const top = Math.min(...boxes.map(box => box.y));
    const right = Math.max(...boxes.map(box => box.x + box.width));
    const bottom = Math.max(...boxes.map(box => box.y + box.height));
    const width = Math.max(right - left, (bottom - top) * aspect) * 1.22;
    const height = width / aspect;
    boroughs.set(borough, {
      count: members.length,
      view: [(left + right - width) / 2, (top + bottom - height) / 2, width, height],
    });
  }

  let frame = null;
  let activeBorough = "all";

  function zoomTo(target) {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
    if (reduceMotion.matches) {
      writeViewBox(target);
      return;
    }

    // Retarget from the current frame so fast borough switches do not jump.
    const origin = readViewBox();
    let start;
    function animate(now) {
      start ??= now;
      const progress = Math.min(1, (now - start) / 420);
      const eased = 1 - (1 - progress) ** 3;
      writeViewBox(progress === 1 ? target : origin.map(
        (value, index) => value + (target[index] - value) * eased,
      ));
      frame = progress < 1 ? requestAnimationFrame(animate) : null;
    }
    frame = requestAnimationFrame(animate);
  }

  function focusBorough(borough) {
    if (borough === activeBorough) return;
    activeBorough = borough;
    const focus = boroughs.get(borough);
    for (const button of boroughButtons) {
      button.setAttribute("aria-pressed", String(button.dataset.mapBorough === borough));
    }
    for (const zone of zones) {
      const selected = Boolean(focus) && zone.dataset.borough === borough;
      zone.classList.toggle("is-outside-borough", Boolean(focus) && !selected);
      zone.classList.toggle("is-selected", selected);
    }
    canvas.classList.toggle("is-zoomed", Boolean(focus));
    coverage.textContent = focus
      ? `${borough} · ${focus.count} taxi zones`
      : `${zones.length} taxi zones · ${boroughs.size} boroughs`;
    zoomTo(focus?.view ?? fullView);
  }

  for (const button of boroughButtons) {
    button.addEventListener("click", () => focusBorough(button.dataset.mapBorough));
  }
  map.addEventListener("click", event => {
    const zone = event.target.closest(".taxi-zone");
    if (zone) focusBorough(zone.dataset.borough);
  });
  canvas.addEventListener("contextmenu", event => {
    event.preventDefault();
    focusBorough("all");
  });

  const tabs = [...root.querySelectorAll("[data-panel]")];
  function activate(selected, focus) {
    for (const tab of tabs) {
      const active = tab === selected;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      root.querySelector(`#${tab.getAttribute("aria-controls")}`).hidden = !active;
    }
    if (focus) selected.focus();
  }

  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => activate(tab, false));
    tab.addEventListener("keydown", event => {
      const positions = {
        ArrowDown: (index + 1) % tabs.length,
        ArrowUp: (index + tabs.length - 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
      };
      if (Object.hasOwn(positions, event.key)) {
        event.preventDefault();
        activate(tabs[positions[event.key]], true);
      }
    });
  });
})();
