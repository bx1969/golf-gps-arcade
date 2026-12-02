# Golf GPS & Arcade

Practice your real course before tee time, and get GPS yardages during your round. A single-page Three.js app built from OpenStreetMap, USGS lidar and aerial photos, moved here from its Claude artifact and set up to run on Firebase.

## Layout

```
public/                 the site (Firebase Hosting serves this folder as-is)
  index.html            the whole app
  firebase-shim.js      gives the app the storage / user / AI API it had as an artifact, backed by Firebase
  data/*.json           course packages (one per course), courses.json (the course list), us-courses.json (search index)
  data/photo/           aerial photos per hole (Augusta, Pebble Beach, TPC Sawgrass)
  img/                  course card and hero images
  mp/                   MediaPipe Pose (on-device swing tracking), from @mediapipe/pose 0.5.1675469404
functions/              Cloud Functions: hourly course weather, the Claude call that reads pin sheets, course requests -> builds
tools/course-builder/   scripts that build a course package from OSM, USGS lidar and NAIP (not deployed)
firestore.rules         who can read and write what
firebase.json           Hosting, Firestore, Functions and emulator config
.github/workflows/      deploy.yml: deploys on every push to main, preview channels for pull requests
                        build-course.yml: builds a requested course and opens a pull request with it
```

## How the artifact features map to Firebase

| In the artifact | On Firebase |
| --- | --- |
| `window.claude.use('db')`: shared reports, course requests, weather, per-user settings | Cloud Firestore (compat SDK), same document paths |
| `window.claude.use('user')`: the signed-in Claude user | Firebase Auth, anonymous sign-in (one uid per device/browser) |
| `window.claude.use('sample')`: Claude reads a photo of a pin sheet | `sample` callable function → Anthropic API |
| The hourly weather task | `weatherHourly` scheduled function → Open-Meteo |

Firestore paths: `reports/{uid}`, `requests/{uid}` (readable by everyone, each user writes only their own), `weather/{courseId}` and `builds/{osmId}` (written only by the functions and the build workflow), `data/users/{uid}/{bag|swing|look|pins}` (private to that user).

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

Requested courses are built automatically (below). To add one by hand: put the course package in `public/data/<id>.json`, its card image in `public/img/<id>.jpg` and any hole photos in `public/data/photo/<id>-<hole>.jpg`, and add an entry to `public/data/courses.json` (`img: true` if it has a card image; `lat`/`lon` give it live weather). Nothing in the code needs to change.

### Automatic builds from requests

1. Someone taps **Request** in Find a Course (or types a course into the request form). That writes `requests/{uid}`.
2. The `courseRequested` function checks it: already on the site → *Added*; fewer than 9 greens mapped → *Not enough map data*; a typed name it can't find in the search index stays *Requested* with a note. Otherwise it queues `builds/{osmId}` (ten people asking for one course share one build) and starts it through GitHub's `repository_dispatch`. At most 6 builds start a day; the hourly `buildQueue` function starts the rest.
3. `build-course.yml` runs `tools/course-builder/auto_build.py`: it picks the holes from OSM, finds the lidar, asks Claude (with web search) for the official scorecard and only uses it if it matches the map, builds the package, publishes a preview channel and opens a pull request with a summary and the preview link. The QA overlays are an artifact of the run. The pull request is opened by github-actions[bot] and mentions the repo owner, so GitHub notifies you (email, and the GitHub app if you use it). A course that can't be built, or a build that fails, opens an issue instead.
4. You check it and merge. `deploy.yml` puts it live and marks every request for it *Added*.

The request list in the app shows each step. To build a course by hand, run **Actions → Build a requested course → Run workflow** with its OSM id from `us-courses.json`. To retry a build that failed, delete its `builds/{osmId}` doc and request it again.

**One-time setup**

- Create a fine-grained GitHub token for this repository with **Contents: read and write** and **Pull requests: read and write**, and store it in Secret Manager as `COURSE_BOT_TOKEN` (or `firebase functions:secrets:set COURSE_BOT_TOKEN`). The functions use it to start builds. Do this **before** deploying them; the deploy fails while the secret is missing.
- In the GitHub repo, turn on *Settings → Actions → General → Workflow permissions → Allow GitHub Actions to create and approve pull requests*, so the build can open its pull requests.
- The scorecard search uses the `ANTHROPIC_API_KEY` from Secret Manager (or a GitHub secret of that name, if you add one). Without a key, courses are still built and the tee sets come from the mapped tee boxes.
- The first deploy of a Firestore-triggered function sets up Eventarc permissions. If the deploy from GitHub fails on an IAM error, run `firebase deploy --only functions` once from your own signed-in machine, or give the deploy service account **Project IAM Admin**.

### Building a package

`tools/course-builder/` holds the scripts. `auto_build.py` runs the whole chain for a requested course; the steps below are what it runs, for building one by hand. They need Python 3 with `numpy scipy opencv-python pillow pyproj shapely tifffile`. Work in a scratch folder outside the repo, with the course's lat/lon box (`LA0 LA1 LO0 LO1`, the course plus about 400 m):

```sh
python3 fetch_osm.py raw/tiles LA0 LA1 LO0 LO1          # OpenStreetMap, from api.openstreetmap.org
python3 osm_merge.py raw/tiles raw/osm.json
python3 fetch_dem.py raw/dem PROJECT LA0 LA1 LO0 LO1     # USGS 3DEP 1 m DEM; PROJECT is the lidar project name (TNM lists it)
python3 fetch_naip.py raw/naip 0.5 LA0 LA1 LO0 LO1       # NAIP aerial (R, G, B, near-infrared)
python3 build_course.py <id>.config.json                 # writes the package and the hole photos
python3 qa_render.py out/<id>.json out/photo qa          # outlines, tees and trees drawn over each hole photo
```

The config (see `tpc-sawgrass.config.json`) names the OSM `leisure=golf_course` relation, the prefix of the course's `golf=hole` names, the lidar project and dates, and the scorecard: par, handicap and the yardage of the four tee sets (back, middle, forward, short). The builder puts each tee set in the mapped tee box whose measured yardage matches the card, and on the hole line (on dry ground) when no box does, so the tee totals are measured and can differ slightly from the card. A green whose outline runs onto steep lidar is flagged `mismatch`, which shows the warning in the app.
