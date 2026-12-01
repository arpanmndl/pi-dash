// Runs before the page paints, so the chosen theme and effects never flash.
(function () {
  var d = document.documentElement, get = function (k) { try { return localStorage.getItem("pidash-" + k); } catch (e) { return null; } };
  var pref = get("theme") || "auto";
  var light = pref === "light" || (pref === "auto" && window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches);
  d.setAttribute("data-theme", light ? "light" : "dark");
  if (get("calm") === "1") d.classList.add("calm");
  if (get("scan") !== "0") d.classList.add("scan");
})();
