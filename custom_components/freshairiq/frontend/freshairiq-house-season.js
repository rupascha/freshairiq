// FreshAirIQ house map – seasonal flights and the gift they leave.
// The schedule and the gift live in Home Assistant (house_season.py) and arrive with freshairiq/house_map/subscribe
// under "season". Without that key nothing is drawn and nothing runs. Everything here sits in one layer of its own over
// the plan: a redraw of the map never touches a running flight.

const OPEN = "freshairiq/house_map/season_open";
const PLACE = "freshairiq/house_map/season_place";
export const FLIGHT_MS = 30000;
export const ART_RATIO = 360 / 110;
// the map's time source (tests replace it)
export const clock = { now: () => Date.now() };

const seen = new WeakMap();    // a season payload → when it arrived (this map's clock)
const cards = new WeakMap();   // a card → its layer, flight and gift
const RETRY_MS = 30000;
const SKEW_MS = 3000;          // a device clock further off than this: the flight runs on Home Assistant's time

export const TEXT = {
  de: {
    title: "🎄 Frohe Weihnachten! 🎄",
    lines: [
      "Auch frische Luft gehört zu einem gemütlichen Zuhause.",
      "Vielen Dank, dass du FreshAirIQ zu einem Teil deines Zuhauses gemacht hast und dieses Projekt auf seinem Weg begleitest.",
      "Ich wünsche dir und deinen Liebsten wunderschöne Weihnachten, besinnliche Feiertage und viele gemütliche Stunden in eurem Zuhause.",
      "Genießt die gemeinsame Zeit, bleibt gesund und lasst es euch gut gehen!",
    ],
    sign: "Herzliche Weihnachtsgrüße", from: "FreshAirIQ 💙", close: "Schließen", gift: "Ein goldenes Geschenk",
  },
  en: {
    title: "🎄 Merry Christmas! 🎄",
    lines: [
      "Fresh air is part of a cozy home, too.",
      "Thank you for making FreshAirIQ a part of your home and for being part of this project’s journey.",
      "I wish you and your loved ones a wonderful Christmas, peaceful holidays, and many cozy moments at home.",
      "Enjoy your time together, stay healthy, and take care!",
    ],
    sign: "Warm Christmas wishes,", from: "FreshAirIQ 💙", close: "Close", gift: "A golden gift",
  },
};

