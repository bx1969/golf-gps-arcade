/* Pin finder (GPS mode, on the green). Point the phone's camera at the flagstick: it finds the pole by itself,
   works out how far away it is from the pole's height in the picture and the phone's tilt, and which way it is
   from the compass. The game then puts the hole there.
   PinFinder.open({ lat, lon, fmt(m) -> text, guess: bearing° to use if there is no compass, onUse(dist_m, bearing°) })
   Pure helpers for tests: PinFinder.detect(imageData, cx, band), PinFinder.measure(m, cam, pinH), PinFinder.declination(lat, lon) */
(function () {
'use strict';
const DEG = Math.PI / 180;

// Magnetic declination (degrees east), WMM2025 for 2027, on a 5° grid: lat -60..75 (rows) by lon -180..180 (cols)
const DECL = [49,48,47,47,46,45,44,43,42,42,41,40,39,38,36,35,33,30,28,25,22,19,16,13,10,7,4,1,-1,-3,-5,-7,-10,-12,-14,-17,-20,-24,-27,-31,-35,-39,-43,-47,-51,-54,-58,-61,-64,-67,-69,-71,-73,-75,-76,-77,-77,-76,-74,-70,-62,-45,-17,12,31,40,45,48,49,50,50,49,49,39,39,38,38,38,37,37,36,36,36,35,35,34,34,33,31,30,28,26,23,20,16,13,9,6,3,0,-3,-5,-7,-8,-10,-11,-13,-15,-18,-21,-24,-27,-31,-35,-39,-43,-47,-50,-53,-56,-59,-61,-63,-64,-65,-65,-65,-64,-62,-59,-55,-48,-39,-27,-14,-1,11,19,26,30,34,36,37,38,39,39,32,32,32,32,32,31,31,31,31,30,30,30,30,30,29,28,27,25,23,20,17,14,10,6,2,-1,-4,-7,-9,-10,-12,-13,-14,-15,-17,-19,-21,-24,-27,-31,-35,-39,-42,-46,-49,-51,-54,-56,-57,-58,-58,-58,-57,-55,-52,-48,-43,-37,-29,-21,-13,-4,3,9,15,19,23,26,28,30,31,31,32,27,27,27,27,27,27,27,27,26,26,26,26,26,26,26,25,24,23,21,18,15,11,7,3,-1,-5,-8,-11,-13,-15,-16,-16,-17,-17,-18,-20,-21,-24,-27,-30,-34,-37,-41,-44,-47,-49,-51,-52,-52,-52,-51,-50,-48,-44,-40,-36,-30,-24,-18,-12,-6,-1,4,8,12,16,18,21,23,24,26,26,27,23,23,23,24,23,23,23,23,23,23,23,23,23,23,22,22,21,20,18,15,12,8,4,-1,-5,-9,-12,-15,-17,-18,-19,-20,-20,-20,-20,-21,-22,-24,-26,-29,-32,-35,-38,-41,-43,-45,-46,-47,-46,-45,-44,-41,-38,-34,-30,-25,-20,-15,-11,-6,-3,1,4,7,10,13,15,17,19,21,22,22,23,20,20,20,20,20,20,20,20,20,20,20,19,19,19,19,19,18,17,15,13,9,5,0,-4,-9,-13,-16,-18,-20,-21,-22,-22,-22,-22,-22,-22,-22,-22,-24,-26,-29,-31,-34,-36,-38,-39,-40,-40,-39,-38,-36,-33,-30,-26,-22,-17,-13,-9,-6,-3,-1,2,4,7,9,11,13,15,16,18,19,19,20,17,18,18,18,18,18,18,18,17,17,17,17,17,17,16,16,16,14,13,10,6,2,-3,-7,-12,-15,-18,-21,-22,-23,-24,-24,-24,-23,-23,-22,-21,-20,-20,-21,-23,-25,-28,-30,-31,-32,-33,-32,-32,-30,-28,-25,-22,-19,-15,-12,-8,-6,-3,-1,1,2,4,6,7,9,11,13,14,15,16,17,17,15,15,16,16,16,16,16,16,15,15,15,15,14,14,14,14,13,12,10,7,4,-1,-5,-10,-14,-17,-20,-22,-23,-24,-24,-24,-24,-23,-22,-20,-18,-16,-15,-15,-16,-18,-20,-22,-23,-24,-25,-25,-24,-23,-21,-19,-16,-13,-10,-7,-5,-3,-1,0,1,2,3,5,6,8,9,11,12,13,14,15,15,14,14,14,14,14,14,14,14,14,13,13,13,12,12,12,12,11,10,8,5,1,-3,-7,-12,-16,-19,-21,-23,-24,-24,-24,-24,-23,-21,-19,-17,-15,-12,-11,-10,-10,-11,-12,-14,-16,-17,-18,-18,-18,-17,-15,-14,-11,-9,-7,-5,-3,-1,0,1,1,2,3,4,5,7,8,10,11,12,13,13,14,12,12,12,12,12,12,12,12,12,12,12,11,11,11,10,10,9,8,6,3,0,-5,-9,-13,-17,-19,-22,-23,-23,-23,-23,-22,-20,-18,-16,-14,-11,-9,-7,-6,-5,-5,-6,-8,-10,-11,-12,-13,-13,-12,-11,-10,-8,-6,-5,-3,-1,0,1,1,1,2,2,3,5,6,7,9,10,11,11,12,12,11,11,11,11,11,11,11,11,11,11,10,10,10,9,9,9,8,7,4,2,-2,-6,-10,-14,-17,-20,-21,-22,-22,-22,-21,-19,-17,-15,-13,-10,-8,-6,-4,-3,-2,-2,-2,-4,-5,-7,-8,-8,-9,-8,-8,-7,-6,-5,-3,-2,0,0,1,1,1,1,2,3,4,5,6,8,9,10,11,11,11,11,10,10,10,10,10,10,10,10,10,9,9,9,9,8,8,7,5,3,0,-3,-7,-11,-14,-17,-19,-21,-21,-21,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,-1,0,0,0,-1,-2,-3,-5,-5,-6,-6,-6,-5,-4,-3,-2,-1,0,1,1,1,0,0,1,2,3,4,6,7,8,9,10,10,11,10,10,10,10,9,9,9,9,9,9,9,9,8,8,8,7,6,4,2,-1,-4,-8,-11,-14,-17,-19,-20,-20,-19,-18,-16,-14,-12,-9,-7,-5,-4,-2,-1,0,1,2,2,1,0,-1,-2,-3,-4,-4,-4,-4,-3,-2,-2,-1,0,0,0,0,0,0,0,1,2,3,5,6,7,8,9,10,10,10,10,9,9,9,9,9,9,9,9,9,8,8,8,7,6,5,4,1,-2,-5,-8,-11,-14,-17,-18,-19,-19,-18,-16,-14,-12,-10,-7,-5,-4,-2,-1,0,1,2,3,3,2,1,0,-1,-2,-2,-2,-2,-2,-2,-2,-1,-1,0,0,0,-1,-1,-1,-1,0,1,2,4,5,7,8,9,9,10,9,9,9,9,9,9,9,9,9,9,9,9,8,8,7,6,5,3,0,-2,-6,-9,-12,-14,-16,-17,-18,-17,-16,-14,-12,-10,-8,-6,-4,-3,-1,0,1,2,3,3,3,3,2,1,0,0,-1,-1,-1,-1,-1,-1,-1,-1,0,0,-1,-1,-2,-2,-2,-1,0,1,3,4,6,7,8,9,9,9,9,9,9,9,9,9,9,9,9,9,9,9,8,7,6,4,2,0,-3,-6,-9,-12,-14,-16,-17,-17,-16,-15,-13,-11,-9,-7,-5,-3,-2,0,0,1,2,3,3,4,3,3,2,1,1,0,0,-1,-1,-1,-1,-1,-1,-1,-1,-1,-2,-3,-3,-3,-2,-1,0,1,3,4,6,7,8,9,8,9,9,9,9,9,10,10,10,10,10,10,9,8,7,6,4,2,-1,-4,-7,-10,-12,-14,-15,-16,-16,-15,-13,-12,-10,-8,-6,-4,-2,-1,0,1,2,3,3,4,4,4,3,3,2,1,1,1,0,0,0,0,-1,-1,-1,-2,-2,-3,-4,-4,-4,-4,-3,-2,0,1,3,5,6,7,8,7,8,9,9,9,10,10,11,11,11,11,11,10,9,8,6,4,2,-1,-4,-7,-10,-12,-14,-15,-15,-15,-14,-12,-11,-9,-7,-5,-3,-2,0,1,2,2,3,4,4,4,4,4,3,3,2,2,1,1,1,1,0,0,-1,-1,-2,-3,-4,-5,-5,-6,-5,-4,-3,-2,0,1,3,5,6,7,6,7,8,9,10,10,11,11,12,12,12,12,11,10,8,7,4,1,-2,-5,-8,-11,-13,-14,-15,-15,-14,-13,-12,-10,-8,-7,-5,-3,-1,0,1,2,3,3,4,4,5,5,5,4,4,3,3,3,2,2,1,1,0,-1,-2,-3,-4,-5,-6,-7,-7,-7,-6,-5,-4,-2,0,1,3,5,6,5,6,8,9,10,11,12,12,13,13,13,13,12,11,9,7,4,1,-2,-5,-9,-11,-13,-15,-15,-15,-14,-13,-12,-10,-8,-6,-5,-3,-1,0,1,2,3,4,4,5,5,5,5,5,5,5,4,4,4,3,2,2,1,-1,-2,-3,-5,-6,-7,-8,-8,-8,-8,-7,-5,-4,-2,0,2,3,5,4,6,7,9,10,11,12,13,14,14,14,14,13,12,10,8,5,1,-2,-6,-9,-12,-14,-15,-15,-15,-14,-13,-12,-10,-8,-7,-5,-3,-1,0,2,3,4,4,5,6,6,6,6,6,6,6,6,6,5,4,4,2,1,0,-2,-4,-6,-7,-9,-9,-10,-10,-9,-8,-7,-5,-4,-2,0,2,4,3,5,7,8,10,12,13,14,15,15,15,15,14,12,11,8,5,1,-3,-7,-10,-13,-15,-16,-16,-16,-15,-14,-12,-11,-9,-7,-5,-3,-1,0,2,3,4,5,6,6,7,8,8,8,8,8,8,8,7,6,5,4,2,0,-2,-4,-6,-8,-10,-11,-11,-11,-11,-10,-8,-7,-5,-3,-1,1,3,2,4,6,8,10,12,13,14,15,16,16,16,15,13,11,8,5,1,-3,-8,-11,-14,-16,-17,-18,-17,-16,-15,-14,-12,-10,-8,-6,-4,-2,0,1,3,4,5,6,7,8,9,10,10,11,11,11,10,10,9,7,5,3,0,-2,-5,-7,-10,-11,-12,-13,-13,-12,-11,-10,-8,-6,-4,-2,0,2,1,4,6,8,10,12,14,15,16,17,17,17,16,14,12,9,5,0,-4,-9,-13,-16,-18,-19,-20,-19,-18,-17,-15,-13,-11,-9,-7,-5,-3,-1,1,3,4,6,7,9,10,11,12,13,14,14,14,14,13,11,10,7,4,1,-2,-6,-8,-11,-13,-14,-14,-14,-14,-12,-11,-9,-7,-5,-3,-1,1,1,3,5,8,10,12,14,15,17,18,18,18,17,15,13,9,5,-1,-6,-11,-15,-19,-21,-22,-22,-22,-21,-19,-17,-15,-13,-11,-9,-6,-4,-2,1,3,5,7,9,10,12,14,15,16,17,18,18,18,17,15,13,10,6,2,-2,-6,-9,-12,-14,-15,-16,-16,-15,-14,-12,-10,-9,-6,-4,-2,1,0,2,5,7,10,12,14,16,17,18,19,19,18,16,13,9,3,-3,-9,-15,-19,-22,-24,-25,-26,-25,-24,-22,-20,-18,-15,-13,-10,-8,-5,-2,0,3,5,8,10,12,15,17,19,20,22,22,23,23,22,20,18,14,10,5,0,-5,-10,-13,-15,-17,-17,-17,-16,-15,-14,-12,-10,-8,-5,-3,0,-2,1,4,6,9,11,13,15,17,18,19,18,17,15,12,7,0,-7,-14,-20,-24,-27,-29,-30,-29,-28,-27,-25,-23,-20,-17,-15,-12,-9,-6,-3,0,3,6,9,12,15,17,20,22,24,26,28,29,29,29,27,25,21,16,10,3,-3,-9,-13,-16,-18,-19,-19,-18,-17,-15,-14,-11,-9,-7,-4,-2,-4,-1,2,4,7,9,11,13,15,16,16,16,14,11,6,0,-7,-15,-22,-28,-31,-34,-34,-34,-33,-32,-30,-28,-25,-22,-19,-16,-13,-9,-6,-3,1,4,8,11,14,18,21,24,27,29,32,34,36,37,37,37,35,32,27,20,12,3,-6,-12,-17,-20,-21,-21,-21,-20,-18,-16,-14,-11,-9,-6,-4];
function declination(lat, lon) {
  if (!(lat >= -60 && lat <= 75) || !(lon >= -180 && lon <= 180)) return 0;
  const C = 73, i = (lat + 60) / 5, j = (lon + 180) / 5, i0 = Math.min(26, Math.floor(i)), j0 = Math.min(71, Math.floor(j)), fi = i - i0, fj = j - j0;
  const g = (a, b) => DECL[a * C + b];
  return (g(i0, j0) * (1 - fj) + g(i0, j0 + 1) * fj) * (1 - fi) + (g(i0 + 1, j0) * (1 - fj) + g(i0 + 1, j0 + 1) * fj) * fi;
}

/* Find the flagstick in a picture: a long, thin, nearly vertical line (bright or dark, or striped) near column cx.
   Works on a strip of the camera frame squeezed 2:1 vertically (the pole stays sharp across, which is what matters).
   Returns { x0, y0, x1, y1, w, score } (top and bottom of the pole) or null. */
const SCALES = [1, 2, 3, 5, 8];
function detect(img, cx, band) {
  const W = img.width, H = img.height, d = img.data, N = W * H;
  const xa = Math.max(9, Math.round(cx - band)), xb = Math.min(W - 10, Math.round(cx + band));
  const Y = new Float32Array(N), Cc = new Float32Array(N);
  for (let y = 0; y < H; y++) for (let x = xa - 8, i = y * W + x, p = i * 4; x <= xb + 8; x++, i++, p += 4) {
    const r = d[p], g = d[p + 1], b = d[p + 2]; Y[i] = 0.299 * r + 0.587 * g + 0.114 * b; Cc[i] = ((r + g) * 0.5 - b) * 0.6;
  }
  const R = new Float32Array(N), SW = new Uint8Array(N);
  let sum = 0, cnt = 0;
  for (let y = 0; y < H; y++) {
    for (let x = xa, i = y * W + xa; x <= xb; x++, i++) {
      let best = 0, bs = 1; const y0 = Y[i], c0 = Cc[i];
      // ridge: brighter (or darker) than both sides, in brightness or in yellow-vs-blue
      let r1 = 0, r2 = 0, r3 = 0, r5 = 0, r8 = 0, a, b, q;
      a = y0 - Y[i - 1]; b = y0 - Y[i + 1]; r1 = Math.max(Math.min(a, b), Math.min(-a, -b));
      a = c0 - Cc[i - 1]; b = c0 - Cc[i + 1]; q = Math.max(Math.min(a, b), Math.min(-a, -b)); if (q > r1) r1 = q;
      a = y0 - Y[i - 2]; b = y0 - Y[i + 2]; r2 = Math.max(Math.min(a, b), Math.min(-a, -b));
      a = c0 - Cc[i - 2]; b = c0 - Cc[i + 2]; q = Math.max(Math.min(a, b), Math.min(-a, -b)); if (q > r2) r2 = q;
      a = y0 - Y[i - 3]; b = y0 - Y[i + 3]; r3 = Math.max(Math.min(a, b), Math.min(-a, -b));
      a = c0 - Cc[i - 3]; b = c0 - Cc[i + 3]; q = Math.max(Math.min(a, b), Math.min(-a, -b)); if (q > r3) r3 = q;
      a = y0 - Y[i - 5]; b = y0 - Y[i + 5]; r5 = Math.max(Math.min(a, b), Math.min(-a, -b));
      a = c0 - Cc[i - 5]; b = c0 - Cc[i + 5]; q = Math.max(Math.min(a, b), Math.min(-a, -b)); if (q > r5) r5 = q;
      a = y0 - Y[i - 8]; b = y0 - Y[i + 8]; r8 = Math.max(Math.min(a, b), Math.min(-a, -b));
      a = c0 - Cc[i - 8]; b = c0 - Cc[i + 8]; q = Math.max(Math.min(a, b), Math.min(-a, -b)); if (q > r8) r8 = q;
      best = Math.max(r1, r2, r3, r5, r8); const k = best * 0.75;     // the narrowest scale that sees it ≈ its width
      bs = r1 >= k ? 1 : r2 >= k ? 2 : r3 >= k ? 3 : r5 >= k ? 5 : 8;
      R[i] = best; SW[i] = bs; sum += best; cnt++;
    }
  }
  const T = Math.max(14, 3.2 * sum / Math.max(1, cnt));
  const D = new Uint8Array(N);    // on/off, allowing ±1 px wobble
  for (let y = 0; y < H; y++) for (let x = xa + 1, i = y * W + x; x < xb; x++, i++) D[i] = (R[i - 1] > T || R[i] > T || R[i + 1] > T) ? 1 : 0;
  let best = null;
  const yc = H / 2;
  for (let a = -0.09; a <= 0.0901; a += 0.03) {
    for (let x = xa + 2; x < xb - 1; x++) {
      let start = -1, last = -1, n = 0;
      const close = () => {
        if (n < 10) return; const span = last - start + 1; if (n / span < 0.6) return;
        const sc = n * (1 - 0.35 * Math.abs(x - cx) / Math.max(1, band));
        if (!best || sc > best.score) best = { x, a, y0: start, y1: last, n, score: sc };
      };
      for (let y = 0; y < H; y++) {
        const xr = Math.round(x + a * (y - yc)); if (xr <= xa || xr >= xb) continue;
        if (D[y * W + xr]) {
          if (start < 0) { start = y; n = 0; }
          else if (y - last > Math.max(3, 0.25 * (last - start))) { close(); start = y; n = 0; }
          last = y; n++;
        }
      }
      if (start >= 0) close();
    }
  }
  if (!best) return null;
  // trim loose ends (noise the gap allowance picked up): the ends must be solid
  const on = y => { const xr = Math.round(best.x + best.a * (y - yc)); return D[y * W + xr] === 1; };
  const solid = (y, dir) => { let k = 0; for (let j = 0; j < 4; j++) if (on(y + dir * j)) k++; return k >= 3; };
  while (best.y1 - best.y0 > 12 && !solid(best.y0, 1)) best.y0++;
  while (best.y1 - best.y0 > 12 && !solid(best.y1, -1)) best.y1--;
  // width along the pole, and the line through the ridge centres
  const ws = [], pts = [];
  for (let y = best.y0; y <= best.y1; y++) {
    const xr = Math.round(best.x + best.a * (y - yc)); let m = -1, mx = xr;
    for (let x = xr - 1; x <= xr + 1; x++) { const v = R[y * W + x]; if (v > m) { m = v; mx = x; } }
    if (m > T) { ws.push(SW[y * W + mx]); pts.push([mx, y]); }
  }
  ws.sort((p, q) => p - q); const w = ws[ws.length >> 1] || 1;
  const span = best.y1 - best.y0 + 1;
  if (span < 12 * w || span < 16) return null;    // a pole is ~130× as long as it is wide; legs, trunks and posts aren't
  let sy = 0, sx = 0, syy = 0, sxy = 0; for (const [x, y] of pts) { sy += y; sx += x; syy += y * y; sxy += x * y; }
  const n = pts.length, q = (n * sxy - sx * sy) / Math.max(1e-6, n * syy - sy * sy), p = (sx - q * sy) / n;
  return { x0: p + q * best.y0, y0: best.y0, x1: p + q * best.y1, y1: best.y1, w, score: best.score, fill: best.n / span,
    cut: best.y0 <= 10 ? 'top' : best.y1 >= H - 11 ? 'bottom' : null };   // an end runs off the picture
}

/* Distance and direction from the pole's ends in full-frame pixels.
   m: { x0, y0, x1, y1 } (top, bottom); cam: { W, H, f (px), pitch (° camera up from level, 0 if unknown) }.
   The pole is vertical in the world, so its slope in the picture tells the roll; the tilt sensor gives the pitch. */
function measure(m, cam, pinH) {
  const cx = cam.W / 2, cy = cam.H / 2;
  let ux = m.x1 - m.x0, uy = m.y1 - m.y0; const L = Math.hypot(ux, uy) || 1; ux /= L; uy /= L;    // down the pole
  const v0 = (m.x0 - cx) * ux + (m.y0 - cy) * uy, v1 = (m.x1 - cx) * ux + (m.y1 - cy) * uy;      // along "down"
  const h = (((m.x0 + m.x1) / 2 - cx) * uy - ((m.y0 + m.y1) / 2 - cy) * ux);                        // across, to the right
  const p = (cam.pitch || 0) * DEG, e0 = p - Math.atan(v0 / cam.f), e1 = p - Math.atan(v1 / cam.f);
  const dist = pinH / Math.max(1e-4, Math.tan(e0) - Math.tan(e1));
  return { dist, side: Math.atan(h / cam.f) / DEG };
}

// The way the back camera points (° clockwise from magnetic north) and its tilt, from the W3C angles (alpha absolute)
function camDir(al, be, ga) {
  const a = al * DEG, b = be * DEG, g = ga * DEG;
  const E = -Math.cos(a) * Math.sin(g) - Math.sin(a) * Math.sin(b) * Math.cos(g);
  const Nn = -Math.sin(a) * Math.sin(g) + Math.cos(a) * Math.sin(b) * Math.cos(g);
  const U = -Math.cos(b) * Math.cos(g);
  return { heading: (Math.atan2(E, Nn) / DEG + 360) % 360, pitch: Math.asin(Math.max(-1, Math.min(1, U))) / DEG };
}
const circMean = hs => { let s = 0, c = 0; for (const h of hs) { s += Math.sin(h * DEG); c += Math.cos(h * DEG); } return (Math.atan2(s, c) / DEG + 360) % 360; };
const POINTS = ['N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW'];
const compassPt = h => POINTS[Math.round(h / 22.5) % 16];

/* ---------- the camera screen ---------- */
const FOV_LONG = 67;          // main camera, long side of a 16:9 video frame (iPhone 26 mm-equivalent lens)
let ui = null, st = null;
const ls = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; } };

