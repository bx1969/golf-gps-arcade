# Golf GPS & Arcade

Practice your real course before tee time, and get GPS yardages during your round. A single-page Three.js app built from OpenStreetMap, USGS lidar and aerial photos, moved here from its Claude artifact and set up to run on Firebase.

## Layout

```
public/                 the site (Firebase Hosting serves this folder as-is)
  index.html            the whole app
  firebase-shim.js      gives the app the storage / user / AI API it had as an artifact, backed by Firebase
  data/*.json           course packages (one per course) + us-courses.json search index
  data/photo/           aerial photos per hole (Augusta, Pebble Beach)
  img/                  course card and hero images
  mp/                   MediaPipe Pose (on-device swing tracking), from @mediapipe/pose 0.5.1675469404
functions/              Cloud Functions: hourly course weather, and the Claude call that reads pin sheets
firestore.rules         who can read and write what
firebase.json           Hosting, Firestore, Functions and emulator config
.github/workflows/      deploys on every push to main, preview channels for pull requests
```

## How the artifact features map to Firebase

| In the artifact | On Firebase |
| --- | --- |
| `window.claude.use('db')`: shared reports, course requests, weather, per-user settings | Cloud Firestore (compat SDK), same document paths |
| `window.claude.use('user')`: the signed-in Claude user | Firebase Auth, anonymous sign-in (one uid per device/browser) |
| `window.claude.use('sample')`: Claude reads a photo of a pin sheet | `sample` callable function → Anthropic API |
| The hourly weather task | `weatherHourly` scheduled function → Open-Meteo |

Firestore paths: `reports/{uid}`, `requests/{uid}` (readable by everyone, each user writes only their own), `weather/{courseId}` (written only by the function), `data/users/{uid}/{bag|swing|look|pins}` (private to that user).

If Firebase can't be reached, the app works the way the artifact did when opened signed out. Settings stay in local storage and the shared lists are hidden.

## One-time setup

You need a Google account and the [Firebase CLI](https://firebase.google.com/docs/cli) (`npm i -g firebase-tools`).

1. **Create the project.** Go to [console.firebase.google.com](https://console.firebase.google.com), click *Add project* and give it an ID. `.firebaserc` uses `golf-gps-arcade`; change it if your ID is different.
2. **Upgrade to the Blaze plan.** Cloud Functions and scheduled jobs need it. At this app's size, usage should stay inside the free allowance.
3. **Turn on the services:**
   - *Security → Authentication → Get started → Sign-in method → Anonymous → Enable → Save*
   - *Databases & Storage → Firestore → Add database*: Standard edition, Database ID `(default)`, location `nam5 (United States)`, production mode
   - Hosting needs no console step; the first `firebase deploy` creates the site
4. **Add the Anthropic API key** (only needed for reading pin sheets from a photo):
   ```sh
   firebase login
   firebase use golf-gps-arcade
   firebase functions:secrets:set ANTHROPIC_API_KEY
   ```
5. **Deploy:**
   ```sh
   (cd functions && npm install)
   firebase deploy
   ```
   The site goes live at `https://<project-id>.web.app`.

### Automatic deploys from GitHub

`.github/workflows/deploy.yml` deploys Hosting, rules and functions on every push to `main`, and posts a preview URL on pull requests. To enable it:

1. In Google Cloud console → *IAM & Admin → Service accounts*, create a service account in the project. Give it these roles: **Firebase Admin**, **Cloud Functions Admin**, **Service Account User**, **Secret Manager Admin**, **Cloud Scheduler Admin**, **Artifact Registry Administrator**, **Cloud Build Editor** and **Service Usage Admin**. Then create a JSON key for it.
   (Or run `firebase init hosting:github`, which creates a Hosting-only account and secret for you. You'd still need to add the extra roles for functions.)
2. In this GitHub repo → *Settings → Secrets and variables → Actions*:
   - secret `FIREBASE_SERVICE_ACCOUNT` = the whole JSON key
   - variable `FIREBASE_PROJECT_ID` = your project ID
3. Store the Anthropic key in Google Cloud console → *Security → Secret Manager → Create secret*, named `ANTHROPIC_API_KEY`.
4. Run the workflow: *Actions → Deploy to Firebase → Run workflow*, or push to `main`.

## Run locally

```sh
(cd functions && npm install)
firebase emulators:start
```

Open http://localhost:5000. On `localhost` the page talks to the Auth, Firestore and Functions emulators. Set `window.FIREBASE_USE_PROD = true` before `firebase-shim.js` loads to use the real project instead.

## Adding a course

Put the course package in `public/data/<id>.json`. Put its card image in `public/img/<id>.jpg` and any hole photos in `public/data/photo/<id>-<hole>.jpg`. Add an entry to the `COURSES` array near the top of the first `<script>` in `index.html`, and add its centre to `COURSES` in `functions/index.js` so it gets live weather.
