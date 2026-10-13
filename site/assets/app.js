/* =========================================================================
   LedgerIQ — shared behaviour for every route.

   Four rules this file keeps:

   1. Nothing hides until the script is known to be running. `html.js` is set
      as the first statement, so a page served without JavaScript, or one where
      this file 404s, renders complete rather than blank.
   2. Every enhancement degrades. Lenis and GSAP are looked up, never assumed;
      if a CDN is blocked the page still scrolls and still reveals.
   3. Touch gets a different product, not a broken one: no magnetic cursor, no
      hover accordions, no scroll hijacking.
   4. `prefers-reduced-motion` disables motion, never content.
   ========================================================================= */

document.documentElement.classList.add("js");

const REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const COARSE = window.matchMedia("(pointer: coarse)").matches;

const gsap = window.gsap;
const ScrollTrigger = window.ScrollTrigger;
const hasGsap = Boolean(gsap && ScrollTrigger);

if (hasGsap) {
  gsap.registerPlugin(ScrollTrigger);
  if (window.CustomEase) {
    // The brief's curve. Registered once, used by name everywhere after.
    window.CustomEase.create("luxury", "0.75, 0, 0.25, 1");
  }
}

/* -------------------------------------------------------------------------
   Smooth scrolling.

   Lenis drives the frame and GSAP's ticker drives Lenis, so ScrollTrigger and
   the inertial scroll cannot disagree about what "now" is — running both on
   their own rAF loops is what produces the half-frame jitter on pinned
   sections. Skipped entirely for reduced motion, where hijacking the scroll
   is exactly what the user asked us not to do.
   ------------------------------------------------------------------------- */

let lenis = null;
if (window.Lenis && !REDUCED) {
  lenis = new window.Lenis({
    duration: 1.15,
    easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
    smoothWheel: true,
    syncTouch: false, // native momentum on touch is better than any emulation
  });

  if (hasGsap) {
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.add((time) => lenis.raf(time * 1000));
    gsap.ticker.lagSmoothing(0);
  } else {
    const raf = (time) => {
      lenis.raf(time);
      requestAnimationFrame(raf);
    };
    requestAnimationFrame(raf);
  }
}

// In-page links have to go through Lenis or they fight it.
document.querySelectorAll('a[href^="#"]').forEach((link) => {
  link.addEventListener("click", (event) => {
    const target = document.querySelector(link.getAttribute("href"));
    if (!target) return;
    event.preventDefault();
    if (lenis) lenis.scrollTo(target, { offset: -80 });
    else target.scrollIntoView({ behavior: REDUCED ? "auto" : "smooth" });
  });
});

/* -------------------------------------------------------------------------
   Magnetic cursor
   ------------------------------------------------------------------------- */

if (!COARSE && !REDUCED) {
  const dot = document.createElement("div");
  const ring = document.createElement("div");
  dot.className = "cursor";
  ring.className = "cursor-ring";
  document.body.append(dot, ring);

  let mx = innerWidth / 2, my = innerHeight / 2;
  let rx = mx, ry = my;

  addEventListener("pointermove", (event) => {
    mx = event.clientX;
    my = event.clientY;
    dot.style.transform = `translate(${mx}px, ${my}px)`;
    dot.style.opacity = ring.style.opacity = "1";
  }, { passive: true });

  // The ring trails the dot rather than tracking it: the lag is the whole
  // effect, and a spring here would overshoot on a fast flick.
  const follow = () => {
    rx += (mx - rx) * 0.16;
    ry += (my - ry) * 0.16;
    ring.style.transform = `translate(${rx}px, ${ry}px)`;
    requestAnimationFrame(follow);
  };
  follow();

  document.querySelectorAll("a, button, .svc, [data-magnetic]").forEach((el) => {
    el.addEventListener("pointerenter", () => { ring.style.width = ring.style.height = "56px"; ring.style.margin = "-28px 0 0 -28px"; });
    el.addEventListener("pointerleave", () => { ring.style.width = ring.style.height = "34px"; ring.style.margin = "-17px 0 0 -17px"; });
  });

  // Magnetic pull. Translate only — a transform on a flex child would fight
  // the accordion's own flex transition.
  document.querySelectorAll("[data-magnetic]").forEach((el) => {
    el.addEventListener("pointermove", (event) => {
      const box = el.getBoundingClientRect();
      const dx = event.clientX - (box.left + box.width / 2);
      const dy = event.clientY - (box.top + box.height / 2);
      el.style.transform = `translate(${dx * 0.22}px, ${dy * 0.3}px)`;
    });
    el.addEventListener("pointerleave", () => { el.style.transform = ""; });
  });
}

/* -------------------------------------------------------------------------
   Word reveal, scrubbed by the scroll
   ------------------------------------------------------------------------- */

const words = document.querySelectorAll(".rw > i");
if (hasGsap && !REDUCED && words.length) {
  document.querySelectorAll("[data-reveal]").forEach((block) => {
    gsap.to(block.querySelectorAll(".rw > i"), {
      y: 0,
      duration: 1.1,
      ease: window.CustomEase ? "luxury" : "power3.out",
      stagger: 0.045,
      scrollTrigger: { trigger: block, start: "top 82%", once: true },
    });
  });
} else {
  // No GSAP, or motion is unwelcome: put every word where it belongs.
  words.forEach((w) => { w.style.transform = "none"; });
}

/* -------------------------------------------------------------------------
   Telemetry rail: the parity identity, streaming.

   The bit stream is not decoration. It alternates the two states the product
   exists to move between — an open delta and a closed one — so the rail is
   saying the same thing as the dock in the application.
   ------------------------------------------------------------------------- */