function build() {
  const css = document.createElement('style');
  css.textContent = `
  #pinCam { position: fixed; inset: 0; z-index: 60; background: #000; color: #fff; font: 15px system-ui, -apple-system, sans-serif; touch-action: none; user-select: none; -webkit-user-select: none; }
  #pinCam video, #pinCam canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
  #pinCam video { object-fit: cover; }
  #pcTop { position: absolute; left: 0; right: 0; top: 0; padding: calc(env(safe-area-inset-top) + 10px) 14px 10px; background: linear-gradient(rgba(0,0,0,.6), transparent); display: flex; align-items: center; gap: 10px; }
  #pcHead { font-weight: 800; font-size: 20px; } #pcAcc { font-size: 12px; opacity: .8; } #pcX { margin-left: auto; font: inherit; font-size: 22px; color: #fff; background: rgba(0,0,0,.35); border: 0; border-radius: 50%; width: 40px; height: 40px; }
  #pcBot { position: absolute; left: 0; right: 0; bottom: 0; padding: 14px 14px calc(env(safe-area-inset-bottom) + 14px); background: linear-gradient(transparent, rgba(0,0,0,.75) 35%); text-align: center; }
  #pcMsg { font-size: 15px; line-height: 1.35; min-height: 42px; } #pcMsg b { font-size: 26px; color: #f2c230; }
  #pcBtns { display: flex; gap: 8px; justify-content: center; margin-top: 10px; flex-wrap: wrap; }
  #pcBtns button, #pcBtns select { font: inherit; font-weight: 700; color: #fff; background: rgba(255,255,255,.16); border: 1px solid rgba(255,255,255,.35); border-radius: 10px; padding: 9px 14px; }
  #pcBtns button.go { background: #f2c230; color: #1d2a12; border-color: #f2c230; } #pcBtns [hidden] { display: none; }
  #pcCal { margin-top: 8px; font-size: 12.5px; opacity: .8; text-decoration: underline; background: none; border: 0; color: #fff; font: inherit; font-size: 12.5px; }`;
  document.head.appendChild(css);
  const el = document.createElement('div'); el.id = 'pinCam'; el.hidden = true;
  el.innerHTML = `<video id="pcV" playsinline muted autoplay></video><canvas id="pcStill"></canvas><canvas id="pcO"></canvas>
    <div id="pcTop"><div><div id="pcHead">—</div><div id="pcAcc"></div></div><button id="pcX" aria-label="Close">✕</button></div>
    <div id="pcBot"><div id="pcMsg"></div>
      <div id="pcBtns"><button id="pcUse" class="go" hidden>⛳ Use this</button><button id="pcAgain" hidden>↻ Again</button>
        <select id="pcPin" title="Height of the flagstick above the green"><option value="2.134">7 ft flagstick</option><option value="2.438">8 ft flagstick</option></select></div>
      <button id="pcCal" hidden>Distance off? Tell it the real distance once to calibrate</button></div>`;
  document.body.appendChild(el);
  const $ = id => el.querySelector('#' + id);
  ui = { el, v: $('pcV'), still: $('pcStill'), o: $('pcO'), head: $('pcHead'), acc: $('pcAcc'), msg: $('pcMsg'), use: $('pcUse'), again: $('pcAgain'), pin: $('pcPin'), cal: $('pcCal'),
    work: document.createElement('canvas') };
  ui.pin.value = ls('pinCamH') || '2.134';
  ui.pin.onchange = () => { ls('pinCamH', ui.pin.value); if (st && st.lock) result(); };
  $('pcX').onclick = close;
  ui.again.onclick = () => { if (st) { st.lock = null; st.hist = []; st.tapX = null; ui.still.style.display = 'none'; ui.v.style.display = ''; showBtns(false); } };
  ui.use.onclick = () => { if (!st || !st.lock) return; const r = st.res, cb = st.onUse; close(); cb && cb(r.dist, r.bearing, r); };
  ui.cal.onclick = () => {
    if (!st || !st.lock) return;
    const yd = st.fmtUnit === 'm' ? 1 : 0.9144;
    const t = prompt(`Real distance to the flag, in ${st.fmtUnit === 'm' ? 'metres' : 'yards'} (paced or from a rangefinder):`);
    const v = parseFloat(t); if (!(v > 0.5)) return;
    const k = (+ls('pinCamK') || 1) * (v * yd) / st.res.dist; ls('pinCamK', String(Math.max(0.7, Math.min(1.4, k)))); result();
  };
  // tap: point at the pole (before it locks); drag the ends (after)
  let drag = null;
  ui.o.addEventListener('pointerdown', e => {
    if (!st) return; const P = toVid(e.clientX, e.clientY);
    if (st.lock) {
      const m = st.lock, sc = st.map.s, d0 = Math.hypot(P[0] - m.x0, P[1] - m.y0) * sc, d1 = Math.hypot(P[0] - m.x1, P[1] - m.y1) * sc;
      if (Math.min(d0, d1) < 44) { drag = d0 < d1 ? 0 : 1; ui.o.setPointerCapture(e.pointerId); }
    } else { st.tapX = P[0]; st.hist = []; }
  });
  ui.o.addEventListener('pointermove', e => {
    if (drag === null || !st || !st.lock) return; const P = toVid(e.clientX, e.clientY), m = st.lock;
    if (drag === 0) { m.x0 = P[0]; m.y0 = P[1]; } else { m.x1 = P[0]; m.y1 = P[1]; } result();
  });
  ui.o.addEventListener('pointerup', () => { drag = null; });
}
function toVid(x, y) { const M = st.map; return [(x - M.ox) / M.s, (y - M.oy) / M.s]; }
function showBtns(on) { ui.use.hidden = !on; ui.again.hidden = !on; ui.cal.hidden = !on; }

