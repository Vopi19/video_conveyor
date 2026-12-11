// Objects standing in the rainy world (_world.js): an editor window, cards, a phone. The template
// provides two canvases (BACK behind its DOM, FRONT above it), a `let cx`, and an element #obj
// holding the objects. Each object stands on the ground at GROUND (grid units, 1 = 6 px) on a base
// bezel that near grass hides, so grass never covers an interface.
//   worldObjects(t, [{x0, x1, top}], GROUND) — call first in renderAt; returns rise (0..1).
// Entrance: objects rise out of the grass during the first 16% of the scene and ease to a stop.
let OBJ_BG = null, OBJ_FG = null;
function objectLayers(ground) {
  cx = BACK; OBJ_BG = paintBackground();
  grassRows(OBJ_BG.getContext("2d"), FEET, ground);                   // ground up to the objects' depth
  const f = document.createElement("canvas"); f.width = 180; f.height = 320;
  grassRows(f.getContext("2d"), ground, 322);                          // grass in front of their bases
  OBJ_FG = f;
}
// Overcast light: a soft contact shadow, darkest right at the base, fading within a few pixels,
// leaning slightly left — away from the lamp on the right. It lands on the grass in front.
function contactShadow(g, o, ground, k) {
  for (let y = ground - 3; y < ground + 12; y++) {
    const d = (y - (ground - 3)) / 15;
    const a = 0.62 * Math.pow(1 - d, 1.6) * k;
    const skew = -Math.round(d * 5);
    const gr = g.createLinearGradient(o.x0 - 8 + skew, 0, o.x1 + 4 + skew, 0);
    gr.addColorStop(0, rgba(C.ink, 0)); gr.addColorStop(0.08, rgba(C.ink, a));
    gr.addColorStop(0.92, rgba(C.ink, a * 0.85)); gr.addColorStop(1, rgba(C.ink, 0));
    g.fillStyle = gr; g.fillRect(o.x0 - 8 + skew, y, o.x1 - o.x0 + 12, 1);
  }
}
function worldObjects(t, objs, ground) {
  const rise = easeOut(span(t, 0, 0.16));
  const lift = Math.round((1 - rise) * 1150 / 6);                     // whole grid steps: no sub-pixel blur
  $("#obj").style.transform = `translateY(${lift * 6}px)`;
  if (!OBJ_BG) objectLayers(ground);
  cx = BACK; cx.clearRect(0, 0, 180, 320); cx.drawImage(OBJ_BG, 0, 0);
  atmosphere(t);
  rain(t);                                                             // behind the objects
  cx = FRONT; cx.clearRect(0, 0, 180, 320); cx.drawImage(OBJ_FG, 0, 0);
  objs.forEach((o, n) => {
    contactShadow(cx, o, ground, rise);
    const top = o.top + lift;
    if (rise > 0) {                                                    // warm lamp light on the right edge
      const gr = cx.createLinearGradient(0, top, 0, ground);
      gr.addColorStop(0, rgba(C.lamp_light, 0.55 * rise)); gr.addColorStop(1, rgba(C.lamp, 0.15 * rise));
      cx.fillStyle = gr; cx.fillRect(o.x1 - 1, top, 1, ground - top);
    }
    for (let i = 0; i < 6; i++) {                                      // drops break on the top edge
      const ph = (t * 2.6 + i / 6 + n * 0.37) % 1;
      if (ph < 0.25) px(o.x0 + 3 + Math.floor(hash(i + n * 17 + Math.floor(t * 2.6 + i / 6) * 13) * (o.x1 - o.x0 - 6)), top - 1 - ph * 8, C.fog);
    }
  });
  vfade(cx, 30, 210, C.fog, 0.07, 0.03);                               // the same thin air as everything else
  return rise;
}
