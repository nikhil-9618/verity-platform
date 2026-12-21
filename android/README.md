# Android client — Deepfake Detection and Communication Verification

Native Android client for the FastAPI backend in this repository. The app has seven screens and
three capabilities: media authenticity analysis (audio and video shown separately), identity
verification, and communication security (request indicators plus recommended actions).

Hard rules that drive the code:

- **Audio and video results are always separate.** There is no `CombinedResult`, no merged score
  and no combined label anywhere in the app or the UI.
- **Detection is not identity proof.** Every result and report screen states this.
- **Real-time results are PROVISIONAL** until the backend returns a final classification from an
  uploaded file.
- **No fabricated predictions.** If the backend or a model is missing, the app shows an inline
  error. It never shows a placeholder score.
- **Untrusted media.** Files are checked by extension and magic bytes. Size and duration limits
  are enforced before upload. The app downloads media only through authenticated endpoints.
- **Consent gates capture.** The Real-time screen needs the consent checkbox before the microphone
  or camera can start. Recording is off. Streams are held in memory only.
- **No secrets in the APK.** The base URL comes from `BuildConfig`; credentials are never stored
  in the project.

## Build requirements

- JDK 17
- Android SDK Platform 34 and Build-Tools 34.0.0 (`ANDROID_HOME` or `ANDROID_SDK_ROOT`)
- The Gradle wrapper is committed (`android/gradlew`, Gradle 8.7)
- `minSdk = 26`, `targetSdk = 34`, package root `com.yourorg.deepfake`

Build types (in `app/build.gradle.kts`):

| Type | Base URL | Notes |
|---|---|---|
| `debug` | `http://10.0.2.2:8000/` by default | `10.0.2.2` is the host loopback from the Android emulator. Cleartext is allowed only in debug (`res/xml/network_security_config_debug.xml`). |
| `release` | `https://api.example.invalid/` placeholder | Requires an HTTPS URL. R8 minification and resource shrinking are on. |

Set the URL with an environment variable or a Gradle property named `DEEPFAKE_API_BASE_URL`:

```bash
cd android
DEEPFAKE_API_BASE_URL=http://10.0.2.2:8000/ ./gradlew :app:assembleDebug
DEEPFAKE_API_BASE_URL=https://your-backend.example.com/ ./gradlew :app:assembleRelease
```

A non-HTTPS URL fails the release build on purpose. The URL is compiled into `BuildConfig` and is
shown read-only under Settings → Account. **Do not commit keystores.**

## Release signing

The release build reads `android/keystore/keystore.properties` when the file exists. Git ignores
the whole `android/keystore/` folder. Create it once:

```bash
cd android
mkdir -p keystore
export JAVA_HOME=/path/to/jdk17
keytool -genkeypair -v -keystore keystore/release.jks -alias verity-release \
  -keyalg RSA -keysize 4096 -validity 10000 -storetype PKCS12 \
  -dname "CN=Verity Platform Release, O=Verity Platform, C=US"
```

Then write `keystore/keystore.properties` (store it outside the repository backup if you prefer):

```properties
storeFile=keystore/release.jks
storePassword=<the password you typed>
keyAlias=verity-release
keyPassword=<the same password>
```

Build a signed APK:

```bash
DEEPFAKE_API_BASE_URL=https://your-backend.example.com/ ./gradlew :app:assembleRelease
```

The output is `app/build/outputs/apk/release/app-release.apk`. Without the properties file the
build still works and produces `app-release-unsigned.apk`.

Keep the keystore file and its password safe. Android accepts updates only when they are signed
with the same key. If the key is lost, users must uninstall and install again.

To sign an APK that already exists, align it first and then sign it:

```bash
BT=$ANDROID_HOME/build-tools/34.0.0
$BT/zipalign -p -f 4 app-release-unsigned.apk app-release-aligned.apk
$BT/apksigner sign --ks keystore/release.jks --ks-key-alias verity-release \
  --out app-release-signed.apk app-release-aligned.apk
$BT/apksigner verify --print-certs app-release-signed.apk
```

## On-device audio model (`audio_cnn.tflite`)

The binary is **not committed**. Git ignores `android/app/src/main/assets/audio_cnn.tflite`.
Generate it from the trained checkpoint, then copy both assets:

```bash
# from the repository root
.venv/bin/python scripts/export_audio_cnn_tflite.py \
  --checkpoint ml/artifacts/production/audio/audio_cnn_logmel.pt \
  --metadata ml/artifacts/production/audio/audio_cnn_logmel.metadata.json \
  --out-dir ml/artifacts/production/audio

cp ml/artifacts/production/audio/audio_cnn.tflite android/app/src/main/assets/audio_cnn.tflite
cp ml/artifacts/production/audio/audio_cnn_meta.json android/app/src/main/assets/audio_cnn_meta.json
```

