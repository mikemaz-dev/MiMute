// Live GitHub star count (cached 15 min in sessionStorage, graceful fallback)
(function loadGitHubStars() {
  const CACHE_KEY = "mimute_gh_stars_v1";
  const render = (n) => {
    if (typeof n !== "number" || !isFinite(n)) return;
    document.querySelectorAll("[data-gh-stars]").forEach((el) => {
      el.textContent = String(n);
    });
  };
  try {
    const raw = sessionStorage.getItem(CACHE_KEY);
    if (raw) {
      const obj = JSON.parse(raw);
      if (obj && Date.now() - obj.ts < 900000) {
        render(obj.n);
        return;
      }
    }
  } catch (_) {}
  fetch("https://api.github.com/repos/mikemaz-dev/MiMute")
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      if (d && typeof d.stargazers_count === "number") {
        render(d.stargazers_count);
        try {
          sessionStorage.setItem(
            CACHE_KEY,
            JSON.stringify({ n: d.stargazers_count, ts: Date.now() })
          );
        } catch (_) {}
      }
    })
    .catch(() => {});
})();

// Live Audio Preview Bar + Acoustic Speaker Rings
const ICON_PLAY =
  '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M4.5 2.8a.75.75 0 0 1 1.14-.64l8.1 5.2a.75.75 0 0 1 0 1.28l-8.1 5.2A.75.75 0 0 1 4.5 13.2V2.8z"/></svg>';
const ICON_STOP =
  '<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><rect x="3.2" y="3.2" width="9.6" height="9.6" rx="2.1"/></svg>';
const audio = new Audio();
const bar = document.getElementById("audio-bar");
const heroVisual = document.getElementById("hero-visual");
const playBtn = document.getElementById("hero-play");
const initialChip = document.querySelector(".clip-chip.active");
let currentSrc = initialChip ? initialChip.dataset.src : "";

function stopAudio() {
  audio.pause();
  audio.currentTime = 0;
  if (bar) bar.classList.remove("playing");
  if (heroVisual) heroVisual.classList.remove("audio-playing");
  if (playBtn) playBtn.innerHTML = ICON_PLAY;
}

function playCurrent() {
  if (!currentSrc) return;
  if (!audio.paused && audio.src.endsWith(currentSrc.replace(/^\.\.\//, ""))) {
    stopAudio();
    return;
  }
  audio.src = currentSrc;
  audio
    .play()
    .then(() => {
      if (bar) bar.classList.add("playing");
      if (heroVisual) heroVisual.classList.add("audio-playing");
      if (playBtn) playBtn.innerHTML = ICON_STOP;
    })
    .catch(() => {});
}

audio.addEventListener("ended", stopAudio);
if (playBtn) playBtn.addEventListener("click", playCurrent);
document.querySelectorAll(".clip-chip").forEach((ch) => {
  ch.addEventListener("click", () => {
    document.querySelectorAll(".clip-chip").forEach((c) => c.classList.remove("active"));
    ch.classList.add("active");
    currentSrc = ch.dataset.src;
    document.getElementById("audio-title").textContent = ch.dataset.title;
    document.getElementById("audio-sub").textContent = ch.dataset.sub;
    stopAudio();
    playCurrent();
  });
});

// Vertical Preview Tabs with Sliding Active Pill + Smooth Screenshot Morph + Lightbox
const stageImg = document.getElementById("stage-img");
const stageCap = document.getElementById("stage-caption");
const tabIndicator = document.getElementById("v-tab-indicator");

function moveTabIndicator(tab) {
  if (!tab || !tabIndicator) return;
  tabIndicator.style.transform = `translateY(${tab.offsetTop}px)`;
  tabIndicator.style.height = `${tab.offsetHeight}px`;
}

let switchTimer = null;
document.querySelectorAll(".v-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".v-tab").forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    moveTabIndicator(tab);
    stageImg.classList.add("switching");
    stageCap.style.opacity = "0.35";
    clearTimeout(switchTimer);
    switchTimer = setTimeout(() => {
      const nextImg = tab.getAttribute("data-img");
      const nextCap = tab.getAttribute("data-cap");
      if (nextImg) stageImg.src = nextImg;
      if (nextCap) stageCap.textContent = nextCap;
      requestAnimationFrame(() => {
        stageImg.classList.remove("switching");
        stageCap.style.opacity = "1";
      });
    }, 160);
  });
});
window.addEventListener("resize", () => moveTabIndicator(document.querySelector(".v-tab.active")));
requestAnimationFrame(() => moveTabIndicator(document.querySelector(".v-tab.active")));

