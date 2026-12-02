// Sign-in page: sends the password to /api/login, then loads the dashboard.
(function () {
  var form = document.getElementById("login-form"), pw = document.getElementById("pw");
  var err = document.getElementById("err"), go = document.getElementById("go");
  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    err.textContent = ""; go.classList.add("busy"); go.disabled = true;
    fetch("/api/login", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-Pi-Dash": "1" },
      body: JSON.stringify({ password: pw.value })
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; });
    }).then(function (x) {
      if (x.ok) { location.replace("/"); return; }
      err.textContent = x.j.error || "Could not sign in. Try again.";
      pw.value = ""; pw.focus();
    }).catch(function () {
      err.textContent = "Could not reach the Pi. Check your connection and try again.";
    }).then(function () { go.classList.remove("busy"); go.disabled = false; });
  });
})();
