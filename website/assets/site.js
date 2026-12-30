const header = document.querySelector(".masthead");
const menu = document.querySelector(".menu");
const nav = document.querySelector("#navigation");

function setMenu(open) {
  header.classList.toggle("expanded", open);
  menu.setAttribute("aria-expanded", String(open));
  if (open) nav.querySelector("a").focus({preventScroll: true});
}
function updateBar() {
  header.classList.toggle("solid", window.scrollY > 24);
}
updateBar();
window.addEventListener("scroll", updateBar, {passive: true});
menu.addEventListener("click", () => setMenu(!header.classList.contains("expanded")));
nav.addEventListener("click", () => setMenu(false));
document.addEventListener("click", event => {
  if (!menu.contains(event.target)) setMenu(false);
});
document.addEventListener("focusin", event => {
  if (!header.contains(event.target)) setMenu(false);
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && header.classList.contains("expanded")) {
    setMenu(false);
    menu.focus();
  }
});

// Open the right model before the browser scrolls to the changing accordion.
const brands = [...document.querySelectorAll(".catalogue details")];
for (const brand of brands) {
  brand.querySelector("summary").addEventListener("click", () => {
    requestAnimationFrame(() => {
      if (brand.open && brand.getBoundingClientRect().top < header.offsetHeight) {
        brand.scrollIntoView({block: "start"});
      }
    });
  });
}
function showBrand(hash) {
  const match = brands.find(brand => "#" + brand.id === hash);
  if (!match) return;
  for (const brand of brands) brand.open = brand === match;
}
showBrand(location.hash);
window.addEventListener("hashchange", () => showBrand(location.hash));
document.querySelectorAll(".brands a").forEach(link => {
  link.addEventListener("click", () => showBrand(link.hash));
});
document.querySelectorAll(".languages a").forEach(link => {
  link.addEventListener("click", () => { link.hash = location.hash; });
});

for (const modal of document.querySelectorAll("dialog")) {
  modal.querySelector(".close").addEventListener("click", () => modal.close());
  modal.addEventListener("click", event => {
    if (event.target !== modal) return;
    const rect = modal.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right ||
        event.clientY < rect.top || event.clientY > rect.bottom) modal.close();
  });
}

const demo = document.querySelector("#demo");
const frame = demo.querySelector("iframe");
document.querySelectorAll(".demo-link").forEach(link => {
  link.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || !demo.showModal) return;
    event.preventDefault();
    frame.src = link.href;
    demo.querySelector("a").href = link.href;
    demo.showModal();
  });
});
demo.addEventListener("close", () => frame.removeAttribute("src"));

// A separate synthetic example illustrates a later reading that differs.
const film = document.querySelector("#film");
const toggle = film.querySelector("#toggle");
const seek = film.querySelector("input");
const elapsed = film.querySelector("#elapsed");
const captions = [...film.querySelectorAll(".captions > div")];
const level = film.querySelector("#level");
const trace = film.querySelector("#line");
const duration = Number(seek.max);
let time = 0;
let start;
let frameId;
let playing = false;
let lastStep = -1;

function render(position) {
  time = Math.min(duration, Math.max(0, position));
  const step = Math.min(3, Math.floor(time / 5));
  if (step !== lastStep) {
    captions.forEach((caption, i) => { caption.hidden = i !== step; });
    level.textContent = step === 1 || step === 2 ? "4" : "3";
    lastStep = step;
  }
  const x = time * 640 / duration;
  const path = x < 160 ? "M0 105" : x < 480 ? "M0 105H160V25" : "M0 105H160V25H480V105";
  trace.setAttribute("d", path + "H" + x);
  seek.value = time;
  const label = "00:" + String(Math.floor(time)).padStart(2, "0");
  if (elapsed.textContent !== label) elapsed.textContent = label;
  if (time === duration) playing = false;
  const active = playing ? 0 : time === duration ? 2 : 1;
  [...toggle.children].forEach((part, i) => {
    if (part.hidden !== (i !== active)) part.hidden = i !== active;
  });
}
function tick(now) {
  render((now - start) / 1000);
  if (playing) frameId = requestAnimationFrame(tick);
}
function play(run) {
  cancelAnimationFrame(frameId);
  playing = run;
  render(run && time === duration ? 0 : time);
  if (playing) {
    start = performance.now() - time * 1000;
    frameId = requestAnimationFrame(tick);
  }
}
document.querySelectorAll("[data-film]").forEach(button => {
  button.addEventListener("click", () => {
    film.showModal();
    render(0);
    play(true);
  });
});
toggle.addEventListener("click", () => play(!playing));
seek.addEventListener("input", () => {
  start = performance.now() - seek.valueAsNumber * 1000;
  render(seek.valueAsNumber);
});
film.addEventListener("close", () => play(false));
document.addEventListener("visibilitychange", () => {
  if (document.hidden && film.open) play(false);
});