function onOri(e) {
  if (!st) return;
  let al = e.alpha;
  if (typeof e.webkitCompassHeading === 'number' && e.webkitCompassHeading >= 0) { al = 360 - e.webkitCompassHeading; st.acc = e.webkitCompassAccuracy; st.abs = true; }
  else if (e.absolute || e.type === 'deviceorientationabsolute') st.abs = true;
  else if (st.absSeen) return;               // Android sends both; keep the absolute one
  if (e.type === 'deviceorientationabsolute') st.absSeen = true;
  if (al == null || e.beta == null) return;
  const c = camDir(al, e.beta, e.gamma || 0);
  st.pitch = c.pitch;
  if (st.abs) { st.heads.push([performance.now(), c.heading]); if (st.heads.length > 40) st.heads.shift(); }
}

async function open(opts) {
  if (!ui) build();
  st = { onUse: opts.onUse, fmt: opts.fmt || (m => m.toFixed(1) + ' m'), fmtUnit: opts.unit || 'yd', guess: opts.guess, decl: declination(opts.lat, opts.lon),
    heads: [], pitch: null, abs: false, hist: [], lock: null, tapX: null, map: { s: 1, ox: 0, oy: 0 }, t: 0 };
  ui.el.hidden = false; ui.still.style.display = 'none'; ui.v.style.display = ''; showBtns(false);
  ui.msg.textContent = 'Starting the camera…'; ui.head.textContent = '—'; ui.acc.textContent = '';
  // compass permission first: iOS only asks inside the tap that opened this
  try { if (window.DeviceOrientationEvent && typeof DeviceOrientationEvent.requestPermission === 'function') await DeviceOrientationEvent.requestPermission(); } catch (e) {}
  addEventListener('deviceorientationabsolute', onOri); addEventListener('deviceorientation', onOri);
  try {
    const s = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } } });
    if (!st) { s.getTracks().forEach(t => t.stop()); return; }
    st.stream = s; ui.v.srcObject = s; await ui.v.play().catch(() => {});
  } catch (e) { ui.msg.textContent = 'Can’t open the camera. Allow camera access for this site and try again.'; return; }
  ui.msg.textContent = 'Point the middle of the screen at the flagstick and hold still';
  st.raf = requestAnimationFrame(loop);
}
function close() {
  removeEventListener('deviceorientationabsolute', onOri); removeEventListener('deviceorientation', onOri);
  if (st) { cancelAnimationFrame(st.raf); if (st.stream) st.stream.getTracks().forEach(t => t.stop()); }
  ui.v.srcObject = null; st = null; ui.el.hidden = true;
}