// ---- geometry (screen pixels of the layer; plan coordinates only where noted)
const hits = (a, b) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;
export function inside(p, poly) {
  let ins = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > p[1]) !== (yj > p[1]) && p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi) ins = !ins;
  }
  return ins;
}
export function edgeDistance(p, poly) {
  let best = Infinity;
  for (let i = 0; i < poly.length; i += 1) {
    const a = poly[i], b = poly[(i + 1) % poly.length], dx = b[0] - a[0], dy = b[1] - a[1], len = dx * dx + dy * dy;
    const t = len ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len)) : 0;
    best = Math.min(best, Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy));
  }
  return best;
}
// a stored place (plan coordinates) is still usable on this floor: outside every room, clear of the walls, near the house
export function worldOk(p, polygons, span) {
  if (!Array.isArray(p) || !Number.isFinite(p[0]) || !Number.isFinite(p[1]) || !polygons.length) return false;
  const xs = polygons.flat().map(q => q[0]), ys = polygons.flat().map(q => q[1]), reach = span * 0.6;
  if (p[0] < Math.min(...xs) - reach || p[0] > Math.max(...xs) + reach || p[1] < Math.min(...ys) - reach || p[1] > Math.max(...ys) + reach) return false;
  return polygons.every(poly => !inside(p, poly) && edgeDistance(p, poly) >= span * 0.02);
}
export function seeded(text) {
  let h = 2166136261;
  for (const ch of String(text)) { h ^= ch.codePointAt(0); h = Math.imul(h, 16777619); }
  return () => { h += 0x6d2b79f5; let t = h; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
// A free square of ``size`` px: inside the visible plan, clear of every obstacle and of the house (walls, windows, doors).
// ``near``: the free place closest to it; otherwise a random one (seeded), inside ``prefer`` when one is free there.
export function findSpot({ area, obstacles = [], polygons = [], size, wall = 12, edge = 6, pad = 6, step = 0, seed = "", prefer = null, near = null }) {
  const half = size / 2, reach = half * Math.SQRT2 + wall, gap = step || Math.max(6, Math.round(size / 4)), ok = [];
  for (let y = area.t + edge + half; y <= area.b - edge - half; y += gap) {
    for (let x = area.l + edge + half; x <= area.r - edge - half; x += gap) {
      const box = { l: x - half - pad, t: y - half - pad, r: x + half + pad, b: y + half + pad };
      if (obstacles.some(o => hits(box, o))) continue;
      if (polygons.some(poly => inside([x, y], poly) || edgeDistance([x, y], poly) < reach)) continue;
      ok.push([x, y]);
    }
  }
  if (!ok.length) return null;
  if (near) return ok.reduce((a, b) => (Math.hypot(b[0] - near[0], b[1] - near[1]) < Math.hypot(a[0] - near[0], a[1] - near[1]) ? b : a));
  const preferred = prefer ? ok.filter(p => p[0] >= prefer.l && p[0] <= prefer.r && p[1] >= prefer.t && p[1] <= prefer.b) : [];
  const pool = preferred.length ? preferred : ok;
  return pool[Math.min(pool.length - 1, Math.floor(seeded(seed)() * pool.length))];
}
// The square itself is still free there (same rules as findSpot).
export function spotFree(c, { area, obstacles = [], polygons = [], size, wall = 12, edge = 6, pad = 6 }) {
  const half = size / 2, box = { l: c[0] - half - pad, t: c[1] - half - pad, r: c[0] + half + pad, b: c[1] + half + pad };
  if (c[0] - half < area.l + edge || c[0] + half > area.r - edge || c[1] - half < area.t + edge || c[1] + half > area.b - edge) return false;
  return !obstacles.some(o => hits(box, o)) && polygons.every(poly => !inside(c, poly) && edgeDistance(c, poly) >= half * Math.SQRT2 + wall);
}
// A horizontal lane across the whole visible plan that touches nothing: above or below the house, never over a bar,
// a label or the compass. ``lane`` (0…1, drawn with the flight) picks the gap and the height in it.
function fullLane({ area, obstacles, lane, pad, minH, maxH }) {
  const width = area.r - area.l, top = area.t + pad, bottom = area.b - pad;
  if (width <= 0 || bottom - top < minH) return null;
  const blocked = obstacles.filter(o => o.r > area.l && o.l < area.r && o.b > top && o.t < bottom)
    .map(o => [Math.max(top, o.t - pad), Math.min(bottom, o.b + pad)]).sort((a, b) => a[0] - b[0]);
  const gaps = [];
  let from = top;
  for (const [t, b] of blocked) { if (t - from >= minH) gaps.push([from, t]); from = Math.max(from, b); }
  if (bottom - from >= minH) gaps.push([from, bottom]);
  if (!gaps.length) return null;
  const pick = Math.min(gaps.length - 1, Math.floor(lane * gaps.length)), [g0, g1] = gaps[pick], room = g1 - g0;
  const h = Math.max(minH, Math.min(maxH, width * 0.13, room - 8)), bob = Math.min(6, (room - h) / 2);
  const frac = lane * gaps.length - pick;
  const y = g0 + bob + (room - h - 2 * bob) * frac;
  return { y: Math.round(y), h: Math.round(h), w: Math.round(h * ART_RATIO), bob: Math.max(0, bob), x0: area.l, x1: area.r, short: false };
}
// No lane across the whole plan: the longest free stretch of sky at some height, long enough for three sleigh lengths;
// the sleigh fades in and out at its ends instead of crossing anything.
function shortRun({ area, obstacles, lane, pad, heights, minRun }) {
  let best = null;
  for (const h of heights) {
    const w = h * ART_RATIO;
    for (let y = area.t + pad; y + h <= area.b - pad; y += 3) {
      const cuts = obstacles.filter(o => o.b + pad > y && o.t - pad < y + h && o.r > area.l && o.l < area.r)
        .map(o => [Math.max(area.l, o.l - pad), Math.min(area.r, o.r + pad)]).sort((a, b) => a[0] - b[0]);
      let from = area.l;
      for (const [l, r] of [...cuts, [area.r, area.r]]) {
        const run = l - from;
        if (run >= minRun * w && (!best || h > best.h || (h === best.h && (run > best.x1 - best.x0 + 0.5 || (Math.abs(run - (best.x1 - best.x0)) <= 0.5
          && Math.abs(y - (area.t + lane * (area.b - area.t))) < Math.abs(best.y - (area.t + lane * (area.b - area.t)))))))) {
          best = { y: Math.round(y), h: Math.round(h), w: Math.round(w), bob: 0, x0: from, x1: l, short: true };
        }
        from = Math.max(from, r);
      }
    }
    if (best) return best;
  }
  return null;
}
// The flight's place: the full lane at its normal size, else smaller, else a shorter free stretch – or nothing (no safe
// place: the animation is left out; the gift still follows the flight in Home Assistant).
export function flightBand({ area, obstacles = [], lane = 0.5, pad = 6, minH = 30, maxH = 72, smallH = 18, minRun = 3 }) {
  return fullLane({ area, obstacles, lane, pad, minH, maxH }) || fullLane({ area, obstacles, lane, pad, minH: smallH, maxH: minH })
    || shortRun({ area, obstacles, lane, pad, heights: [minH, 24, smallH], minRun });
}
// The flight's path (sky pixels, left edge of the visible plan = 0): a full lane from fully outside to fully outside,
// left to right (dir 1) or right to left (-1); a short stretch from its one end to the other, fading in and out.
export function flightFrames(band, width, dir, left = 0) {
  const lo = band.short ? band.x0 - left : -band.w, hi = band.short ? band.x1 - left - band.w : width;
  const from = dir < 0 ? hi : lo, to = dir < 0 ? lo : hi, frames = [];
  for (let i = 0; i <= 12; i += 1) {
    const k = i / 12, y = band.y + band.bob * Math.sin(k * Math.PI * 6);
    frames.push({ offset: k, opacity: band.short && (i === 0 || i === 12) ? 0 : 1, transform: `translate(${(from + (to - from) * k).toFixed(1)}px,${y.toFixed(1)}px)` });
  }
  return frames;
}

// ---- the pictures (inline SVG, nothing loaded)
const INK = "#021024";
const deer = (x, y, id) => {
  const leg = (lx, front) => `<g transform="translate(${lx} 29)"><g class="fqs-leg${front ? " f" : ""}"><path d="M0 0 L-1.5 13 L1.5 16" fill="none" stroke="#5b3a1c" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/></g></g>`;
  return `<g transform="translate(${x} ${y})">${leg(13, false)}${leg(20, false)}`
    + `<path d="M6 22 Q2 16 7 13 Q9 18 11 19 Z" fill="#fff4dc" stroke="${INK}" stroke-width="1"/>`
    + `<ellipse cx="30" cy="22" rx="22" ry="10" fill="url(#fqs-fur-${id})" stroke="${INK}" stroke-width="1.5"/>`
    + `<path d="M16 27 Q30 33 44 27" fill="none" stroke="#e8c79b" stroke-width="2.5" stroke-linecap="round" opacity=".8"/>`
    + `${leg(41, true)}${leg(47, true)}`
    + `<path d="M44 18 Q50 6 58 3 L62 9 Q54 13 51 22 Z" fill="url(#fqs-fur-${id})" stroke="${INK}" stroke-width="1.4" stroke-linejoin="round"/>`
    + `<path d="M57 -3 Q52 -12 46 -14 M53 -9 Q55 -15 52 -19 M60 -3 Q60 -13 66 -18 M62 -10 Q67 -12 70 -10" fill="none" stroke="#e1bb84" stroke-width="2.2" stroke-linecap="round"/>`
    + `<ellipse cx="63" cy="2" rx="8.5" ry="5.4" fill="url(#fqs-fur-${id})" stroke="${INK}" stroke-width="1.4" transform="rotate(12 63 2)"/>`
    + `<circle cx="71" cy="5" r="2.2" fill="#3a2416"/><circle cx="62" cy="0" r="1.1" fill="${INK}"/>`
    + `<path d="M56 -1 Q51 -5 53 -8 Q57 -5 58 -2 Z" fill="#7a4d26" stroke="${INK}" stroke-width=".9"/>`
    + `<path d="M43 15 Q47 24 44 31" fill="none" stroke="#b3262f" stroke-width="3" stroke-linecap="round"/><circle cx="45" cy="25" r="2.4" fill="url(#fqs-gold)" stroke="${INK}" stroke-width=".8"/>`
    + `</g>`;
};
const sparks = () => [[58, 78, 0], [44, 70, -0.3], [30, 82, -0.6], [50, 88, -0.9], [36, 74, -1.1], [22, 86, -0.15], [62, 66, -0.75], [40, 92, -0.45]]
  .map(([x, y, d]) => `<path class="fqs-sp" style="animation-delay:${d}s" d="M${x} ${y - 4} L${x + 1.2} ${y - 1.2} L${x + 4} ${y} L${x + 1.2} ${y + 1.2} L${x} ${y + 4} L${x - 1.2} ${y + 1.2} L${x - 4} ${y} L${x - 1.2} ${y - 1.2} Z" fill="#ffe9a3"/>`).join("");
export function sleighSvg() {
  const fur = id => `<linearGradient id="fqs-fur-${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#b57a40"/><stop offset="1" stop-color="#7f5129"/></linearGradient>`;
  return `<svg viewBox="0 0 360 110" aria-hidden="true" focusable="false"><defs>${fur(1)}${fur(2)}`
    + `<linearGradient id="fqs-red" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e5414f"/><stop offset="1" stop-color="#9b1b29"/></linearGradient>`
    + `<linearGradient id="fqs-gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff1b8"/><stop offset=".5" stop-color="#ffc93c"/><stop offset="1" stop-color="#d99a1c"/></linearGradient>`
    + `<radialGradient id="fqs-trail" cx="1" cy=".5" r="1"><stop offset="0" stop-color="#ffd76a" stop-opacity=".55"/><stop offset="1" stop-color="#ffd76a" stop-opacity="0"/></radialGradient></defs>`
    + `<ellipse cx="44" cy="80" rx="44" ry="9" fill="url(#fqs-trail)"/>${sparks()}`
    // reins from the hand to both harnesses
    + `<path d="M152 44 Q190 36 232 43 M152 44 Q230 30 314 37" fill="none" stroke="#ffd166" stroke-width="1.4" stroke-linecap="round"/>`
    + deer(186, 40, 1) + deer(266, 32, 2)
    // sack, Santa, sleigh
    + `<path d="M84 58 Q78 36 92 26 Q98 22 104 27 Q114 38 108 58 Z" fill="#7a4a29" stroke="${INK}" stroke-width="1.5"/><path d="M92 27 Q97 31 103 27" fill="none" stroke="#d9b27c" stroke-width="2"/>`
    + `<rect x="96" y="20" width="10" height="9" rx="1.5" fill="#2f9e5a" stroke="${INK}" stroke-width="1"/><path d="M101 20 V29" stroke="#ffd166" stroke-width="1.6"/>`
    + `<path d="M112 62 Q108 38 120 30 Q134 24 146 32 Q154 42 150 62 Z" fill="url(#fqs-red)" stroke="${INK}" stroke-width="1.5"/>`
    + `<path d="M113 52 H150" stroke="#2b1a10" stroke-width="4"/><rect x="127" y="49" width="7" height="6" rx="1" fill="none" stroke="#ffd166" stroke-width="1.6"/>`
    + `<path d="M140 36 Q152 40 156 45" fill="none" stroke="url(#fqs-red)" stroke-width="7" stroke-linecap="round"/><path d="M140 36 Q152 40 156 45" fill="none" stroke="${INK}" stroke-width="1" opacity=".4"/>`
    + `<circle cx="157" cy="45" r="4" fill="#2b1a10" stroke="${INK}" stroke-width="1"/>`
    + `<circle cx="134" cy="22" r="8.5" fill="#f6cfae" stroke="${INK}" stroke-width="1.3"/><circle cx="139" cy="20" r="1.1" fill="${INK}"/><circle cx="141.5" cy="24" r="2.1" fill="#ec9a8a"/>`
    + `<path d="M126 24 Q125 40 136 42 Q147 40 144 26 Q140 30 134 29 Q128 29 126 24 Z" fill="#fbfdff" stroke="${INK}" stroke-width="1.1"/>`
    + `<path d="M133 28 Q138 25 143 28" fill="none" stroke="#e3edf5" stroke-width="2.4" stroke-linecap="round"/>`
    + `<path d="M124 17 Q128 4 142 8 Q132 6 122 -2 Q118 6 124 17 Z" fill="url(#fqs-red)" stroke="${INK}" stroke-width="1.3" stroke-linejoin="round"/>`
    + `<circle cx="120" cy="-2" r="3.6" fill="#fbfdff" stroke="${INK}" stroke-width="1"/><path d="M123 17 Q133 12 144 17" fill="none" stroke="#fbfdff" stroke-width="5" stroke-linecap="round"/>`
    + `<path d="M111 33 Q113 30 117 31" fill="none" stroke="#fbfdff" stroke-width="3" stroke-linecap="round"/>`
    + `<path d="M74 54 Q70 82 92 86 H152 Q168 86 172 66 L174 58 Q164 62 154 61 L102 61 Q94 52 74 54 Z" fill="url(#fqs-red)" stroke="${INK}" stroke-width="1.8" stroke-linejoin="round"/>`
    + `<path d="M78 58 Q76 78 93 81 H150 Q163 80 167 66" fill="none" stroke="url(#fqs-gold)" stroke-width="2.6" stroke-linecap="round"/>`
    + `<path d="M74 54 Q66 52 66 46 Q67 40 73 42" fill="none" stroke="url(#fqs-gold)" stroke-width="3" stroke-linecap="round"/>`
    + `<path d="M96 86 L94 96 M150 86 L152 96" stroke="url(#fqs-gold)" stroke-width="3" stroke-linecap="round"/>`
    + `<path d="M64 96 H160 Q182 96 184 82 Q185 74 177 74" fill="none" stroke="${INK}" stroke-width="6" stroke-linecap="round"/><path d="M64 96 H160 Q182 96 184 82 Q185 74 177 74" fill="none" stroke="url(#fqs-gold)" stroke-width="3.4" stroke-linecap="round"/>`
    + `</svg>`;
}
export function giftSvg() {
  return `<svg viewBox="0 0 64 64" aria-hidden="true" focusable="false"><defs>`
    + `<radialGradient id="fqs-halo" cx=".5" cy=".55" r=".5"><stop offset="0" stop-color="#ffd76a" stop-opacity=".75"/><stop offset="1" stop-color="#ffd76a" stop-opacity="0"/></radialGradient>`
    + `<linearGradient id="fqs-box" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff0b0"/><stop offset=".45" stop-color="#ffc93c"/><stop offset="1" stop-color="#c58610"/></linearGradient>`
    + `<linearGradient id="fqs-rib" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#a51d2c"/><stop offset=".5" stop-color="#e5414f"/><stop offset="1" stop-color="#a51d2c"/></linearGradient>`
    + `<clipPath id="fqs-clip"><rect x="10" y="28" width="44" height="30" rx="3"/><rect x="7" y="20" width="50" height="10" rx="3"/></clipPath></defs>`
    + `<ellipse class="fqs-halo" cx="32" cy="40" rx="31" ry="26" fill="url(#fqs-halo)"/>`
    + `<ellipse cx="32" cy="59" rx="22" ry="3" fill="#000814" opacity=".35"/>`
    + `<rect x="10" y="28" width="44" height="30" rx="3" fill="url(#fqs-box)" stroke="${INK}" stroke-width="2"/>`
    + `<rect x="7" y="20" width="50" height="10" rx="3" fill="url(#fqs-box)" stroke="${INK}" stroke-width="2"/>`
    + `<rect x="10" y="39" width="44" height="7" fill="url(#fqs-rib)" stroke="${INK}" stroke-width="1.2"/>`
    + `<rect x="28" y="20" width="8" height="38" fill="url(#fqs-rib)" stroke="${INK}" stroke-width="1.2"/>`
    + `<path d="M32 20 C24 6 12 9 17 17 C20 21 27 21 32 20 Z M32 20 C40 6 52 9 47 17 C44 21 37 21 32 20 Z" fill="url(#fqs-rib)" stroke="${INK}" stroke-width="1.6" stroke-linejoin="round"/>`
    + `<path d="M30 21 L24 30 M34 21 L40 30" stroke="#a51d2c" stroke-width="3" stroke-linecap="round"/><circle cx="32" cy="20" r="3.6" fill="#c92a39" stroke="${INK}" stroke-width="1.3"/>`
    + `<g clip-path="url(#fqs-clip)"><rect class="fqs-glint" x="-22" y="14" width="9" height="50" fill="#fff" opacity=".5" transform="skewX(-18)"/></g>`
    + `<path d="M15 32 V37 M15 48 V54" stroke="#fff6d6" stroke-width="1.6" stroke-linecap="round" opacity=".7"/>`
    + `</svg>`;
}

const STYLE = `
.fqs-layer{position:absolute;inset:0;pointer-events:none;z-index:1;overflow:hidden}
.fqs-sky{position:absolute;overflow:hidden;z-index:1}
.fqs-fly{position:absolute;left:0;top:0;will-change:transform}
.fqs-fly svg{display:block;width:100%;height:100%;overflow:visible;filter:drop-shadow(0 2px 2px rgba(2,16,36,.45))}
.fqs-fly.rtl svg{transform:scaleX(-1)}
.fqs-leg{transform-box:fill-box;transform-origin:50% 0;animation:fqs-gallop .56s ease-in-out infinite alternate}
.fqs-leg.f{animation-delay:-.28s}
.fqs-sp{transform-box:fill-box;transform-origin:center;opacity:0;animation:fqs-spark 1.3s linear infinite}
@keyframes fqs-gallop{from{transform:rotate(24deg)}to{transform:rotate(-26deg)}}
@keyframes fqs-spark{0%{transform:translateX(0) scale(.3);opacity:0}20%{opacity:1;transform:translateX(-6px) scale(1)}100%{transform:translateX(-44px) scale(.2);opacity:0}}
button.fqs-gift{position:absolute;z-index:2;pointer-events:auto;padding:0;margin:0;min-height:0;border:0;border-radius:14px;background:none;box-shadow:none;cursor:pointer;-webkit-tap-highlight-color:transparent;transition:none}
button.fqs-gift:active{transform:scale(.96);box-shadow:none}
button.fqs-gift:focus-visible{outline:3px solid #ffd27a;outline-offset:2px}
button.fqs-gift svg{display:block;width:100%;height:100%;overflow:visible}
.fqs-halo{animation:fqs-glow 4s ease-in-out infinite}
.fqs-glint{animation:fqs-glint 7s ease-in-out infinite}
@keyframes fqs-glow{0%,100%{opacity:.3}50%{opacity:.7}}
@keyframes fqs-glint{0%,72%{transform:skewX(-18deg) translateX(0)}100%{transform:skewX(-18deg) translateX(92px)}}
:host([data-paused]) .fqs-layer *{animation-play-state:paused}
:host([data-still]) .fqs-gift *{animation:none}
dialog.fqs-dlg .dlg{position:relative}
dialog.fqs-dlg header{background:linear-gradient(135deg,#fff0b0,#ffc93c 55%,#e0a526);color:${INK}}
dialog.fqs-dlg h3{font-size:20px}
dialog.fqs-dlg .body p{margin:0;line-height:1.5;font-size:15px}
dialog.fqs-dlg .body .lead{font-weight:800}
dialog.fqs-dlg .body .sign{font-weight:700}
.fqs-burst{position:absolute;inset:0;pointer-events:none;overflow:hidden}
.fqs-burst i{position:absolute;left:50%;top:30%;width:7px;height:7px;border-radius:50%;background:radial-gradient(circle,#fff6cf,#ffc93c 60%,rgba(255,201,60,0));opacity:0;animation:fqs-burst 1.5s ease-out forwards}
@keyframes fqs-burst{0%{transform:translate(-50%,-50%) scale(.4);opacity:1}100%{transform:translate(calc(-50% + var(--dx)),calc(-50% + var(--dy))) scale(1);opacity:0}}
@media (prefers-reduced-motion: reduce){.fqs-layer *,.fqs-dlg *{animation:none!important}}
`;

// ---- the payload: noted when it arrives (its age decides where a running flight is when the map opens)
export function note(payload) {
  if (payload && payload.season && typeof payload.season === "object") seen.set(payload.season, clock.now());
}
const haCard = card => card.shadowRoot && [...card.shadowRoot.children].find(n => n.localName === "ha-card");
const rect = el => { const r = el.getBoundingClientRect(); return { l: r.left, t: r.top, r: r.right, b: r.bottom }; };
const OBSTACLES = [".topbar .warns > *", ".topbar > :not(.warns)", ".mapbar .floors > *", ".mapbar > :not(.floors)", ".wxside", ".notice",
  "svg.plan .compass", "svg.plan .conn-mark", "svg.plan .source", "svg.plan .symbol", "svg.plan .tag", "svg.plan text"];

// Where the plan is on screen now: visible area, house outline, controls and labels – all in the layer's pixels.
function measure(card, layer) {
  const root = card.shadowRoot, svg = root.querySelector("svg.plan"), map = root.querySelector(".map"), current = card._layout && card._layout();
  if (!svg || !map || !current || typeof svg.getScreenCTM !== "function") return null;
  const ctm = svg.getScreenCTM();
  if (!ctm) return null;
  const base = rect(layer), shift = r => ({ l: r.l - base.l, t: r.t - base.t, r: r.r - base.l, b: r.b - base.t });
  const m = shift(rect(map)), s = shift(rect(svg));
  const area = { l: Math.max(m.l, s.l, 0), t: Math.max(m.t, s.t, 0), r: Math.min(m.r, s.r, base.r - base.l), b: Math.min(m.b, s.b, base.b - base.t) };
  if (area.r - area.l < 40 || area.b - area.t < 40) return null;
  const toScreen = ([x, y]) => { const p = new DOMPoint(x, -y).matrixTransform(ctm); return [p.x - base.l, p.y - base.t]; };
  const inv = ctm.inverse();
  const toPlan = ([x, y]) => { const p = new DOMPoint(x + base.l, y + base.t).matrixTransform(inv); return [p.x, -p.y]; };
  const rooms = current.layout.rooms.filter(r => r.floor_id === card._floor && Array.isArray(r.polygon) && r.polygon.length >= 3).map(r => r.polygon);
  if (!rooms.length) return null;
  const xs = rooms.flat().map(p => p[0]), ys = rooms.flat().map(p => p[1]);
  const box = { minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) };
  const span = Math.max(box.maxX - box.minX, box.maxY - box.minY, 1), margin = span * 0.16;   // the plan's own margin (house card _svg)
  const polygons = rooms.map(poly => poly.map(toScreen));
  const corner = (x, y) => toScreen([x, y]);
  const [a, b] = [corner(box.minX - margin, box.maxY + margin), corner(box.maxX + margin, box.minY - margin)];
  const [h0, h1] = [corner(box.minX, box.maxY), corner(box.maxX, box.minY)];
  const obstacles = [];
  for (const el of root.querySelectorAll(OBSTACLES.join(","))) {
    const r = shift(rect(el));
    if (r.r - r.l > 0 && r.b - r.t > 0) obstacles.push(r);
  }
  const floors = new Set(current.layout.rooms.filter(r => Array.isArray(r.polygon) && r.polygon.length >= 3).map(r => r.floor_id));
  return { area, obstacles, polygons, rooms, span, toScreen, toPlan, floors, house: { l: h0[0], t: h0[1], r: h1[0], b: h1[1] },
    frame: { l: Math.min(a[0], b[0]), t: Math.min(a[1], b[1]), r: Math.max(a[0], b[0]), b: Math.max(a[1], b[1]) } };
}

function layerOf(card, st) {
  const host = haCard(card);
  if (!host) return null;
  if (!st.style || !st.style.isConnected) { st.style = document.createElement("style"); st.style.textContent = STYLE; card.shadowRoot.appendChild(st.style); }
  if (!st.layer || st.layer.parentNode !== host) {
    if (st.layer) st.layer.remove();
    st.layer = document.createElement("div");
    st.layer.className = "fqs-layer";
    host.insertBefore(st.layer, host.querySelector(":scope > dialog"));
  }
  return st.layer;
}

// ---- the flight
function still(card) {
  const m = card._motionNow;
  return card._config.animation === false || (typeof card._reduced === "function" && card._reduced()) || (!!m && m.level === "off");
}
function endFlight(st) {
  const f = st.flight;
  if (!f) return;
  st.flight = null;
  try { f.anim.cancel(); } catch (_) { /* gone */ }
  f.sky.remove();
}
function syncFlight(card, st, season, geo) {
  const f = season.flight;
  if (st.flight && (!f || st.flight.id !== f.id)) endFlight(st);
  if (!f || !geo || still(card) || st.done.has(f.id)) { endFlight(st); return; }
  const arrived = seen.get(season), skew = Number.isFinite(season.now) && arrived != null ? season.now - arrived : 0;
  const at = performance.now(), elapsed = Math.max(0, clock.now() + (Math.abs(skew) > SKEW_MS ? skew : 0) - f.start);
  if (elapsed >= FLIGHT_MS) { st.done.add(f.id); endFlight(st); return; }
  const band = flightBand({ area: geo.area, obstacles: [...geo.obstacles, geo.house], lane: f.lane });   // the gift lies in front of it
  if (!band) { endFlight(st); return; }
  const width = geo.area.r - geo.area.l, rel = { ...band, y: band.y - geo.area.t }, key = JSON.stringify([geo.area, band]);
  if (st.flight && st.flight.key === key) return;
  if (!st.flight) {
    const sky = document.createElement("div"), fly = document.createElement("div");
    sky.className = "fqs-sky"; fly.className = `fqs-fly${f.dir < 0 ? " rtl" : ""}`;
    fly.innerHTML = sleighSvg();
    sky.appendChild(fly); st.layer.appendChild(sky);
    const anim = fly.animate(flightFrames(rel, width, f.dir, geo.area.l), { duration: FLIGHT_MS, easing: "linear", fill: "both" });
    // started on the timeline at the moment `elapsed` was taken: a pending start (WebKit) would resolve against the
    // time of an older frame and count a slow frame's rendering twice
    const timeline = fly.ownerDocument.timeline;
    if (timeline && timeline.currentTime != null) anim.startTime = at - elapsed; else anim.currentTime = elapsed;
    anim.onfinish = () => { st.done.add(f.id); if (st.flight && st.flight.anim === anim) endFlight(st); };
    st.flight = { id: f.id, sky, fly, anim, key: "" };
  } else {
    st.flight.anim.effect.setKeyframes(flightFrames(rel, width, f.dir, geo.area.l));   // a new size or floor: same flight, same moment
  }
  const { sky, fly } = st.flight;
  Object.assign(sky.style, { left: `${geo.area.l}px`, top: `${geo.area.t}px`, width: `${width}px`, height: `${geo.area.b - geo.area.t}px` });
  Object.assign(fly.style, { width: `${band.w}px`, height: `${band.h}px`, top: "0", left: "0" });
  st.flight.key = key;
}

// ---- the gift
function hideGift(st) { if (st.gift) { st.gift.el.remove(); st.gift = null; } }
function showGift(card, st, g, at, size) {
  if (!st.gift || st.gift.id !== g.id) {
    hideGift(st);
    const el = document.createElement("button");
    el.className = "fqs-gift"; el.type = "button";
    el.innerHTML = giftSvg();
    el.addEventListener("click", ev => { ev.stopPropagation(); openGift(card, st, g.id); });
    st.layer.appendChild(el);
    st.gift = { id: g.id, el };
  }
  const { el } = st.gift;
  el.setAttribute("aria-label", (TEXT[card._lang()] || TEXT.en).gift);
  Object.assign(el.style, { left: `${Math.round(at[0] - size / 2)}px`, top: `${Math.round(at[1] - size / 2)}px`, width: `${size}px`, height: `${size}px` });
}
function place(card, st, g, floor, world) {
  const key = `${g.id}:${g.rev}`;
  if (st.placing && st.placing.key === key && clock.now() - st.placing.at < RETRY_MS) return;
  st.placing = { key, at: clock.now() };
  const msg = { ...card._entryMsg(PLACE), gift_id: g.id, floor_id: floor, x: Math.round(world[0] * 1000) / 1000, y: Math.round(world[1] * 1000) / 1000, rev: g.rev };
  Promise.resolve().then(() => card._hass.callWS(msg)).catch(() => { /* tried again with the next drawing after a while */ });
}
// placing and opening are stored changes: administrators only (as saving the plan); the flight shows for everyone
const admin = card => !!(card._hass && card._hass.user && card._hass.user.is_admin);
function syncGift(card, st, season, geo) {
  const g = season.gift;
  if (!g || st.opened.has(g.id) || !geo || !admin(card)) { hideGift(st); return; }
  const size = Math.max(44, Math.min(56, Math.round(geo.span * Math.abs(geo.toScreen([1, 0])[0] - geo.toScreen([0, 0])[0]) * 0.07)));
  const rules = { area: geo.area, obstacles: geo.obstacles, polygons: geo.polygons, size };
  const here = g.floor_id === card._floor, placed = g.x != null && g.y != null && geo.floors.has(g.floor_id);
  if (placed && !here) {
    // stored on another floor: shown here too at a free place away from the house, the controls and the edge –
    // only on this screen; its stored floor, place and id stay as they are
    const spot = findSpot({ ...rules, edge: 12, seed: `${g.id}:${card._floor}`, prefer: geo.frame });
    if (spot) showGift(card, st, g, spot, size); else hideGift(st);
    return;
  }
  if (!placed || !worldOk([g.x, g.y], geo.rooms, geo.span)) {
    // not placed yet, or the plan changed under it: a free place on this floor, chosen from the map as it is drawn
    let spot = findSpot({ ...rules, seed: g.id, prefer: geo.frame }), world = spot && geo.toPlan(spot);
    if (spot && !worldOk(world, geo.rooms, geo.span)) spot = null;
    if (!spot) { hideGift(st); return; }   // stays waiting in Home Assistant, tried again with the next drawing
    showGift(card, st, g, spot, size);
    place(card, st, g, card._floor, world);
    return;
  }
  const at = geo.toScreen([g.x, g.y]);
  // another screen: the stored place is kept; when it is covered here, the nearest free place shows it on this screen only
  const shown = spotFree(at, rules) ? at : findSpot({ ...rules, near: at });
  if (shown) showGift(card, st, g, shown, size); else hideGift(st);
}

function burst() {
  let out = "";
  for (let i = 0; i < 22; i += 1) {
    const a = (i / 22) * Math.PI * 2, d = 60 + (i % 5) * 22;
    out += `<i style="--dx:${Math.round(Math.cos(a) * d)}px;--dy:${Math.round(Math.sin(a) * d * 0.8)}px;animation-delay:${(i % 4) * 0.06}s"></i>`;
  }
  return `<div class="fqs-burst" aria-hidden="true">${out}</div>`;
}
function dialogFor(card, st) {
  const t = TEXT[card._lang()] || TEXT.en, host = haCard(card);
  const dlg = document.createElement("dialog");
  dlg.className = "fqs-dlg";
  dlg.setAttribute("aria-labelledby", "fqs-title");
  dlg.innerHTML = `<div class="dlg dark"><header><span class="emo" aria-hidden="true">🎁</span><div><h3 id="fqs-title">${t.title}</h3></div></header>`
    + `<div class="body">${t.lines.map((line, i) => `<p${i === 0 ? ' class="lead"' : ""}>${line}</p>`).join("")}<p class="sign">${t.sign}<br>${t.from}</p></div>`
    + `<div class="foot"><button type="button" data-fqs-close>${t.close}</button></div>${still(card) ? "" : burst()}</div>`;
  const close = () => { try { dlg.close(); } catch (_) { dlg.removeAttribute("open"); dlg.remove(); } };
  dlg.addEventListener("close", () => { dlg.remove(); if (st.dialog === dlg) st.dialog = null; });
  dlg.addEventListener("click", ev => { if (ev.target === dlg) close(); });
  dlg.querySelector("[data-fqs-close]").addEventListener("click", close);
  host.appendChild(dlg);
  return dlg;
}
async function openGift(card, st, id) {
  if (st.opening || !admin(card)) return;
  st.opening = true;
  let reply = null;
  try {
    reply = await card._hass.callWS({ ...card._entryMsg(OPEN), gift_id: id });
  } catch (_) {
    reply = null;   // storage or connection trouble: the gift stays and can be tapped again
  } finally {
    st.opening = false;
  }
  if (!reply || (reply.result !== "ok" && reply.result !== "gone")) return;
  st.opened.add(id);
  hideGift(st);
  // only the view whose opening Home Assistant confirmed shows the greeting; "gone" was opened elsewhere
  if (reply.result !== "ok" || !haCard(card)) return;
  if (st.dialog) st.dialog.remove();
  const dlg = st.dialog = dialogFor(card, st);
  try { dlg.showModal(); } catch (_) { dlg.setAttribute("open", ""); }
}

// ---- entry points for the house map card
export function sync(card) {
  const season = card && card._house && card._house.season;
  let st = cards.get(card);
  if (!season || typeof season !== "object") { if (st) clear(st); return; }
  if (!st) { st = { done: new Set(), opened: new Set() }; cards.set(card, st); }
  const layer = layerOf(card, st);
  if (!layer) return;
  const geo = measure(card, layer);
  syncGift(card, st, season, geo);
  syncFlight(card, st, season, geo);
}
function clear(st) {
  endFlight(st); hideGift(st);
  if (st.layer) { st.layer.remove(); st.layer = null; }
}
export function stop(card) {
  const st = cards.get(card);
  if (!st) return;
  clear(st);
  if (st.dialog) { try { st.dialog.close(); } catch (_) { /* closed */ } if (st.dialog) st.dialog.remove(); st.dialog = null; }
  if (st.style) { st.style.remove(); st.style = null; }
  cards.delete(card);
}
