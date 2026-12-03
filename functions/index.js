// Cloud Functions for Golf GPS & Arcade.
//   weatherHourly  - every hour, saves the current wind/temperature for each course to weather/{courseId}
//                    (the game uses a reading for up to 3 hours, then falls back to made-up wind)
//   sample         - callable; sends a prompt + images to Claude and returns the JSON reply
//                    (used to read pin sheets from a photo). Needs the ANTHROPIC_API_KEY secret.
//   courseRequested - when someone requests a course, queues a build of it (builds/{osmId}, see builds.js)
//   courseReported - when a player reports a problem, hands it to .github/workflows/course-report.yml (issue + automatic fix)
//   buildQueue     - every hour, starts queued builds (at most DAILY_BUILDS a day) by asking GitHub Actions to run
//                    .github/workflows/build-course.yml. Needs the COURSE_BOT_TOKEN secret (a GitHub token).
const { onSchedule } = require('firebase-functions/v2/scheduler');
const { onCall, HttpsError } = require('firebase-functions/v2/https');
const { onDocumentWritten } = require('firebase-functions/v2/firestore');
const { defineSecret } = require('firebase-functions/params');
const { initializeApp } = require('firebase-admin/app');
const { getFirestore, FieldValue, Timestamp } = require('firebase-admin/firestore');
const logger = require('firebase-functions/logger');

initializeApp();
const REGION = 'us-central1';
const ANTHROPIC_API_KEY = defineSecret('ANTHROPIC_API_KEY');
const COURSE_BOT_TOKEN = defineSecret('COURSE_BOT_TOKEN');
const COURSE_REPO = 'bx1969/golf-gps-arcade';   // where build-course.yml runs
const DAILY_BUILDS = 6;                          // cap on builds started per 24 h (Actions minutes, Claude calls)
const { setBuild, mirror } = require('./builds');

// The deployed site's own data files (course list, search index), so the functions always match what's live.
function siteUrl() {
  if (process.env.SITE_URL) return process.env.SITE_URL;
  const project = process.env.GCLOUD_PROJECT || JSON.parse(process.env.FIREBASE_CONFIG || '{}').projectId;
  return `https://${project}.web.app`;
}
const siteCache = {};
async function siteData(path, maxAgeMs = 10 * 60e3) {
  const c = siteCache[path];
  if (c && Date.now() - c.at < maxAgeMs) return c.data;
  const r = await fetch(siteUrl() + '/' + path + '?t=' + Date.now());
  if (!r.ok) throw new Error(path + ' ' + r.status);
  const data = await r.json(); siteCache[path] = { at: Date.now(), data }; return data;
}

exports.weatherHourly = onSchedule({ schedule: 'every 60 minutes', region: REGION, timeoutSeconds: 120 }, async () => {
  const db = getFirestore();
  const COURSES = (await siteData('data/courses.json', 0)).filter(c => c.lat != null && c.lon != null);
  const q = new URLSearchParams({
    latitude: COURSES.map(c => c.lat).join(','),
    longitude: COURSES.map(c => c.lon).join(','),
    current: 'temperature_2m,wind_speed_10m,wind_direction_10m,wind_gusts_10m,surface_pressure,precipitation,weather_code,cloud_cover',
    wind_speed_unit: 'mph',
    temperature_unit: 'fahrenheit',
  });
  const r = await fetch('https://api.open-meteo.com/v1/forecast?' + q);
  if (!r.ok) throw new Error('open-meteo ' + r.status);
  let j = await r.json();
  if (!Array.isArray(j)) j = [j];
  const batch = db.batch();
  COURSES.forEach((c, i) => {
    const cur = j[i] && j[i].current;
    if (!cur) return;
    batch.set(db.doc('weather/' + c.id), {
      at: new Date().toISOString(),
      wind_mph: cur.wind_speed_10m,
      wind_from: cur.wind_direction_10m,
      gust_mph: cur.wind_gusts_10m,
      temp_f: cur.temperature_2m,
      pressure_hpa: cur.surface_pressure,
      rain_mmh: cur.precipitation,   // mm in the last hour (rain + showers + snow)
      code: cur.weather_code,        // WMO code: 51-67 drizzle/rain, 80-82 showers, 95-99 thunderstorm
      cloud: cur.cloud_cover,        // %
      source: 'open-meteo',
    });
  });
  await batch.commit();
  logger.info('weather saved', { courses: COURSES.length });
});

const MODELS = { complex: 'claude-opus-5-5', default: 'claude-sonnet-5-5' };

