// ---------------------------------------------------------------------------
// welcome.js — Welcome Landing Page Controller
// ---------------------------------------------------------------------------

import SplitType from "split-type";
import Lenis from "lenis";
import { registerCoordinator } from "../services/auth.js";
import { validateUni, validateDept, initUniCombo, initDeptCombo } from "./uni-combo.js";

let lenisInstance = null;
let rafId = null;
let _onLoginClick = null;

/**
 * Initialize the Welcome Page
 * @param {Function} onLoginClick Callback triggered when user clicks one of the auth CTAs.
 *                                Called with a mode string: "reviewer" or "coordinator".
 */
export function initWelcomePage(onLoginClick) {
  _onLoginClick = onLoginClick;
  const welcomePage = document.getElementById("welcome-page");
  if (!welcomePage) return;

  // 1. Initialize Lenis (Smooth Scroll)
  initSmoothScroll();

  // 2. Play intro GSAP animation with SplitType
  playIntroSequence();

  // 3. Setup ScrollTrigger animations for new sections
  initScrollAnimations();

  // 4. Attach standard listeners (Form, Nav)
  attachFormListener();
  attachNavListeners(welcomePage, onLoginClick);
}

/**
 * Initialize smooth scrolling via Lenis
 */
function initSmoothScroll() {
  lenisInstance = new Lenis({
    duration: 0.7,
    smoothWheel: true,
    lerp: 0.12,
  });

  function raf(time) {
    if (lenisInstance) lenisInstance.raf(time);
    rafId = requestAnimationFrame(raf);
  }

  rafId = requestAnimationFrame(raf);
}

/**
 * Setup ScrollTrigger reveals for content below the hero
 */
function initScrollAnimations() {
  if (window.gsap && window.ScrollTrigger) {
    gsap.registerPlugin(ScrollTrigger);

    // Stagger feature cards
    gsap.from(".feature-card", {
      scrollTrigger: {
        trigger: "#features",
        start: "top 80%",
      },
      y: 24,
      opacity: 0,
      duration: 0.45,
      stagger: 0.08,
      ease: "power2.out",
    });

    // Sub-elements with abstract scroll-fade class
    gsap.utils.toArray(".scroll-fade").forEach((el) => {
      if (el.classList.contains("feature-card")) return; // Already handled
      gsap.from(el, {
        scrollTrigger: {
          trigger: el,
          start: "top 85%",
        },
        y: 18,
        opacity: 0,
        duration: 0.45,
        ease: "power2.out",
      });
    });
  } else {
    document
      .querySelectorAll(".scroll-fade, .feature-card")
      .forEach((el) => (el.style.opacity = 1));
  }
}

/**
 * Specific tailored intro timeline
 */
function playIntroSequence() {
  if (window.gsap) {
    const split = new SplitType(".hero-title", { types: "lines" });
    const titleTargets = split.lines && split.lines.length > 0 ? split.lines : ".hero-title";
    const tl = gsap.timeline({ defaults: { ease: "power3.out" } });

    tl.from(".welcome-logo", { y: -16, opacity: 0, duration: 0.4 })
      .from(".welcome-nav-links", { y: -16, opacity: 0, duration: 0.4 }, "-=0.3")
      .from(
        titleTargets,
        { y: 50, opacity: 0, duration: 0.55, stagger: 0.06, ease: "power3.out" },
        "-=0.2"
      )
      .from(".eyebrow", { opacity: 0, duration: 0.3 }, "-=0.5")
      .from(
        ".hero-subtitle, .hero-features li",
        { y: 16, opacity: 0, duration: 0.45, stagger: 0.05 },
        "-=0.4"
      )
      .from(".request-form-section", { x: 30, opacity: 0, duration: 0.55 }, "-=0.5");
  }
}

/**
 * Handle navigation interactions
 */
function attachNavListeners(welcomePage, onLoginClick) {
  // Smooth scroll anchors using Lenis
  document.querySelectorAll("a.nav-link").forEach((anchor) => {
    const fresh = anchor.cloneNode(true);
    anchor.parentNode.replaceChild(fresh, anchor);
    fresh.addEventListener("click", function (e) {
      e.preventDefault();
      const targetId = this.getAttribute("href");
      if (lenisInstance) {
        lenisInstance.scrollTo(targetId, { offset: -50 });
      }
    });
  });

  // Auth transitions — two CTAs drive the same transition with different modes
  function rebind(id, mode) {
    const btn = document.getElementById(id);
    if (!btn) return;
    const fresh = btn.cloneNode(true);
    btn.parentNode.replaceChild(fresh, btn);
    fresh.addEventListener("click", () => {
      transitionToAuth(welcomePage, () => onLoginClick && onLoginClick(mode));
    });
  }
  rebind("btn-auth-reviewer", "reviewer");
  rebind("btn-auth-coordinator", "coordinator");
}

