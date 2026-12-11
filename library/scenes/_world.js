// The rainy world shared by scenes (host_pixel, vscode): sky, three forest layers in fog, lamp,
// grass bands, haze and rain. Included with <!--INCLUDE:_world.js-->. Colours: theme `scene:` roles.
const C = (THEME && THEME.scene) || {};
// `cx` (the scene's 180×320 canvas context) is defined by the template before this file.
const px = (x, y, c) => { cx.fillStyle = c; cx.fillRect(x | 0, y | 0, 1, 1); };
const rect = (x, y, w, h, c) => { cx.fillStyle = c; cx.fillRect(x | 0, y | 0, w | 0, h | 0); };
// Fixed seed: every scene that includes the world shows the very same forest, lamp and grass.
const hash = (n) => { const s = Math.sin(n * 127.1) * 43758.5453; return s - Math.floor(s); };
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const mix = (a, b, k) => { const A = rgb(a), B = rgb(b); return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * k)).join(",")})`; };
const rgba = (h, a) => `rgba(${rgb(h).join(",")},${a})`;
const HORIZON = 168, FEET = 205;      // feet stay above the caption band (66–74% of the height)
const LAMP = [151, 110];              // lamp head
let BG = null;

function pine(g, x, base, h, col) {   // stepped pixel pine with ragged edges
  for (let y = 0; y < h; y++) {
    const tier = (y / h) * 3, inTier = tier - Math.floor(tier);
    const half = Math.max(0, Math.round((1 + Math.floor(tier)) * 1.6 + inTier * 3.2) - 1);
    const jl = Math.floor(hash(x * 3 + y) * 2), jr = Math.floor(hash(x * 5 + y + 9) * 2);
    g.fillStyle = col; g.fillRect(x - half + jl, base - h + y, half * 2 + 1 - jl - jr, 1);
  }
  g.fillRect(x, base - 2, 1, 3);
}
function vfade(g, y0, y1, col, a0, a1) {   // vertical gradient band of one colour, alpha a0 → a1
  const gr = g.createLinearGradient(0, y0, 0, y1);
  gr.addColorStop(0, rgba(col, a0)); gr.addColorStop(1, rgba(col, a1));
  g.fillStyle = gr; g.fillRect(0, y0, 180, y1 - y0);
}
function glow(g, x, y, r, col, a) {         // soft radial light
  const gr = g.createRadialGradient(x, y, 0, x, y, r);
  gr.addColorStop(0, rgba(col, a)); gr.addColorStop(1, rgba(col, 0));
  g.fillStyle = gr; g.fillRect(x - r, y - r, r * 2, r * 2);
}
// Grass in depth bands, back to front. Each band is a flat fill whose top edge is a jagged row
// of pointed blades; far bands are pale and short (in the haze), near bands darker with taller
// blades. A flat band reads as a mass of grass; scattered single blades only read as noise.
const BANDS = [];
(function () {
  const tops = [HORIZON + 2, HORIZON + 9, HORIZON + 18, HORIZON + 28, FEET - 4, FEET + 3, FEET + 22, FEET + 48, FEET + 80];
  tops.forEach((y, j) => {
    const k = j / (tops.length - 1);
    const col = k < 0.45 ? mix(C.ground_far, C.grass_light, k / 0.45) : mix(C.grass, C.grass_dark, (k - 0.45) / 0.55);
    BANDS.push({ y, k, col, tip: k < 0.45 ? mix(col, C.fog, 0.35) : mix(col, C.grass_light, 0.45) });
  });
})();
function band(g, b, j) {
  const maxH = 2 + b.k * 26;
  for (let x = 0; x < 180; x++) {
    // blade heights: mostly short, every few pixels a tall pointed blade
    const r = hash(x * 7 + j * 101), spike = hash(x * 13 + j * 37) > 0.62;
    const h = Math.round(spike ? maxH * (0.55 + 0.45 * r) : maxH * 0.25 * r);
    g.fillStyle = b.col; g.fillRect(x, b.y - h, 1, 322 - (b.y - h));
    if (spike && b.k > 0.5 && h > 6) {             // near blades: wide at the root, tapering to a leaning point
      const bw = 1 + Math.round(b.k * 3), lean = hash(x * 3 + j) > 0.5 ? 1 : -1;
      for (let k = 0; k < h; k++) {
        const wNow = Math.max(1, Math.round(bw * (1 - k / h)));
        const off = Math.round(lean * (k / h) * (k / h) * 3);
        g.fillRect(x + off - (wNow >> 1), b.y - k, wNow, 1);
      }
    }
    if (spike && h > 3) {                          // lit tip of a tall blade
      g.fillStyle = (b.k > 0.3 && b.k < 0.75 && hash(x + j * 7) > 0.9) ? C.grass_hi : b.tip;
      g.fillRect(x, b.y - h, 1, Math.max(1, Math.round(h * 0.2)));
    }
  }
}
function grassRows(g, yFrom, yTo) {
  BANDS.forEach((b, j) => { if (b.y >= yFrom && b.y < yTo) band(g, b, j); });
}

function paintBackground() {
  const b = document.createElement("canvas"); b.width = 180; b.height = 320;
  const g = b.getContext("2d");
  // sky: smooth gradient, darker at the top
  const sky = g.createLinearGradient(0, 0, 0, HORIZON);
  sky.addColorStop(0, C.sky_top); sky.addColorStop(1, C.sky);
  g.fillStyle = sky; g.fillRect(0, 0, 180, HORIZON + 4);
  // forest layers with fog gradients between them: atmospheric perspective
  for (let i = 0; i < 46; i++) pine(g, Math.floor(hash(i + 1) * 186) - 3, HORIZON - 12, 22 + Math.floor(hash(i + 2) * 22), C.forest_far);
  vfade(g, HORIZON - 60, HORIZON - 8, C.fog, 0.15, 0.75);
  for (let i = 0; i < 22; i++) pine(g, Math.floor(hash(i + 40) * 186) - 3, HORIZON - 2, 30 + Math.floor(hash(i + 41) * 26), C.forest_mid);
  vfade(g, HORIZON - 40, HORIZON + 2, C.fog, 0.0, 0.5);
  for (let i = 0; i < 5; i++) pine(g, 150 + Math.floor(hash(i + 80) * 36), HORIZON + 4, 34 + Math.floor(hash(i + 81) * 20), C.forest_near);
  for (let i = 0; i < 3; i++) pine(g, Math.floor(hash(i + 90) * 26) - 6, HORIZON + 4, 40 + Math.floor(hash(i + 91) * 20), C.forest_near);
  vfade(g, HORIZON - 30, HORIZON + 6, C.fog, 0.0, 0.25);
  // ground: smooth gradient, hazy at the horizon, darker towards the viewer
  const gr = g.createLinearGradient(0, HORIZON, 0, 320);
  gr.addColorStop(0, C.ground_far); gr.addColorStop(0.2, C.grass_light); gr.addColorStop(1, C.grass);
  g.fillStyle = gr; g.fillRect(0, HORIZON, 180, 320 - HORIZON);
  // warm pool of lamp light on the grass
  g.save(); g.translate(LAMP[0], HORIZON + 8); g.scale(2.4, 0.5);
  glow(g, 0, 0, 16, C.lamp, 0.45); g.restore();
  // lamp post
  g.fillStyle = C.ink; g.fillRect(150, 112, 2, HORIZON + 8 - 112); g.fillRect(146, 104, 10, 3); g.fillRect(147, 107, 8, 7);
  g.fillStyle = C.lamp; g.fillRect(148, 108, 6, 5); g.fillStyle = C.lamp_light; g.fillRect(149, 109, 4, 3);
  // grass behind the figure (rows up to its feet)
  grassRows(g, HORIZON + 1, FEET);
  // haze over the far meadow
  vfade(g, HORIZON, HORIZON + 26, C.fog, 0.45, 0.0);
  return b;
}
let FG = null;
function paintForeground() {                 // grass in front of the figure: hides the shoes
  const f = document.createElement("canvas"); f.width = 180; f.height = 320;
  grassRows(f.getContext("2d"), FEET, 322);
  return f;
}

function atmosphere(t) {
  // lamp halo, breathing very slowly
  glow(cx, LAMP[0], LAMP[1], 28 + 2 * Math.sin(t * 1.3), C.halo, 0.5);
  glow(cx, LAMP[0], LAMP[1], 9, C.lamp_light, 0.5);
  // one thin haze over the whole frame ties the figure into the same air as the forest
  vfade(cx, 40, 230, C.fog, 0.14, 0.06);
}

// dry(x, y) → true where a drop must not be drawn (under an umbrella, behind a window).
function rain(t, dry = () => false) {
  for (let i = 0; i < 90; i++) {
    const x = Math.floor(hash(i + 50) * 180), len = 7 + Math.floor(hash(i + 70) * 9);
    const speed = 210 + hash(i + 90) * 90;
    const y = ((hash(i + 110) * 340 + t * speed) % 340) - 10;
    const top = Math.max(0, Math.floor(y)), bot = Math.min(320, Math.floor(y + len));
    if (bot <= top) continue;
    for (let yy = top; yy < bot; yy++) {
      if (dry(x, yy)) continue;
      // light streak over dark things, a slightly darker one over the light sky
      cx.fillStyle = yy < HORIZON - 40 ? rgba(C.forest_far, 0.35) : rgba(C.fog, 0.4);
      cx.fillRect(x, yy, 1, 1);
    }
  }
}
