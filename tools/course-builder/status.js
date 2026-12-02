// Report a course build's progress to Firestore (builds/{osm}, mirrored onto the requests; see functions/builds.js).
//   node status.js set <osm> <status> [reason] [courseId] [prUrl]
//   node status.js mark-live <path to courses.json>     builds in review whose course is now in the list -> live
// Needs GOOGLE_APPLICATION_CREDENTIALS (the Firebase service account) and FIREBASE_PROJECT_ID, and `npm ci` in functions/.
const path = require('path');
const fn = require('module').createRequire(path.join(__dirname, '../../functions/package.json'));
const { initializeApp } = fn('firebase-admin/app');
const { getFirestore } = fn('firebase-admin/firestore');
const { setBuild } = fn('./builds.js');
initializeApp({ projectId: process.env.FIREBASE_PROJECT_ID });
const db = getFirestore();
(async () => {
  const [cmd, a, b, reason, courseId, pr] = process.argv.slice(2);
  if (cmd === 'set') {
    const patch = { status: b };
    if (reason) patch.reason = reason.slice(0, 300);
    if (courseId) patch.courseId = courseId;
    if (pr) patch.pr = pr;
    if (process.env.GITHUB_RUN_ID) patch.run = `${process.env.GITHUB_SERVER_URL}/${process.env.GITHUB_REPOSITORY}/actions/runs/${process.env.GITHUB_RUN_ID}`;
    await setBuild(db, a, patch);
    console.log('build', a, '->', b);
  } else if (cmd === 'mark-live') {
    const live = new Set(require(path.resolve(a)).map(c => c.id));
    const snap = await db.collection('builds').where('status', '==', 'review').get();
    for (const d of snap.docs) if (live.has(d.get('courseId'))) { await setBuild(db, d.id, { status: 'live' }); console.log('live:', d.id, d.get('courseId')); }
  } else throw new Error('usage: status.js set <osm> <status> [reason] [courseId] [prUrl] | mark-live <courses.json>');
})().catch(e => { console.error(e.message); process.exit(1); });
