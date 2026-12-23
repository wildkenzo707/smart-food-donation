// main.js — Shared lightweight UI interactions for HarvestBridge

document.addEventListener('DOMContentLoaded', () => {
  // Mobile navigation toggle
  const navToggle = document.getElementById('navToggle');
  const mainNav = document.getElementById('mainNav');
  if (navToggle && mainNav) {
    navToggle.addEventListener('click', () => {
      const open = mainNav.classList.toggle('open');
      navToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }

  // Dismiss flash messages
  document.querySelectorAll('.flash-close').forEach((btn) => {
    btn.addEventListener('click', () => {
      const flash = btn.closest('.flash');
      if (flash) flash.remove();
    });
  });

  // Auto-fade informational flash messages after 6 seconds
  setTimeout(() => {
    document.querySelectorAll('.flash-info, .flash-success').forEach((el) => {
      el.style.transition = 'opacity 0.4s ease';
      el.style.opacity = '0';
      setTimeout(() => el.remove(), 420);
    });
  }, 6000);
});
