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
    const courses = require(path.resolve(a)), live = new Set(courses.map(c => c.id));
    const snap = await db.collection('builds').where('status', '==', 'review').get();
    for (const d of snap.docs) if (live.has(d.get('courseId'))) { await setBuild(db, d.id, { status: 'live' }); console.log('live:', d.id, d.get('courseId')); }
    // any other open request for a course that's on the site (made before builds were automatic, or added by hand)
    const norm = t => String(t || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
    const builtFor = it => {
      const here = courses.filter(c => it.osm ? c.osm === it.osm : norm(c.club || c.label) === norm(it.name));
      return here.find(c => !it.which || norm(c.course).includes(norm(it.which)) || norm(it.which).includes(norm(c.course)));
    };
    for (const d of (await db.collection('requests').get()).docs) {
      await db.runTransaction(async tx => {
        const s = await tx.get(d.ref); let n = 0;
        const items = (s.data().items || []).map(it => {
          const c = ['new', 'building', undefined].includes(it.status) && builtFor(it);
          if (!c) return it;
          n++; console.log('added:', it.name, '->', c.id);
          return { ...it, status: 'added', statusNote: '', courseId: c.id };
        });
        if (n) tx.set(d.ref, { items });
      });
    }
  } else throw new Error('usage: status.js set <osm> <status> [reason] [courseId] [prUrl] | mark-live <courses.json>');
})().catch(e => { console.error(e.message); process.exit(1); });