If the asset is missing, Real-time audio shows an inline error and disables on-device screening.
The backend audio WebSocket still works.

### Model specification

| Item | Value |
|---|---|
| Architecture | `cnn_logmel` — 4 Conv2d + BatchNorm + ReLU + MaxPool blocks (16, 32, 64, 128), global average pool, Linear(128 → 2) |
| Model version | `dev-v0.4.0` |
| Status | `DEVELOPMENT_CALIBRATION_ONLY` |
| Dataset | LibriSpeech validation subset + Piper TTS (development calibration corpus) |
| Input tensor | `log_mel`, float32 `[1, 64, 201]` — raw dB Log-Mel |
| Output tensor | `logits`, float32 `[1, 2]` — `[genuine, manipulated]` |
| Score | `sigmoid(logit[1] / 0.500076)`, clamped for numerical safety |
| Thresholds | genuine ≤ `0.408301`; suspicious ≥ `0.596076`; between → `INCONCLUSIVE` |
| Score meaning | Not a calibrated probability. Development-only model. |

Preprocessing (identical in Python and Kotlin):

1. Mono PCM, 16 kHz, fixed 2.0 s window = 32,000 samples (pad with zeros or crop).
2. Remove the mean. Peak-normalize to 0.95 when peak > 1e-6. Silence stays silent.
3. Periodic Hann window of 400 samples, centered in n_fft = 512 (25 ms window, 10 ms hop = 160).
4. Reflect padding, 512-point FFT, power spectrum, 64 HTK Mel filters from 20 to 7600 Hz.
5. Power-to-dB (`10 * log10(max(power, 1e-10))`) with `top_db = 80`.
6. Per-sample standardization `(x - mean) / max(std_unbiased, 1e-5)` happens **inside the TFLite
   graph**.

The export script folds BatchNorm into the convolution weights and checks PyTorch/TFLite parity
(synthetic and waveform tests, max difference about `8e-7` on the exported checkpoint). Note: the
build prompt's generic section 6 mentions 80 Mel bins; the trained checkpoint and the backend
feature code use **64** bins. The app follows the actual exported model.

Model provenance caveat: this is a development calibration checkpoint. The backend reports it as
`DEVELOPMENT_CALIBRATION_ONLY`. Do not present its scores as benchmark-validated accuracy.

## Backend API mapping

Base path: `<API_BASE_URL>/api/v1/`. Auth uses a Bearer access token. The refresh token comes back
only as an HttpOnly cookie, so the app stores cookies in `EncryptedSharedPreferences` and uses a
Retrofit/OkHttp `TokenAuthenticator` with one refresh retry. A failed refresh clears tokens, the
cookie jar and the Room job cache, then sends the user back to Sign in.

| Screen | Endpoints |
|---|---|
| Login / Register | `POST auth/login`, `POST auth/register`, `POST auth/refresh`, `POST auth/logout`, `GET auth/me` |
| Dashboard | `GET analysis/summary`, `GET models`, `GET verification/sessions?status=PENDING` |
| Audio Analyzer | `POST media/upload` (multipart), `POST audio/analyze`, `GET analysis/{id}` (polling), `GET media/{id}/content`, `GET reports` |
| Video Analyzer | `POST media/upload`, `POST video/analyze`, `GET analysis/{id}` (polling), `GET media/{id}/content`, `GET reports` |
| Real-time Monitor | `WS realtime/audio`, `WS realtime/video`; handshake `{type:"start", token, consent:true, mode}`. Audio sends `{type:"audio", timestamp_ms, sample_rate:16000, pcm16_base64}`; video sends JPEG frames `{type:"video_frame", timestamp_ms, image_base64}`. |
| Communication Verification | `GET/POST/DELETE verification/identities`, `POST/GET verification/sessions`, `GET verification/{id}`, `POST verification/{id}/events`, `GET analysis/history?status=COMPLETED` |
| Reports | `GET reports`, `GET reports/{id}`, `GET reports/{id}/pdf` (authenticated download, then `FileProvider` + `ACTION_SEND`) |
| Settings | `GET models`, `GET auth/me` (through the session state) |

Real-time WebSocket close codes handled: 4400 (handshake), 4401 (auth), 4403 (consent/role), 1011
(model unavailable). Reconnects use exponential backoff. On disconnect the stream is marked
`TERMINATED`, and earlier rows stay labeled provisional.

## Screen notes

- **Login / Register**: one plain two-field form. Field errors appear under the failing field.
- **Dashboard**: summary line, recent investigations table, per-model status (ready/error) from
  `GET models`, pull-to-refresh.
- **Audio Analyzer**: pick WAV, MP3, FLAC or M4A. Client limit 100 MB / 300 s. After upload, the
  app shows waveform, spectrogram, time ruler, plain-text result block, segment table with
  tap-to-seek, collapsed model metadata, and limitations.
