// Coachable Robots day/night switch. Include with <script src="theme.js" defer>
// and give a button id="cr-mode" (class "cr-mode"). Follows the system setting
// until someone presses the button; the choice is remembered on this site.
(() => {
  const root = document.documentElement;
  const KEY = "cr-theme";
  try {
    const saved = localStorage.getItem(KEY);
    if (saved) root.dataset.theme = saved;
  } catch {}
  const current = () =>
    root.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const wire = () => {
    const button = document.getElementById("cr-mode");
    if (!button) return;
    const label = () => {
      const dark = current() === "dark";
      button.textContent = dark ? "Day" : "Night";
      button.setAttribute("aria-label", `Switch to ${dark ? "day" : "night"} mode`);
    };
    button.addEventListener("click", () => {
      const next = current() === "dark" ? "light" : "dark";
      root.dataset.theme = next;
      try { localStorage.setItem(KEY, next); } catch {}
      label();
    });
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", label);
    label();
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