exports.sample = onCall({ region: REGION, secrets: [ANTHROPIC_API_KEY], timeoutSeconds: 180, memory: '512MiB' }, async req => {
  if (!req.auth) throw new HttpsError('unauthenticated', 'Sign-in required.');
  const { prompt, images = [], tier } = req.data || {};
  if (typeof prompt !== 'string' || !prompt || prompt.length > 20000) throw new HttpsError('invalid-argument', 'Bad prompt.');
  if (!Array.isArray(images) || images.length > 3) throw new HttpsError('invalid-argument', 'At most 3 images.');
  const content = [];
  for (const im of images) {
    if (!im || typeof im.data !== 'string' || !/^image\/(jpeg|png|webp|gif)$/.test(im.media_type)) throw new HttpsError('invalid-argument', 'Bad image.');
    content.push({ type: 'image', source: { type: 'base64', media_type: im.media_type, data: im.data } });
  }
  content.push({ type: 'text', text: prompt + '\n\nReply with only the JSON, no other text.' });

  const Anthropic = require('@anthropic-ai/sdk');
  const client = new Anthropic({ apiKey: ANTHROPIC_API_KEY.value() });
  const msg = await client.messages.create({
    model: MODELS[tier] || MODELS.default,
    max_tokens: 8000,
    messages: [{ role: 'user', content }],
  });
  const text = msg.content.filter(b => b.type === 'text').map(b => b.text).join('');
  const s = text.indexOf('{'), e = text.lastIndexOf('}');
  try { return JSON.parse(text.slice(s, e + 1)); }
  catch (err) { logger.warn('sample: reply was not JSON', { text: text.slice(0, 500) }); throw new HttpsError('internal', 'Claude did not return JSON.'); }
});

// ---------------------------------------------------------------- problem reports -> GitHub (issue, and a fix PR where it can)
// A player's report goes to .github/workflows/course-report.yml, which tags the owner in an issue and fixes missing / extra
// trees and false buildings automatically. At most REPORTS_PER_DAY per player are passed on; the rest wait as 'held'.
const REPORTS_PER_DAY = 10;
async function setReportItem(db, uid, itemId, patch) {
  const ref = db.doc('reports/' + uid);
  await db.runTransaction(async tx => {
    const snap = await tx.get(ref); if (!snap.exists) return;
    tx.set(ref, { items: (snap.data().items || []).map(it => it.id === itemId ? { ...it, ...patch } : it) });
  });
}
exports.courseReported = onDocumentWritten({ document: 'reports/{uid}', region: REGION, secrets: [COURSE_BOT_TOKEN] }, async event => {
  const before = event.data.before.exists ? event.data.before.data().items || [] : [];
  const after = event.data.after.exists ? event.data.after.data().items || [] : [];
  const seen = new Set(before.map(it => it.id));
  const fresh = after.filter(it => it && it.id && !seen.has(it.id) && (it.status || 'new') === 'new');
  if (!fresh.length) return;                     // our own status updates land here too, and stop here
  const db = getFirestore(), uid = event.params.uid;
  let sentToday = after.filter(it => it.sentAt && Date.now() - Date.parse(it.sentAt) < 864e5).length;
  for (const it of fresh) {
    if (sentToday >= REPORTS_PER_DAY) { await setReportItem(db, uid, it.id, { status: 'held' }); continue; }
    const report = { uid, id: it.id, course: it.course, hole: it.hole, cat: it.cat, note: String(it.note || '').slice(0, 500),
      lat: it.lat ?? null, lon: it.lon ?? null, surf: it.surf || null, ydsFromTee: it.ydsFromTee ?? null };
    const r = await fetch(`https://api.github.com/repos/${COURSE_REPO}/dispatches`, {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + COURSE_BOT_TOKEN.value(), Accept: 'application/vnd.github+json', 'User-Agent': 'golf-gps-arcade', 'X-GitHub-Api-Version': '2022-11-28' },
      body: JSON.stringify({ event_type: 'course-report', client_payload: { report } }),
    });
    if (!r.ok) { logger.error('report dispatch failed', { uid, item: it.id, status: r.status, body: (await r.text()).slice(0, 300) }); await setReportItem(db, uid, it.id, { status: 'error' }); continue; }
    sentToday++; await setReportItem(db, uid, it.id, { status: 'sent', sentAt: new Date().toISOString() });
    logger.info('report sent', { uid, item: it.id, course: it.course, hole: it.hole, cat: it.cat });
  }
});