- **Video Analyzer**: pick MP4, MOV or AVI. Client limit 500 MB / 120 s. ExoPlayer with frame
  stepping, frame strip, evidence panel, frame timeline with tap-to-seek. One suspicious frame is
  never shown as conclusive.
- **Real-time Monitor**: consent checkbox (`I consent to live analysis. Recording is off.`), Start
  audio, Start video, Stop all. Two panes stack in portrait and sit side by side in landscape.
  Audio rows show on-device (TFLite) and backend results separately, both `PROVISIONAL`, with
  latency. Video preview uses CameraX; sampled frames go to the backend WebSocket. Streams are
  never written to disk.
- **Communication Verification**: manage trusted contacts and registered identities, create a
  session (optional linked audio/video completed jobs), view separate Audio / Video / Identity
  lines, read-only request indicator checkboxes from backend rule matches, plain-prose assessment,
  three-step checklist (`Trusted callback`, `Challenge-response`, `Registered identity`) with
  `Record outcome` actions, recommended actions, audit events.
- **Reports**: document-style viewer with separate Audio, Video, Identity and Limitations sections,
  plus `Share PDF`.
- **Settings**: Account (email, base URL, sign out), Privacy (local cache retention, training
  consent, recording consent), Model performance (separate audio/video tables and metrics from
  `GET models`).

## Security and privacy

- Tokens: `EncryptedSharedPreferences` only. Tokens and media bytes are never logged.
- Media validation: magic bytes for WAV (`RIFF....WAVE`), MP3 (`ID3` or MPEG frame sync), FLAC
  (`fLaC`), M4A/MP4/MOV (`ftyp` at offset 4), AVI (`RIFF....AVI `). Wrong signature is rejected
  even when the extension matches.
- Local files: picked media is copied to app-private cache only for upload and deleted after
  upload. Playback uses an app-private cached copy of `GET media/{id}/content` and deletes it when
  leaving the screen. The PDF export lives in app-private cache and is deleted when the Reports
  view model is cleared. Nothing goes to shared external storage.
- Storage URLs from the backend (`content_url`, `artifact_url`) are never displayed or opened.
- No analytics or crash reporting SDK is included.
- ProGuard/R8 is enabled for release; debug logging is not used in release code paths.
- **Certificate pinning is optional and not enabled by default** (the backend host is not known at
  build time). To enable it, add an OkHttp `CertificatePinner` in `di/AppModule.kt` when building
  `OkHttpClient`, for example:

  ```kotlin
  CertificatePinner.Builder()
      .add("your-backend.example.com", "sha256/AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
      .build()
  ```

  Load pins from a build config field for release. Do not hard-code private keys in the repo.
  Test pin changes in debug first: a wrong pin blocks all API calls.

## Libraries

The stack follows the requested list: Kotlin, Jetpack Compose, MVVM + Repository, Navigation
Compose, Retrofit/OkHttp/Moshi, OkHttp WebSocket, CameraX, AudioRecord, TensorFlow Lite, Room,
EncryptedSharedPreferences, WorkManager, Hilt, Coroutines + Flow.

Two additions with reasons:

- `androidx.media3:media3-exoplayer` and `media3-ui` — ExoPlayer for the required Video Analyzer
  player.
- `androidx.compose.material:material` — only for `PullRefreshIndicator` / `pullRefresh` on the
  Dashboard (Material 3 in this Compose BOM does not ship pull-to-refresh).

## Project layout

```
android/
├── app/src/main/java/com/yourorg/deepfake/
│   ├── ui/{auth,dashboard,audio,video,verification,realtime,reports,settings}/
│   ├── ui/components/  theme/  AppRoot.kt (drawer + NavHost)
│   ├── data/{api,local,repository,ml,realtime,work}/
│   ├── domain/{model,usecase}/  util/
│   └── di/AppModule.kt
├── app/src/main/assets/audio_cnn.tflite  (generated locally, not committed)
├── app/src/main/assets/audio_cnn_meta.json
└── app/src/test/  (JVM unit tests)
```

`WorkManager` (`data/work/JobPollWorker.kt`) polls analysis jobs in the background with
exponential backoff when a job is still queued. It is scheduled by the Audio and Video screens
after upload. `AudioResult` and `VideoResult` are separate domain models; there is no
`CombinedResult` class.

## Tests and checks

Run commands from `android/` with `ANDROID_HOME` set and JDK 17 on `JAVA_HOME`:

```bash
./gradlew :app:compileDebugKotlin
./gradlew :app:testDebugUnitTest
./gradlew :app:assembleDebug
DEEPFAKE_API_BASE_URL=https://your-backend.example.com/ ./gradlew :app:assembleRelease
```

JVM unit tests in `app/src/test/java/com/yourorg/deepfake/` (15 tests):

