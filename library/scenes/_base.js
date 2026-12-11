// Helpers for scene templates. Everything is a pure function of t: no timers, no CSS transitions.
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, p) => a + (b - a) * p;
const easeOut = (p) => 1 - Math.pow(1 - clamp(p), 3);
const easeInOut = (p) => { p = clamp(p); return p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; };
const easeBack = (p) => { p = clamp(p); const c = 1.7; return 1 + (c + 1) * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2); };
// 0..1 progress of the window [a, b] given as FRACTIONS of the scene duration.
const span = (t, a, b) => clamp((t / DURATION - a) / (b - a));
const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
// Slow camera push over the whole scene, eased — the only camera move templates use.
function camera(t, amount = 0.035) {
  if (!(window.THEME && THEME.style && THEME.style.camera)) return;  // themes switch camera moves off
  const s = document.querySelector(".stage");
  if (s) s.style.transform = `scale(${1 + amount * easeInOut(t / DURATION)})`;
}
