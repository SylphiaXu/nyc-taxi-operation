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
  const coverage = root.querySelector("#map-coverage");
  for (const button of boroughButtons) {
    button.addEventListener("click", () => {
      const borough = button.dataset.mapBorough;
      for (const control of boroughButtons) {
        control.setAttribute("aria-pressed", String(control === button));
      }
      let selectedCount = 0;
      for (const zone of zones) {
        const matches = zone.dataset.borough === borough;
        zone.classList.toggle("is-dim", borough !== "all" && !matches);
        zone.classList.toggle("is-selected", borough !== "all" && matches);
        selectedCount += Number(matches);
      }
      coverage.textContent = borough === "all"
        ? `${zones.length} taxi zones · ${boroughButtons.length - 1} boroughs`
        : `${borough} · ${selectedCount} taxi zones`;
    });
  }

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