const lb = document.getElementById("lightbox");
const lbImg = document.getElementById("lightbox-img");
if (stageImg && lb && lbImg) {
  stageImg.addEventListener("click", () => {
    lbImg.src = stageImg.src;
    lb.classList.add("open");
  });
  lb.addEventListener("click", () => lb.classList.remove("open"));
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") lb.classList.remove("open");
  });
}

// Smooth CSS Grid FAQ Accordion
document.querySelectorAll(".faq-q").forEach((btn) => {
  btn.addEventListener("click", () => {
    btn.parentElement.classList.toggle("open");
  });
});

// Cinematic Section & Card Scroll Reveals + Active Nav Highlight + Top Aurora Progress Bar
const reducedMotion =
  window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const revealEls = document.querySelectorAll(".reveal, .section-seam");
if (reducedMotion || !("IntersectionObserver" in window)) {
  revealEls.forEach((el) => el.classList.add("in-view"));
} else {
  const revealObs = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("in-view");
          revealObs.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.12, rootMargin: "0px 0px -48px 0px" }
  );
  revealEls.forEach((el) => revealObs.observe(el));
}

const scrollBar = document.getElementById("scroll-progress");
const navMap = Array.from(document.querySelectorAll(".nav-links a[data-section]"))
  .map((a) => ({
    id: a.getAttribute("data-section"),
    link: a,
    el: document.getElementById(a.getAttribute("data-section")),
  }))
  .filter((item) => item.el);

let preferredBottomId = "faq";
let lockedNavId = null;
let lockNavUntil = 0;

function setActiveNav(id) {
  navMap.forEach((item) => item.link.classList.toggle("active", item.id === id));
}

navMap.forEach((item) => {
  item.link.addEventListener("click", () => {
    if (item.id === "faq" || item.id === "community") preferredBottomId = item.id;
    lockedNavId = item.id;
    lockNavUntil = Date.now() + 700;
    setActiveNav(item.id);
  });
});

function updateScrollFX() {
  const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
  const pct = Math.max(0, Math.min(1, window.scrollY / maxScroll));
  if (scrollBar) scrollBar.style.transform = `scaleX(${pct.toFixed(4)})`;

  if (lockedNavId && Date.now() < lockNavUntil) {
    setActiveNav(lockedNavId);
    return;
  }
  lockedNavId = null;

  if (window.scrollY < 120) {
    setActiveNav(null);
    return;
  }

  const atBottom = window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 48;
  if (atBottom) {
    const hashId = (window.location.hash || "").slice(1);
    const bottomId = hashId === "community" || hashId === "faq" ? hashId : preferredBottomId;
    setActiveNav(bottomId);
    return;
  }

  const probeY = window.scrollY + window.innerHeight * 0.45;
  let activeId = null;
  for (const item of navMap) {
    if (item.id === "community") continue;
    const top = item.el.getBoundingClientRect().top + window.scrollY;
    if (probeY >= top) activeId = item.id;
  }
  setActiveNav(activeId);
}
window.addEventListener("scroll", updateScrollFX, { passive: true });
window.addEventListener("hashchange", () => {
  const hashId = (window.location.hash || "").slice(1);
  if (hashId === "faq" || hashId === "community") preferredBottomId = hashId;
  updateScrollFX();
});
updateScrollFX();

// Interactive Cursor Spotlight on Glass Cards
document.querySelectorAll(".spotlight-card").forEach((card) => {
  card.addEventListener(
    "pointermove",
    (e) => {
      const rect = card.getBoundingClientRect();
      card.style.setProperty("--mx", `${(e.clientX - rect.left).toFixed(1)}px`);
      card.style.setProperty("--my", `${(e.clientY - rect.top).toFixed(1)}px`);
    },
    { passive: true }
  );
});