function heading() {
  if (!st.heads.length) return null;
  const now = performance.now(), hs = st.heads.filter(h => now - h[0] < 1200).map(h => h[1]);
  return hs.length ? (circMean(hs) + st.decl + 360) % 360 : null;
}
function cam() {
  const V = ui.v, W = V.videoWidth, H = V.videoHeight, L = Math.max(W, H);
  return { W, H, f: (L / 2) / Math.tan(FOV_LONG / 2 * DEG) * (+ls('pinCamK') || 1), pitch: st.pitch || 0 };
}

function loop(t) {
  if (!st) return; st.raf = requestAnimationFrame(loop);
  const V = ui.v, W = V.videoWidth, H = V.videoHeight;
  const hd = heading();
  ui.head.textContent = hd == null ? 'No compass' : `${Math.round(hd)}° ${compassPt(hd)}`;
  ui.acc.textContent = st.acc > 0 ? `compass ±${Math.round(st.acc)}°${st.acc > 15 ? ' · wave the phone in a figure 8' : ''}` : (st.pitch != null ? `tilt ${st.pitch > 0 ? '+' : ''}${Math.round(st.pitch)}°` : '');
  if (!W || !H) return;
  // fit the overlay to the screen like the video's object-fit: cover
  const sw = innerWidth, sh = innerHeight, dpr = Math.min(2, devicePixelRatio || 1), s = Math.max(sw / W, sh / H);
  st.map = { s, ox: (sw - W * s) / 2, oy: (sh - H * s) / 2 };
  if (ui.o.width !== Math.round(sw * dpr)) { ui.o.width = Math.round(sw * dpr); ui.o.height = Math.round(sh * dpr); }
  if (!st.lock && t - st.t > 110) { st.t = t; analyse(W, H); }
  draw(dpr);
}