/**
 * Transition out of Welcome Page and run callback
 */
function transitionToAuth(welcomePage, callback) {
  // Smoothly scroll to top so the dash doesn't open midway down
  if (lenisInstance) lenisInstance.scrollTo(0, { immediate: true });

  if (window.gsap) {
    gsap.to(".welcome-content, .bg-orb, .bg-noise", {
      y: -20,
      opacity: 0,
      duration: 0.4,
      ease: "power2.in",
      onComplete: () => {
        cleanupAndExit(welcomePage, callback);
      },
    });
  } else {
    cleanupAndExit(welcomePage, callback);
  }
}

function cleanupAndExit(welcomePage, callback) {
  welcomePage.classList.add("hidden");

  // Clean up lenis scroll lock for the rest of the application
  if (lenisInstance) {
    lenisInstance.destroy();
    lenisInstance = null;
  }
  if (rafId) {
    cancelAnimationFrame(rafId);
  }

  if (callback) callback();
}

/**
 * Handle form submission mock
 */
function attachFormListener() {
  const form = document.getElementById("lab-request-form");
  const alertBox = document.getElementById("welcome-form-alert");
  if (!form || !alertBox) return;

  initUniCombo("req-uni", "req-uni-dropdown", "req-uni-combo-wrap");
  initDeptCombo("req-department", "req-dept-dropdown", "req-dept-combo-wrap");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();

    const fields = {
      name: document.getElementById("req-name")?.value.trim(),
      title: document.getElementById("req-title")?.value,
      email: document.getElementById("req-email")?.value.trim(),
      password: document.getElementById("req-password")?.value,
      confirm: document.getElementById("req-confirm")?.value,
      uni: document.getElementById("req-uni")?.value.trim(),
      department: document.getElementById("req-department")?.value.trim(),
      lab: document.getElementById("req-lab")?.value.trim(),
      area: document.getElementById("req-area")?.value.trim(),
      website: document.getElementById("req-website")?.value.trim(),
      notes: document.getElementById("req-notes")?.value.trim(),
    };

    const required = [
      "name",
      "title",
      "email",
      "password",
      "confirm",
      "uni",
      "department",
      "lab",
      "area",
    ];
    for (const key of required) {
      if (!fields[key]) {
        showAlert(alertBox, "Please fill in all required fields.", "error");
        return;
      }
    }
    if (fields.password.length < 8) {
      showAlert(alertBox, "Password must be at least 8 characters.", "error");
      return;
    }
    if (fields.password !== fields.confirm) {
      showAlert(alertBox, "Passwords do not match.", "error");
      return;
    }

    const uniError = validateUni(fields.uni);
    if (uniError) {
      showAlert(alertBox, uniError, "error");
      document.getElementById("req-uni")?.focus();
      return;
    }
    const deptError = validateDept(fields.department);
    if (deptError) {
      showAlert(alertBox, deptError, "error");
      document.getElementById("req-department")?.focus();
      return;
    }

    const btn = form.querySelector('button[type="submit"]');
    const span = btn.querySelector("span");
    const originalText = span ? span.textContent : "Submit Lab Request";
    if (span) span.textContent = "Sending...";
    btn.disabled = true;

    try {
      await registerCoordinator({
        full_name: fields.name,
        email: fields.email,
        password: fields.password,
        title: fields.title,
        university: fields.uni,
        department: fields.department,
        lab_name: fields.lab,
        research_area: fields.area,
        website: fields.website || null,
        notes: fields.notes || null,
      });
      form.reset();
      showAlert(alertBox, "Lab registered! You can now log in.", "success");
      setTimeout(() => {
        const welcomePage = document.getElementById("welcome-page");
        if (welcomePage && _onLoginClick) {
          transitionToAuth(welcomePage, () => _onLoginClick("coordinator"));
        }
      }, 1800);
    } catch (err) {
      showAlert(alertBox, err.message || "Something went wrong. Please try again.", "error");
      if (span) span.textContent = originalText;
      btn.disabled = false;
    }
  });
}

function showAlert(el, msg, type) {
  el.textContent = msg;
  el.className = "";
  el.classList.add(type);
  if (type === "success") {
    setTimeout(() => {
      el.classList.add("hidden");
    }, 5000);
  }
}