- `FileSignatureValidatorTest` (5): accepts real WAV/MP3/FLAC/M4A/MP4/MOV/AVI headers; rejects
  mismatched magic bytes, unsupported extensions and short headers; enforces size and duration
  limits.
- `LogMelFeatureTest` (4): matches a golden vector from the Python `normalize_waveform` +
  `log_mel_spectrogram` path (7 sample points, min/max/mean, tolerance 0.05 dB); silence floors at
  −100 dB; short input padding; DC removal and 0.95 peak normalization.
- `ResultSeparationTest` (3): `AudioResultDto` JSON has no video fields; `VideoResultDto` JSON has
  no audio fields; both round-trip with separate classifications. No combined/overall key exists.
- `ConsentManagerTest` (3): capture is blocked without consent; consent is per mode; revoke blocks
  capture again.

Instrumented tests (`androidTest/`) are **not included**, because no emulator or device was
available in the build environment. The manual test matrix below covers the same flows.

## Device check list (first install)

1. `adb install app-release.apk`. Confirm the install succeeds and the launcher icon opens the app.
2. Confirm Settings → Account shows the backend URL that was compiled in. It must be `https://`.
3. Sign in and register a new account. Restart the app and confirm the session comes back.
4. Audio Analyzer: pick a real WAV under 300 s. Confirm the upload finishes, the result block
   shows `GENUINE`, `SUSPICIOUS` or `INCONCLUSIVE`, and the text says detection is not identity
   proof. Check the spectrogram and the segment table.
5. Video Analyzer: pick a short MP4 with one clear face. Confirm face frames are scored, playback
   works, and one suspicious frame is not shown as a final verdict.
6. Real-time audio: tick consent, start, speak for about 5 s, confirm on-device and backend rows
   are labeled PROVISIONAL. Untick consent and confirm Start is blocked.
7. Real-time video: allow the camera, confirm frames are sent and the preview does not record.
   Deny the camera permission and confirm an explanation appears.
8. Aeroplane mode: confirm each screen shows an inline error and no score.
9. Reports: open a report and use Share PDF. Confirm the Android share sheet gets a PDF.
10. Confirm no media or token files appear in shared storage. The app keeps files in its own
    private cache only.

Record the device model, Android version and the result of each step.

## Manual test matrix (to run on an emulator or device)

1. Login and register; verify inline field errors and that a killed/restarted app restores the
   session or returns to Sign in.
2. Upload genuine, synthetic, corrupted, unsupported and oversized audio/video files. Confirm
   inline validation errors and no fake result.
3. Stop the backend (or point the base URL to a closed port). Confirm every screen shows an inline
   error next to the failed element and no score.
4. Rotate during video playback. Confirm state and position survive.
5. Deny microphone or camera permission. Confirm capture stays off and an explanation appears.
6. Real-time: consent unchecked blocks Start. Toggle consent, Start audio, confirm `PROVISIONAL`
   rows and latency. Drop the network mid-stream; confirm `TERMINATED` and retained provisional
   rows. Confirm no files are written in the app cache for live audio or video.
7. Verification: add a trusted contact, create a session with linked audio/video jobs, submit a
   wrong callback reference, confirm failed attempts update, then submit the correct reference and
   confirm `VERIFIED`. Check the audit events.
8. Reports: open a report, check the four sections, tap `Share PDF`, confirm the Android share
   sheet receives a PDF. Sign out and confirm the cache is cleared.

## Known gaps and deviations

- **No resumable upload endpoint on the backend.** Uploads stream in 64 KiB chunks with progress
  and cancel. A retry starts again from zero. This is documented, not hidden.
- **Limits differ from backend defaults.** The app accepts audio up to 100 MB / 300 s and video up
  to 500 MB / 120 s. Backend defaults are 50 MB / 300 s / 120 s. If the server rejects the file,
  the error is shown inline. Change `MediaLimits` if you want exact parity.
- **Request indicators are read-only in the app.** The backend computes them from request text
  and does not accept manual flags.
- **Verification needs an active trusted identity.** Session creation requires a trusted contact
  (for callback/challenge) or a registered identity, and linked media jobs use the numeric
  analysis ID.
- **Offline cache is read-only convenience.** Room caches job details; analysis and verification
  still need the backend.
- **Live results are provisional.** On-device TFLite audio and backend WebSocket results are never
  presented as a final classification. A final result comes only from an uploaded file analysis.
- **Development model only.** `dev-v0.4.0` is `DEVELOPMENT_CALIBRATION_ONLY`. Backend dev metrics
  are shown as reported; absent metrics are shown as not reported.
- **Certificate pinning is not enabled** (documented above).
- **Instrumented tests are not included or run.** JVM unit tests pass, and debug/release builds
  compile; no emulator or physical device was available here to run the UI flows.