function analyse(W, H) {
  const cxV = st.tapX != null ? st.tapX : W / 2, cw = Math.round(W * (st.tapX != null ? 0.3 : 0.5));
  const sx = Math.max(0, Math.min(W - cw, Math.round(cxV - cw / 2))), ah = Math.round(H / 2);
  const c = ui.work; if (c.width !== cw || c.height !== ah) { c.width = cw; c.height = ah; }
  const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(ui.v, sx, 0, cw, H, 0, 0, cw, ah);
  const r = detect(g.getImageData(0, 0, cw, ah), cxV - sx, cw / 2 - 10);
  st.cand = r ? { x0: sx + r.x0 + 0.5, y0: r.y0 * 2, x1: sx + r.x1 + 0.5, y1: r.y1 * 2 + 2 } : null;
  if (!st.cand) { st.hist = []; ui.msg.textContent = 'Point the middle of the screen at the flagstick and hold still'; return; }
  if (r.cut) { st.hist = []; ui.msg.textContent = r.cut === 'top' ? 'Tilt up a little: the top of the flag is off the screen' : 'Tilt down a little: the bottom of the pole is off the screen'; return; }
  const ms = measure(st.cand, cam(), +ui.pin.value);
  if (ms.dist < 3.2) { st.hist = []; ui.msg.textContent = 'Too close to measure: step back to 4 or more yards'; return; }
  st.hist.push({ m: st.cand, d: ms.dist }); if (st.hist.length > 6) st.hist.shift();
  ui.msg.textContent = 'Found it… hold still';
  if (st.hist.length >= 5) {
    const ds = st.hist.map(h => h.d).sort((a, b) => a - b), med = ds[ds.length >> 1];
    const xs = st.hist.map(h => (h.m.x0 + h.m.x1) / 2);
    if (ds.every(d => Math.abs(d - med) < med * 0.04) && Math.max(...xs) - Math.min(...xs) < W * 0.03) {
      const pick = st.hist.find(h => h.d === med);
      st.lock = Object.assign({}, pick.m);
      // freeze the picture so the ends can be checked and dragged
      const sc = ui.still; sc.width = W; sc.height = H; sc.getContext('2d').drawImage(ui.v, 0, 0, W, H);
      sc.style.objectFit = 'cover'; ui.still.style.display = ''; ui.v.style.display = 'none';
      st.lockHead = heading();
      if (navigator.vibrate) navigator.vibrate(30);
      result(); showBtns(true);
    }
  }
}