// ---------------------------------------------------------------- course requests -> builds
const norm = t => String(t || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();

exports.courseRequested = onDocumentWritten({ document: 'requests/{uid}', region: REGION, secrets: [COURSE_BOT_TOKEN] }, async event => {
  const before = event.data.before.exists ? event.data.before.data().items || [] : [];
  const after = event.data.after.exists ? event.data.after.data().items || [] : [];
  const seen = new Set(before.map(it => it.id));
  const fresh = after.filter(it => it && it.id && !seen.has(it.id) && (it.status || 'new') === 'new');
  if (!fresh.length) return;                     // our own status updates land here too, and stop here
  const db = getFirestore(), uid = event.params.uid;
  const [courses, index] = await Promise.all([siteData('data/courses.json'), siteData('data/us-courses.json', 6 * 3600e3)]);
  for (const it of fresh) {
    try { await queueRequest(db, uid, it, courses, index); }
    catch (e) { logger.error('request not queued', { uid, item: it.id, err: String(e) }); }
  }
  await dispatchQueued(db);
});

async function setItem(db, uid, itemId, patch) {
  const ref = db.doc('requests/' + uid);
  await db.runTransaction(async tx => {
    const snap = await tx.get(ref); if (!snap.exists) return;
    tx.set(ref, { items: (snap.data().items || []).map(it => it.id === itemId ? { ...it, ...patch } : it) });
  });
}

async function queueRequest(db, uid, it, courses, index) {
  // requests typed by hand have no OSM id: look the course up in the search index by name and town
  let entry = it.osm ? index.find(c => c.o === it.osm) : null;
  if (!it.osm) {
    const n = norm(it.name), city = norm(it.city), st = norm(it.state);
    const hits = index.filter(c => norm(c.n) === n && (!city || norm(c.t) === city) && (!st || norm(c.s) === st || norm(c.s) === city));
    if (hits.length !== 1) { await setItem(db, uid, it.id, { statusNote: hits.length ? 'Several courses match; pick it in Find a Course' : 'Not found in the map index; pick it in Find a Course if it’s there' }); return; }
    entry = hits[0];
  }
  const osm = it.osm || entry.o;
  const built = courses.filter(c => c.osm === osm);
  if (built.length && (!it.which || built.some(c => norm(c.course).includes(norm(it.which))))) {
    await setItem(db, uid, it.id, { status: 'added', statusNote: '', courseId: built[0].id }); return;
  }
  if (entry && (entry.r < 2 || (entry.g || 0) < Math.min(9, entry.h || 9))) {
    await setItem(db, uid, it.id, { status: 'no_data', statusNote: `Only ${entry.g || 0} green${entry.g === 1 ? ' is' : 's are'} mapped in OpenStreetMap` }); return;
  }
  const ref = db.doc('builds/' + osm);
  const build = await db.runTransaction(async tx => {
    const snap = await tx.get(ref), me = { uid, itemId: it.id };
    if (snap.exists) { tx.update(ref, { requesters: FieldValue.arrayUnion(me) }); return { ...snap.data(), requesters: [...(snap.data().requesters || []), me] }; }
    const b = { osm, name: entry ? entry.n : it.name, city: entry ? entry.t || '' : it.city || '', state: entry ? entry.s || '' : it.state || '',
      which: it.which || '', holes: (entry && entry.h) || it.holes || null, status: 'queued', requesters: [me], createdAt: FieldValue.serverTimestamp() };
    tx.set(ref, b); return b;
  });
  await mirror(db, build);   // a repeat request picks up wherever that build already is
}

// start queued builds, oldest first, keeping to DAILY_BUILDS per 24 hours
async function dispatchQueued(db) {
  const since = Timestamp.fromMillis(Date.now() - 24 * 3600e3);
  const recent = (await db.collection('builds').where('dispatchedAt', '>', since).count().get()).data().count;
  let room = DAILY_BUILDS - recent; if (room <= 0) return;
  const queued = await db.collection('builds').where('status', '==', 'queued').get();
  const docs = queued.docs.sort((a, b) => (a.get('createdAt')?.toMillis() || 0) - (b.get('createdAt')?.toMillis() || 0));
  for (const d of docs) {
    if (room-- <= 0) break;
    // claim it first, so two triggers firing together can't start the same build twice
    const claimed = await db.runTransaction(async tx => {
      const s = await tx.get(d.ref); if (s.get('status') !== 'queued') return false;
      tx.update(d.ref, { status: 'dispatched', dispatchedAt: FieldValue.serverTimestamp() }); return true;
    });
    if (!claimed) continue;
    const b = d.data();
    const r = await fetch(`https://api.github.com/repos/${COURSE_REPO}/dispatches`, {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + COURSE_BOT_TOKEN.value(), Accept: 'application/vnd.github+json', 'User-Agent': 'golf-gps-arcade', 'X-GitHub-Api-Version': '2022-11-28' },
      body: JSON.stringify({ event_type: 'build-course', client_payload: { osm: b.osm, name: b.name, city: b.city, state: b.state, which: b.which, holes: b.holes } }),
    });
    if (!r.ok) {
      logger.error('dispatch failed', { osm: b.osm, status: r.status, body: (await r.text()).slice(0, 300) });
      await d.ref.update({ status: 'queued', dispatchedAt: FieldValue.delete() }); return;   // the hourly run tries again
    }
    await setBuild(db, b.osm, {});   // show "Starting the build" on the requests
    logger.info('build dispatched', { osm: b.osm, name: b.name });
  }
}

exports.buildQueue = onSchedule({ schedule: 'every 60 minutes', region: REGION, secrets: [COURSE_BOT_TOKEN], timeoutSeconds: 120 }, async () => {
  await dispatchQueued(getFirestore());
});
