// Firebase adapter.
//
// As a Claude artifact, the page reached its shared storage, the signed-in user and Claude itself through
// window.claude.use('db' | 'user' | 'sample'). This file provides the same three things on Firebase, so the
// game code runs unchanged:
//   db     -> Cloud Firestore (compat API: db.doc(path).get()/set(), db.collection(path).get()/onSnapshot())
//   user   -> Firebase Auth; every visitor is signed in anonymously, so each device gets its own uid
//   sample -> the `sample` callable Cloud Function (functions/index.js), which sends the prompt and images to Claude
//
// The Firebase config comes from /__/firebase/init.json, which Firebase Hosting (and the Hosting emulator) serve
// automatically, so no keys live in this repo. If it can't be loaded, every use() resolves to null and the page
// falls back exactly as it did when the artifact was opened signed-out (local storage only, no shared lists).
(function () {
  let ready = null;
  function init() {
    if (ready) return ready;
    ready = (async () => {
      if (!window.firebase) return null;
      let cfg = window.FIREBASE_CONFIG || null;
      if (!cfg) {
        try { const r = await fetch('/__/firebase/init.json', { cache: 'no-cache' }); if (r.ok) cfg = await r.json(); } catch (e) {}
      }
      if (!cfg) { console.warn('[firebase-shim] no Firebase config; running offline'); return null; }
      const app = firebase.apps.length ? firebase.app() : firebase.initializeApp(cfg);
      const auth = firebase.auth();
      if (/^(localhost|127\.0\.0\.1)$/.test(location.hostname) && !window.FIREBASE_USE_PROD) {   // `firebase emulators:start`
        auth.useEmulator('http://127.0.0.1:9099');
        firebase.firestore().useEmulator('127.0.0.1', 8080);
        firebase.functions().useEmulator('127.0.0.1', 5001);
      }
      if (!auth.currentUser) {
        await new Promise(res => { const off = auth.onAuthStateChanged(u => { off(); res(u); }); });
        if (!auth.currentUser) { try { await auth.signInAnonymously(); } catch (e) { console.warn('[firebase-shim] anonymous sign-in failed', e); } }
      }
      return app;
    })();
    return ready;
  }

  const blobToB64 = b => new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1]); r.onerror = rej; r.readAsDataURL(b); });

  async function use(name) {
    const app = await init();
    if (!app) return null;
    if (name === 'db') return firebase.firestore();
    if (name === 'user') {
      return {
        id: async () => (firebase.auth().currentUser && firebase.auth().currentUser.uid) || null,
        name: async () => (firebase.auth().currentUser && firebase.auth().currentUser.displayName) || null,
      };
    }
    if (name === 'sample') {
      const call = firebase.functions().httpsCallable('sample', { timeout: 180000 });
      return {
        limits: async () => ({ images: { maxCount: 3 } }),
        json: async (prompt, opt) => {
          opt = opt || {};
          const images = [];
          for (const b of opt.images || []) images.push({ media_type: b.type || 'image/jpeg', data: await blobToB64(b) });
          const job = call({ prompt, images, tier: opt.modelTier || 'default' });
          if (opt.signal) {
            const stop = new Promise((_, rej) => {
              if (opt.signal.aborted) rej(new DOMException('Aborted', 'AbortError'));
              opt.signal.addEventListener('abort', () => rej(new DOMException('Aborted', 'AbortError')), { once: true });
            });
            return (await Promise.race([job, stop])).data;
          }
          return (await job).data;
        },
      };
    }
    throw new Error('unknown capability ' + name);
  }

  window.claude = Object.assign(window.claude || {}, { use });
})();
