// Course builds: one doc per requested course at builds/{osmId}, shared by the Cloud Functions and the build workflow
// (tools/course-builder/status.js). A build moves through
//   queued -> dispatched -> building -> review -> live        (or no_data / failed)
// and every request for that course mirrors it, so the request list in the app shows where it is.
const { FieldValue } = require('firebase-admin/firestore');

// how each build status reads on a request in the app (REQ_STATUS in index.html)
const ON_REQUEST = {
  queued: ['building', 'In line for the course builder'],
  dispatched: ['building', 'Starting the build'],
  building: ['building', 'Building from map, lidar and aerial data'],
  review: ['building', 'Built, waiting for a final check'],
  live: ['added', ''],
  no_data: ['no_data', ''],
  failed: ['failed', 'The build hit a problem; it will be looked at'],
};

async function mirror(db, build) {
  const [status, note0] = ON_REQUEST[build.status] || ['new', ''];
  const note = build.status === 'no_data' ? (build.reason || '') : note0;
  for (const r of build.requesters || []) {
    const ref = db.doc('requests/' + r.uid);
    await db.runTransaction(async tx => {
      const snap = await tx.get(ref); if (!snap.exists) return;
      const items = (snap.data().items || []).map(it => it.id === r.itemId ? { ...it, status, statusNote: note, ...(build.courseId ? { courseId: build.courseId } : {}) } : it);
      tx.set(ref, { items });
    });
  }
}

async function setBuild(db, osm, patch) {
  const ref = db.doc('builds/' + osm);
  await ref.set({ ...patch, updatedAt: FieldValue.serverTimestamp() }, { merge: true });
  const snap = await ref.get();
  await mirror(db, snap.data());
  return snap.data();
}

module.exports = { ON_REQUEST, mirror, setBuild };