// Silky Damped 3D Tilt & Dynamic Backlight on Hero Speaker + Preview Frame
function attachSmoothTilt(el, maxDeg, trackGlow) {
  if (!el || reducedMotion) return;
  let tx = 0, ty = 0, cx = 0, cy = 0;
  let gx = 50, gy = 50, cgx = 50, cgy = 50;
  let running = false;
  function step() {
    cx += (tx - cx) * 0.085;
    cy += (ty - cy) * 0.085;
    if (trackGlow) {
      cgx += (gx - cgx) * 0.085;
      cgy += (gy - cgy) * 0.085;
      el.style.setProperty("--gx", `${cgx.toFixed(2)}%`);
      el.style.setProperty("--gy", `${cgy.toFixed(2)}%`);
    }
    el.style.transform = `rotateX(${cx.toFixed(3)}deg) rotateY(${cy.toFixed(3)}deg)`;
    if (
      Math.abs(tx - cx) > 0.015 ||
      Math.abs(ty - cy) > 0.015 ||
      (trackGlow && (Math.abs(gx - cgx) > 0.1 || Math.abs(gy - cgy) > 0.1))
    ) {
      requestAnimationFrame(step);
    } else {
      if (tx === 0 && ty === 0) el.style.transform = "";
      running = false;
    }
  }
  el.addEventListener(
    "pointermove",
    (e) => {
      const r = el.getBoundingClientRect();
      const nx = (e.clientX - r.left) / r.width - 0.5;
      const ny = (e.clientY - r.top) / r.height - 0.5;
      ty = nx * maxDeg * 2;
      tx = -ny * maxDeg * 2;
      if (trackGlow) {
        gx = 50 + nx * 28;
        gy = 50 + ny * 24;
      }
      if (!running) {
        running = true;
        requestAnimationFrame(step);
      }
    },
    { passive: true }
  );
  el.addEventListener("pointerleave", () => {
    tx = 0; ty = 0; gx = 50; gy = 50;
    if (!running) {
      running = true;
      requestAnimationFrame(step);
    }
  });
}
attachSmoothTilt(document.getElementById("speaker-frame"), 4.2, true);
attachSmoothTilt(document.getElementById("stage-wrap"), 2.0, false);

// Automatic Seasonal Interactive Physics Garland + Subtle Winter Snow (Dec 20 - Jan 14)
const now = new Date();
const isWinter =
  (now.getMonth() === 11 && now.getDate() >= 20) || (now.getMonth() === 0 && now.getDate() <= 14);
const winterOn = isWinter && !reducedMotion;
const canvas = document.getElementById("snow-canvas");
const ctx = canvas ? canvas.getContext("2d") : null;
const gCanvas = document.getElementById("garland-canvas");
const gCtx = gCanvas ? gCanvas.getContext("2d") : null;

const flakes = Array.from({ length: 28 }, (_, i) => ({
  x: Math.random(),
  y: Math.random(),
  r: 1 + Math.random() * 1.6,
  vy: 0.0004 + Math.random() * 0.0007,
  ph: i * 0.7,
  a: 0.14 + Math.random() * 0.25,
}));

const gPalette = [
  [245, 208, 138],
  [196, 181, 253],
  [224, 242, 254],
];
let gBulbs = [];
let gSpans = [];
const GARLAND_H = 58;

function buildGarland() {
  if (!gCanvas || !gCtx) return;
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = window.innerWidth;
  gCanvas.width = Math.floor(w * dpr);
  gCanvas.height = Math.floor(GARLAND_H * dpr);
  gCtx.setTransform(dpr, 0, 0, dpr, 0, 0);

  gBulbs = [];
  gSpans = [];
  const spanCount = Math.max(5, Math.round(w / 172));
  const segW = w / spanCount;
  let idx = 0;
  for (let s = 0; s < spanCount; s++) {
    const x0 = s * segW;
    const x1 = (s + 1) * segW;
    const xm = (x0 + x1) * 0.5;
    const sag = s % 2 === 0 ? 19.0 : 14.5;
    const spanBulbs = [];
    for (const u of [0.16, 0.38, 0.62, 0.84]) {
      const mu = 1 - u;
      const rx = mu * mu * x0 + 2 * mu * u * xm + u * u * x1;
      const ry = mu * mu * 1.5 + 2 * mu * u * sag + u * u * 1.5;
      const b = {
        rx, ry,
        dx: 0, dy: 0,
        vx: 0, vy: 0,
        ang: 0, vang: 0,
        col: gPalette[idx % gPalette.length],
        phase: idx * 0.85,
      };
      gBulbs.push(b);
      spanBulbs.push(b);
      idx++;
    }
    gSpans.push({ x0, x1, xm, sag, bulbs: spanBulbs });
  }
}

let lastMouseX = null;
let lastMouseY = null;
window.addEventListener(
  "mousemove",
  (e) => {
    const mx = e.clientX;
    const my = e.clientY;
    const mvx = lastMouseX !== null ? Math.max(-28, Math.min(28, mx - lastMouseX)) : 0;
    const mvy = lastMouseY !== null ? Math.max(-18, Math.min(18, my - lastMouseY)) : 0;
    lastMouseX = mx;
    lastMouseY = my;
    if (!winterOn || my > 82) return;
    for (const b of gBulbs) {
      const bx = b.rx + b.dx;
      const by = b.ry + b.dy + 4;
      const dist = Math.hypot(mx - bx, my - by);
      if (dist < 62) {
        const falloff = 1 - dist / 62;
        const f = falloff * falloff;
        b.vx += mvx * 0.14 * f;
        b.vy += (mvy * 0.1 + Math.abs(mvx) * 0.03) * f;
        b.vang += mvx * 0.022 * f;
      }
    }
  },
  { passive: true }
);