function result() {
  const ms = measure(st.lock, cam(), +ui.pin.value);
  const hd = st.lockHead;
  const bearing = hd == null ? (st.guess != null ? st.guess : null) : (hd + ms.side + 360) % 360;
  st.res = { dist: ms.dist, bearing, side: ms.side, compass: hd != null };
  ui.msg.innerHTML = `Flag <b>${st.fmt(ms.dist)}</b>` + (bearing == null ? '' : ` · ${Math.round(bearing)}° ${compassPt(bearing)}`) +
    `<br><small>${hd == null ? 'No compass on this device: it uses the direction of the flag on the map. ' : ''}Drag a gold mark if it isn’t on the top or the bottom of the pole.</small>`;
}

function draw(dpr) {
  const c = ui.o, g = c.getContext('2d'), M = st.map;
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, c.width, c.height);
  const P = (x, y) => [x * M.s + M.ox, y * M.s + M.oy];
  if (st.lock) { const sc = ui.still; g.drawImage(sc, M.ox, M.oy, sc.width * M.s, sc.height * M.s); }
  const m = st.lock || st.cand;
  if (!st.lock) {   // aim guide
    const ax = st.tapX != null ? P(st.tapX, 0)[0] : innerWidth / 2;
    g.strokeStyle = 'rgba(255,255,255,.55)'; g.lineWidth = 1.5; g.setLineDash([6, 8]);
    g.beginPath(); g.moveTo(ax, innerHeight * 0.18); g.lineTo(ax, innerHeight * 0.72); g.stroke(); g.setLineDash([]);
  }
  if (!m) return;
  const a = P(m.x0, m.y0), b = P(m.x1, m.y1);
  g.strokeStyle = st.lock ? '#f2c230' : 'rgba(242,194,48,.7)'; g.lineWidth = 3;
  g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
  for (const q of [a, b]) {
    g.beginPath(); g.moveTo(q[0] - 22, q[1]); g.lineTo(q[0] + 22, q[1]); g.stroke();
    if (st.lock) { g.beginPath(); g.arc(q[0], q[1], 14, 0, Math.PI * 2); g.stroke(); }
  }
}

window.PinFinder = { open, close, detect, measure, declination, camDir, _state: () => st };
})();
