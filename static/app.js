function toggleTheme(button) {
  function go() {
    var dark = document.documentElement.classList.toggle("dark");
    try {
      localStorage.setItem("theme", dark ? "dark" : "light");
    } catch (e) {}
    if (button) button.setAttribute("aria-pressed", dark ? "true" : "false");
  }
  var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (document.startViewTransition && !calm) {
    document.startViewTransition(go);
  } else {
    go();
  }
}

function tip(square) {
  var box = document.getElementById("tip");
  if (!box || !square.dataset.date) return;
  document.querySelectorAll(".heat .sel").forEach(function (x) {
    x.classList.remove("sel");
  });
  square.classList.add("sel");
  var cur = document.body.dataset.cur || "₹";
  var day = new Date(square.dataset.date + "T00:00");
  box.innerHTML =
    "<b>" + cur + Number(square.dataset.total).toLocaleString("en-IN") + "</b><br>" +
    day.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  box.style.display = "block";
  var half = box.offsetWidth / 2;
  var width = box.parentNode.offsetWidth;
  box.style.left =
    Math.min(Math.max(square.offsetLeft + square.offsetWidth / 2, half), width - half) + "px";
  box.style.top = square.offsetTop - 6 + "px";
}

function toggleGrid() {
  var rail = document.getElementById("rail");
  if (rail) rail.classList.toggle("grid");
}

(function () {
  var total = document.getElementById("total");
  if (!total) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var end = parseFloat(total.dataset.total) || 0;
  var cur = document.body.dataset.cur || "₹";
  var started;
  function step(now) {
    started = started || now;
    var k = Math.min((now - started) / 800, 1);
    var value = end * (1 - Math.pow(1 - k, 3));
    total.textContent =
      cur + value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (k < 1) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
})();