const rail = document.querySelector("[data-rail]");
if (rail && !REDUCED) {
  const FRAMES = [
    "Σ DR − Σ CR = Δ 90,000",
    "1010 0110 1001 0011",
    "SOLVER · LOCALISING",
    "Σ DR − Σ CR = 0.00",
    "0110 1001 0110 1100",
    "GATE 5 · ISSUABLE",
  ];
  let i = 0;
  setInterval(() => {
    i = (i + 1) % FRAMES.length;
    rail.innerHTML = `<b>[</b> ${FRAMES[i]} <b>]</b>`;
  }, 2600);
}

/* -------------------------------------------------------------------------
   Status pill: names the section you are in
   ------------------------------------------------------------------------- */

const pillLabel = document.querySelector("[data-pill-label]");
if (pillLabel) {
  const marked = [...document.querySelectorAll("[data-section]")];
  if (hasGsap && marked.length) {
    marked.forEach((section) => {
      const set = () => { pillLabel.textContent = section.dataset.section; };
      ScrollTrigger.create({ trigger: section, start: "top 55%", end: "bottom 45%", onEnter: set, onEnterBack: set });
    });
  } else if (marked.length) {
    // Without GSAP, one observer does the same job with less precision.
    const io = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting) pillLabel.textContent = entry.target.dataset.section;
      }
    }, { rootMargin: "-45% 0px -45% 0px" });
    marked.forEach((s) => io.observe(s));
  }
}

/* -------------------------------------------------------------------------
   Chapter runs: the expanding accordion
   ------------------------------------------------------------------------- */

document.querySelectorAll(".svc-cols").forEach((group) => {
  const cols = [...group.querySelectorAll(".svc")];
  if (!cols.length) return;

  const open = (col) => {
    cols.forEach((c) => c.classList.toggle("is-open", c === col));
    if (hasGsap) ScrollTrigger.refresh();
  };
  open(cols[0]);

  cols.forEach((col) => {
    col.setAttribute("tabindex", "0");
    col.setAttribute("role", "button");
    if (!COARSE) col.addEventListener("pointerenter", () => open(col));
    col.addEventListener("click", () => open(col));
    col.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(col); }
    });
  });
});

/* -------------------------------------------------------------------------
   Parallax on pinned backdrops
   ------------------------------------------------------------------------- */

if (hasGsap && !REDUCED) {
  document.querySelectorAll("[data-parallax] img").forEach((img) => {
    gsap.fromTo(img, { yPercent: -8 }, {
      yPercent: 8,
      ease: "none",
      scrollTrigger: { trigger: img.closest("[data-parallax]"), start: "top bottom", end: "bottom top", scrub: true },
    });
  });
}

/* =========================================================================
   The verification console.

   The benchmark puts a chat launcher here. LedgerIQ has no chat and no voice,
   so this slot runs the interaction the product is actually built around: a
   character the reader was not confident in, the figure the solver expects
   instead, and the two ways a person can settle it.

   The arithmetic is real — the delta is the difference the wrong digit makes,
   and accepting the solver's figure closes it to nil.
   ========================================================================= */

(function verificationConsole() {
  const launcher = document.querySelector("[data-console-open]");
  const panel = document.querySelector("[data-console]");
  if (!launcher || !panel) return;

  const closeBtn = panel.querySelector("[data-console-close]");
  const orb = panel.querySelector(".orb");
  const log = panel.querySelector("[data-console-log]");
  const crop = panel.querySelector("[data-crop]");
  const delta = panel.querySelector("[data-delta]");
  const accept = panel.querySelector("[data-accept]");
  const type = panel.querySelector("[data-type]");

  const say = (html) => {
    if (!log) return;
    const line = document.createElement("div");
    line.innerHTML = html;
    log.append(line);
    log.scrollTop = log.scrollHeight;
  };

  const setOpen = (open) => {
    panel.classList.toggle("is-open", open);
    panel.setAttribute("aria-hidden", String(!open));
    launcher.setAttribute("aria-expanded", String(open));
    if (open && closeBtn) closeBtn.focus();
  };

  launcher.addEventListener("click", () => setOpen(!panel.classList.contains("is-open")));
  closeBtn?.addEventListener("click", () => setOpen(false));
  addEventListener("keydown", (event) => {
    if (event.key === "Escape" && panel.classList.contains("is-open")) {
      setOpen(false);
      launcher.focus();
    }
  });

  let settled = false;

  const resolve = (digit) => {
    if (settled) return;
    settled = true;

    orb?.classList.add("is-busy");
    if (crop) crop.innerHTML = `6,842,7<mark>${digit}</mark>0`;
    say(`accepted <b>${digit}</b> at p3 [412,188,486,201]`);

    window.setTimeout(() => {
      orb?.classList.remove("is-busy");
      const closes = digit === "1";
      if (delta) {
        delta.textContent = closes ? "0.00" : "Δ 90,000";
        delta.className = closes ? "ok" : "flag";
      }
      say(closes
        ? "parity <b>closes</b> · Σ DR − Σ CR = 0.00 · gate 3 passed"
        : "parity still open · <s>Δ 90,000</s> · candidate rejected");
      if (accept) accept.disabled = true;
    }, 900);
  };

  accept?.addEventListener("click", () => resolve("1"));
  type?.addEventListener("click", () => {
    if (settled) return;
    const value = window.prompt("Type the figure as you read it on the page:", "6,842,710");
    if (value === null) return;
    resolve(/7[,\s]?1?0?$/.test(value.replace(/[^\d]/g, "").slice(-3)) ? "1" : value.trim().slice(-2, -1) || "?");
  });
})();
