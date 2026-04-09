// ---------------------------------------------------------------------------
// welcome.js — Welcome Landing Page Controller
// ---------------------------------------------------------------------------

import SplitType from 'split-type';
import Lenis from 'lenis';

let lenisInstance = null;
let rafId = null;

/**
 * Initialize the Welcome Page
 * @param {Function} onLoginClick Callback triggered when user clicks "Login to System"
 */
export function initWelcomePage(onLoginClick) {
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
    duration: 1.1,
    smoothWheel: true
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
      y: 40,
      opacity: 0,
      duration: 0.8,
      stagger: 0.15,
      ease: "power3.out"
    });

    // Sub-elements with abstract scroll-fade class
    gsap.utils.toArray(".scroll-fade").forEach(el => {
      if (el.classList.contains("feature-card")) return; // Already handled
      gsap.from(el, {
        scrollTrigger: {
          trigger: el,
          start: "top 85%",
        },
        y: 30,
        opacity: 0,
        duration: 0.8,
        ease: "power3.out"
      });
    });
  } else {
    document.querySelectorAll(".scroll-fade, .feature-card").forEach(el => el.style.opacity = 1);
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

    tl.from(".welcome-logo", { y: -20, opacity: 0, duration: 0.7 })
      .from(".welcome-nav-links", { y: -20, opacity: 0, duration: 0.7 }, "-=0.45")
      .from(titleTargets, { y: 80, opacity: 0, duration: 1, stagger: 0.12, ease: "power4.out" }, "-=0.2")
      .from(".eyebrow", { opacity: 0, duration: 0.5 }, "-=0.8")
      .from(".hero-subtitle, .hero-features li", { y: 25, opacity: 0, duration: 0.8, stagger: 0.1 }, "-=0.55")
      .from(".request-form-section", { x: 50, opacity: 0, scale: 0.98, duration: 1 }, "-=0.75");
  }
}

/**
 * Handle navigation interactions
 */
function attachNavListeners(welcomePage, onLoginClick) {
  // Smooth scroll anchors using Lenis
  document.querySelectorAll('a.nav-link').forEach(anchor => {
    anchor.addEventListener('click', function (e) {
      e.preventDefault();
      const targetId = this.getAttribute('href');
      if (lenisInstance) {
        lenisInstance.scrollTo(targetId, { offset: -50 });
      }
    });
  });

  // Login transitions
  const loginBtn = document.getElementById("btn-goto-login");
  if (loginBtn) {
    loginBtn.addEventListener("click", () => {
      transitionToAuth(welcomePage, onLoginClick);
    });
  }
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
      }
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

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const uni = document.getElementById("req-uni").value.trim();
    const lab = document.getElementById("req-lab").value.trim();
    const email = document.getElementById("req-email").value.trim();
    const btn = form.querySelector('button[type="submit"]');

    if (!uni || !lab || !email) {
      showAlert(alertBox, "Please fill in all fields.", "error");
      return;
    }

    const span = btn.querySelector("span");
    const originalText = span ? span.textContent : "Submit Request";
    if (span) span.textContent = "Sending...";
    btn.disabled = true;

    setTimeout(() => {
      showAlert(alertBox, "Request sent successfully!", "success");
      form.reset();
      if (span) span.textContent = originalText;
      btn.disabled = false;
    }, 1500);
  });
}

function showAlert(el, msg, type) {
  el.textContent = msg;
  el.className = ""; 
  el.classList.add(type);
  if (type === "success") {
    setTimeout(() => { el.classList.add("hidden"); }, 5000);
  }
}