document.body.classList.toggle("no-winter", !winterOn);
function resizeCanvas() {
  if (canvas) {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
  }
  buildGarland();
}
window.addEventListener("resize", resizeCanvas);
resizeCanvas();

let t = 0;
function tickWinter() {
  if (winterOn && ctx && gCtx) {
    t += 0.022;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (const f of flakes) {
      f.y += f.vy;
      if (f.y > 1.02) {
        f.y = -0.02;
        f.x = Math.random();
      }
      const px = f.x * canvas.width + Math.sin(t * 0.7 + f.ph) * 12;
      const py = f.y * canvas.height;
      ctx.fillStyle = `rgba(235, 240, 255, ${f.a})`;
      ctx.beginPath();
      ctx.arc(px, py, f.r, 0, Math.PI * 2);
      ctx.fill();
    }

    gCtx.clearRect(0, 0, window.innerWidth, GARLAND_H);
    for (let i = 0; i < gBulbs.length; i++) {
      const b = gBulbs[i];
      if (i > 0) {
        const prev = gBulbs[i - 1];
        b.vx += (prev.dx - b.dx) * 0.012;
        b.vy += (prev.dy - b.dy) * 0.012;
      }
      if (i < gBulbs.length - 1) {
        const next = gBulbs[i + 1];
        b.vx += (next.dx - b.dx) * 0.012;
        b.vy += (next.dy - b.dy) * 0.012;
      }
      b.vx = (b.vx - b.dx * 0.065) * 0.9;
      b.vy = (b.vy - b.dy * 0.075) * 0.89;
      b.dx = Math.max(-18, Math.min(18, b.dx + b.vx));
      b.dy = Math.max(-10, Math.min(16, b.dy + b.vy));
      b.vang = (b.vang - b.ang * 0.085) * 0.91;
      b.ang = Math.max(-0.65, Math.min(0.65, b.ang + b.vang));
    }

    gCtx.strokeStyle = "rgba(255, 255, 255, 0.22)";
    gCtx.lineWidth = 1.1;
    gCtx.beginPath();
    for (const sp of gSpans) {
      let avgDx = 0, avgDy = 0;
      for (const b of sp.bulbs) {
        avgDx += b.dx;
        avgDy += b.dy;
      }
      avgDx /= sp.bulbs.length;
      avgDy /= sp.bulbs.length;
      gCtx.moveTo(sp.x0, 1.5);
      gCtx.quadraticCurveTo(sp.xm + avgDx * 1.15, sp.sag + avgDy * 1.25, sp.x1, 1.5);
    }
    gCtx.stroke();

    for (const b of gBulbs) {
      const wx = b.rx + b.dx;
      const wy = b.ry + b.dy;
      const stemLen = 4.2;
      const bx = wx + Math.sin(b.ang) * stemLen;
      const by = wy + Math.cos(b.ang) * stemLen;
      const tw = 0.68 + 0.32 * Math.sin(t * 1.35 + b.phase);
      const [r, g, bl] = b.col;

      gCtx.strokeStyle = "rgba(255, 255, 255, 0.26)";
      gCtx.lineWidth = 1.0;
      gCtx.beginPath();
      gCtx.moveTo(wx, wy);
      gCtx.lineTo(bx, by);
      gCtx.stroke();

      const haloR = 12.5 + 3.2 * tw;
      const grad = gCtx.createRadialGradient(bx, by, 0, bx, by, haloR);
      grad.addColorStop(0.0, `rgba(${r}, ${g}, ${bl}, ${(0.58 * tw).toFixed(3)})`);
      grad.addColorStop(0.45, `rgba(${r}, ${g}, ${bl}, ${(0.18 * tw).toFixed(3)})`);
      grad.addColorStop(1.0, `rgba(${r}, ${g}, ${bl}, 0)`);
      gCtx.fillStyle = grad;
      gCtx.beginPath();
      gCtx.arc(bx, by, haloR, 0, Math.PI * 2);
      gCtx.fill();

      gCtx.fillStyle = `rgba(${r}, ${g}, ${bl}, ${(0.95 * tw).toFixed(3)})`;
      gCtx.beginPath();
      gCtx.arc(bx, by, 2.6, 0, Math.PI * 2);
      gCtx.fill();

      gCtx.fillStyle = `rgba(255, 255, 255, ${(0.75 * tw).toFixed(3)})`;
      gCtx.beginPath();
      gCtx.arc(bx, by, 1.05, 0, Math.PI * 2);
      gCtx.fill();
    }
    requestAnimationFrame(tickWinter);
  }
}
if (winterOn) tickWinter();
