// Show a report's progress in the app (reports/{uid}.items[]).
//   node report_status.js set <uid> <reportId> <status> [url]     status: issue | fix_pr | fixed | failed
//   node report_status.js mark-fixed <fixes dir>                    every report whose fix is now on main -> fixed
// Needs GOOGLE_APPLICATION_CREDENTIALS (the Firebase service account) and FIREBASE_PROJECT_ID, and `npm ci` in functions/.
const fs = require('fs'), path = require('path');
const fn = require('module').createRequire(path.join(__dirname, '../../functions/package.json'));
const { initializeApp } = fn('firebase-admin/app');
const { getFirestore } = fn('firebase-admin/firestore');
initializeApp({ projectId: process.env.FIREBASE_PROJECT_ID });
const db = getFirestore();
async function setReport(uid, id, patch) {
  const ref = db.doc('reports/' + uid);
  return db.runTransaction(async tx => {
    const s = await tx.get(ref); if (!s.exists) return false; let hit = false;
    const items = (s.data().items || []).map(it => { if (it.id !== id) return it; hit = true; return { ...it, ...patch }; });
    if (hit) tx.set(ref, { items }); return hit;
  });
}
(async () => {
  const [cmd, a, b, c, d] = process.argv.slice(2);
  if (cmd === 'set') {
    const patch = { status: c, statusAt: new Date().toISOString() }; if (d) patch.url = d;
    console.log('report', b, '->', c, (await setReport(a, b, patch)) ? '' : '(not found)');
  } else if (cmd === 'mark-fixed') {
    if (!fs.existsSync(a)) return;
    for (const f of fs.readdirSync(a).filter(f => f.endsWith('.json'))) {
      for (const fx of JSON.parse(fs.readFileSync(path.join(a, f), 'utf8')).fixes || []) {
        if (!fx.report || !fx.report.uid || !fx.report.id) continue;
        const s = await db.doc('reports/' + fx.report.uid).get();
        const it = s.exists && (s.data().items || []).find(x => x.id === fx.report.id);
        if (it && it.status !== 'fixed') { await setReport(fx.report.uid, fx.report.id, { status: 'fixed', statusAt: new Date().toISOString() }); console.log('fixed:', fx.report.id); }
      }
    }
  } else { console.error('usage: set <uid> <id> <status> [url] | mark-fixed <dir>'); process.exit(2); }
})().catch(e => { console.error(e); process.exit(1); });
