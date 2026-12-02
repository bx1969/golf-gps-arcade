// Cloud Functions for Golf GPS & Arcade.
//   weatherHourly  - every hour, saves the current wind/temperature for each course to weather/{courseId}
//                    (the game uses a reading for up to 3 hours, then falls back to made-up wind)
//   sample         - callable; sends a prompt + images to Claude and returns the JSON reply
//                    (used to read pin sheets from a photo). Needs the ANTHROPIC_API_KEY secret.
const { onSchedule } = require('firebase-functions/v2/scheduler');
const { onCall, HttpsError } = require('firebase-functions/v2/https');
const { defineSecret } = require('firebase-functions/params');
const { initializeApp } = require('firebase-admin/app');
const { getFirestore } = require('firebase-admin/firestore');
const logger = require('firebase-functions/logger');

initializeApp();
const REGION = 'us-central1';
const ANTHROPIC_API_KEY = defineSecret('ANTHROPIC_API_KEY');

// Course centres. Add a line here when a new course package is added to public/data.
const COURSES = [
  { id: 'hearthstone-jackrabbit', lat: 29.8921, lon: -95.6267 },
  { id: 'high-meadow-ranch', lat: 30.1638, lon: -95.736 },
  { id: 'jersey-meadow', lat: 29.8927, lon: -95.5753 },
  { id: 'memorial-park', lat: 29.7705, lon: -95.4345 },
  { id: 'augusta-national', lat: 33.5030, lon: -82.0230 },
  { id: 'pebble-beach', lat: 36.5680, lon: -121.9480 },
  { id: 'tpc-sawgrass', lat: 30.1975, lon: -81.3935 },
];

exports.weatherHourly = onSchedule({ schedule: 'every 60 minutes', region: REGION, timeoutSeconds: 120 }, async () => {
  const db = getFirestore();
  const q = new URLSearchParams({
    latitude: COURSES.map(c => c.lat).join(','),
    longitude: COURSES.map(c => c.lon).join(','),
    current: 'temperature_2m,wind_speed_10m,wind_direction_10m,wind_gusts_10m,surface_pressure',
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
