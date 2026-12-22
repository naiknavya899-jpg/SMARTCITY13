# Smart City Issue Reporting System

Civic issue reporting platform with transparent rule-based category suggestions, GPS tracking, department routing, and Google Earth Engine geospatial analysis.

## Features

- **User Registration & Login** — JWT-based secure authentication
- **Category Suggestions** — Image color/texture heuristics and description keywords; these are not a trained or generative AI model
- **Priority Assignment** — High / Medium / Low based on severity keywords and heuristic scores
- **Department Routing** — Auto-assigns to Roads, Sanitation, Water, Electrical, etc.
- **GPS Location** — Browser geolocation + interactive map for precise issue location
- **Real-time Status Updates** — Full status history from submission to resolution
- **Admin Dashboard** — Interactive map, hotspot detection, analytics, complaint management
- **Google Earth Engine** — Satellite imagery analysis for geospatial hotspot enrichment

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | React 18, Vite, React Router, Leaflet |
| Backend | FastAPI, SQLAlchemy |
| Database | SQLite (dev) |
| AI | Custom NLP + image heuristics (extensible to ML models) |
| Geospatial | Leaflet/OSM + Google Earth Engine |

## Project Structure

```
smart-city-reporting/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entry point
│   │   ├── models.py            # Database models
│   │   ├── auth.py              # JWT authentication
│   │   ├── routes/                # API endpoints
│   │   └── services/
│   │       ├── ai_classifier.py # Combined AI pipeline
│   │       ├── nlp_analyzer.py  # Text analysis
│   │       ├── image_classifier.py
│   │       └── gee_service.py   # Google Earth Engine
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── src/
    │   ├── pages/               # Login, Report, Admin, etc.
    │   └── components/          # Map, ComplaintCard, etc.
    └── package.json
```

## Quick Start

### Prerequisites

- Python 3.10+
- Node.js 18+

### Backend

```bash
cd backend
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
copy .env.example .env       # Edit SECRET_KEY as needed
uvicorn app.main:app --reload --port 8000
```

API docs: http://127.0.0.1:8000/docs

### Frontend

```bash
cd frontend
npm install
npm run dev
```

App: http://localhost:5173

### Civique AI chat

The backend loads environment variables from `backend/.env` before reading its
settings. Add a real OpenAI API key to that file to enable AI-generated replies:

```env
APP_ENV=development
OPENAI_API_KEY=your_real_key_here
OPENAI_MODEL=gpt-4o-mini
```

Keep the key only in `backend/.env`; do not put it in frontend/Vite variables,
source code, logs, or commits. `backend/.env` is ignored by Git. The checked-in
`backend/.env.example` deliberately contains an empty key. Without a key, the
backend returns built-in Urban Eye guidance and, in development, a clear setup
message. Complaint status continues to come from the signed-in user's real
complaint records.

After changing `backend/.env`, restart the backend from the `backend` folder:

```powershell
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

Run the frontend separately from `frontend` with `npm run dev`. To verify AI
chat, sign in as a citizen and ask Civique: “How do I report a streetlight
problem?” Without a key, the same question receives built-in guidance and a
development configuration notice; with a valid key, it is answered by the
configured OpenAI model. The endpoint is `POST /api/chatbot/message` and
requires the citizen's normal login token.

### Default Admin Account

| Field | Value |
|-------|-------|
| Email | admin@smartcity.gov |
| Password | admin123 |

## Google Earth Engine Setup

1. Create a [Google Cloud project](https://console.cloud.google.com/) and enable Earth Engine
2. Create a service account and download the JSON key
3. Add to `backend/.env`:

```
GEE_SERVICE_ACCOUNT=your-service-account@project.iam.gserviceaccount.com
GEE_PRIVATE_KEY_PATH=C:/path/to/your-gee-key.json
GEE_PROJECT_ID=your-cloud-project-id
```

Keep the service-account key outside the frontend and out of version control. The admin dashboard's **Satellite change detection** workspace compares actual cloud-masked `COPERNICUS/S2_SR_HARMONIZED` composites for two non-overlapping date ranges, with RGB layers, NDVI-change tiles, scene counts, mean NDVI, and a threshold-based affected-area estimate. The report review drawer links directly to that workspace with the report coordinates selected. Satellite changes are contextual indicators, not proof of a reported incident. The existing water-leak review also has a separate GEE overlay/analysis path.

The current report category suggestion is rule-based, not AI. `OPENAI_API_KEY` is used by other optional features but does not enable report classification. A real AI classifier, calibrated confidence, and classification-correction history still require a separate integration; do not interpret the stored heuristic score as model confidence.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/auth/register` | Register citizen |
| POST | `/api/auth/login` | Login |
| POST | `/api/complaints` | Submit complaint (multipart) |
| GET | `/api/complaints/mine` | User's complaints |
| GET | `/api/admin/complaints` | All complaints (admin) |
| PATCH | `/api/admin/complaints/{id}` | Update status (admin) |
| GET | `/api/admin/analytics` | Analytics + hotspots (admin) |
| POST | `/api/admin/gee/change-detection` | Sentinel-2 before/after and NDVI comparison (admin) |

## Workflow

1. Citizen registers and logs in
2. Submits complaint with photo, description, and GPS
3. Rule-based heuristics suggest an issue category and priority; a user can choose the category
4. Complaint routed to the appropriate department
5. Admin views issues on interactive map with hotspot zones
6. GEE performs geospatial analysis on high-density areas
7. Admin updates status; citizen tracks progress in real time

## Complaint locations

The report form lets the citizen click the map or drag the marker to select a
location. Browser geolocation is requested only after the user selects **Use
my current location**. Each complaint card opens its own map using that
complaint's stored coordinates; complaints without coordinates are shown
without a map. The maps use Leaflet and the standard OpenStreetMap raster tile
service, with visible attribution. OSM tiles are best-effort and subject to the
[OpenStreetMap tile usage policy](https://operations.osmfoundation.org/policies/tiles/).
Do not bulk-download or prefetch tiles.

## Complaint photo and video evidence

Citizens must enter an address and attach a JPG/JPEG, PNG, or WebP photo up to
5 MB plus an MP4 video up to 50 MB and 60 seconds. The report form checks media
content and dimensions before submission, previews the selected evidence, and
allows lower-resolution evidence with a warning. The backend repeats the size
and content checks, generates safe filenames, stores media under `backend/uploads`,
and records dimensions and video duration. Existing complaint databases gain
the nullable evidence columns automatically at backend startup; no manual data
migration or new package is required. Upload progress is not displayed because
the current fetch-based API does not provide byte-level upload progress.

## SMS notifications

SMS is opt-in. During registration or later in **Profile → Notifications**, a
citizen enters a phone number with its country code and separately enables SMS
consent. Indian numbers are validated as 10-digit mobile numbers and stored in
country-code form; other numbers must use explicit international `+` notation
and valid E.164 length. Changing the number disables consent until the citizen
opts in again. Existing accounts default to SMS disabled.

Automatic notifications cover report submission, status changes, assignments,
inspection and evidence stages, investigation updates, and the water leakage
and waste verification workflow. Admins can preview and send a progress update
from a report drawer. The report owner sees the SMS notification history in the
user dashboard; report status history remains available as an in-app update.

### Simulation and delivery state

The default is `SMS_MODE=simulation`. It records notifications as `simulated`
and explicitly does not send an SMS. `queued` and `processing` are outbox
states; `accepted` means the provider accepted a request, not that a handset
received it. Delivery receipts are not currently configured. `skipped` records
missing/invalid numbers or disabled consent; `failed` records non-retryable or
exhausted provider errors. Temporary failures retry with exponential backoff
up to five attempts. Admins can retry failed records. Unique event keys prevent
the app from queueing the same report event twice. Provider acceptance followed
by a process crash before the database commit can still cause a duplicate
because end-to-end exactly-once delivery requires provider idempotency.

The outbox stores the report/user IDs, event and approved template key, a
message snapshot, masked phone reference, attempt state, timestamps, provider
reference, and sanitized error category. Full phone numbers and credentials
are never returned in admin or user notification history. Admin progress text
is stripped of email addresses and phone-like strings before SMS insertion.

### Configure MSG91 for deployment

1. Create a MSG91 account and obtain its Authkey. Keep it server-side in
   `backend/.env`; never add it to frontend environment variables or source
   control.
2. Complete MSG91 and telecom operator onboarding. For India, configure the
   required Principal Entity, sender header, consent and DLT-approved content
   templates before enabling delivery. See [MSG91 Flow API](https://docs.msg91.com/sms/send-sms),
   [TRAI Advice to Senders](https://www.trai.gov.in/advice-to-senders), and
   [TCCCPR information](https://www.trai.gov.in/tcccpr).
3. Register one MSG91 Flow content template with this exact structure and
   variables, then set its ID as `MSG91_TEMPLATE_UPDATE`:

   `Smart City Reporting: Report #{VAR1} ({VAR2}) update: {VAR3}. {VAR4}. Log in to your dashboard for details.`

   `VAR1` is the report ID, `VAR2` the category, `VAR3` the event-specific
   label, and `VAR4` the short update. MSG91/telecom DLT approval must match
   the registered text and variable positions exactly.
4. Set `SMS_MODE=msg91`, `MSG91_AUTH_KEY`, and `MSG91_TEMPLATE_UPDATE` in the
   backend deployment environment. The four older event-specific template
   variables remain as compatibility fallbacks for existing registrations,
   Pending, In Progress, and Resolved notices.
5. Restart the backend worker and verify a test account in simulation mode
   before enabling live traffic. Real delivery requires valid credentials,
   approved sender/templates, a valid opted-in number, and provider balance.

Use `backend/.env.example` as the variable list; never commit real credentials.
Run SMS tests from the `backend` directory with
`.venv\\Scripts\\python.exe -m unittest discover -s tests -v` or the
equivalent Python environment command.

## License

MIT
# AI Pothole Analysis

The existing **Report an Issue** workflow includes pothole photo analysis. Select the **Pothole** issue category, choose or capture the issue photo, review the automatic YOLO result, then submit it with the rest of the report. Results appear in the saved issue details and inspection PDF; there is no separate pothole page.

## Configure pothole inference

Install the backend requirements in the backend virtual environment:

```powershell
cd backend
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Obtain trained YOLO pothole weights (`.pt`) from a suitable pothole dataset/model provider. The repository does not include model weights. Set the path in `backend/.env` (absolute paths are recommended), then restart FastAPI:

```dotenv
POTHOLE_MODEL_PATH=C:/models/pothole-segmentation.pt
POTHOLE_CONFIDENCE=0.25
```

Segmentation weights provide mask boundaries; detection-only weights get an OpenCV GrabCut boundary estimate within each detection, with a labeled bounding-box fallback if segmentation fails. Without configured weights the API returns HTTP 503 with setup instructions and does not create fake detections. Make sure weights use a pothole detection class.

## Measurements and image generation

Length, width, and area are initially reported in pixels. During upload, supply both a known reference marker width (cm) and its observed width (pixels) to calculate approximate physical measurements. Measurements assume the marker and damage share a road plane; a single scale cannot correct perspective. Physical area thresholds default to small (<100 cm²), medium (<500 cm²), large (≤1500 cm²), or very large, and can be configured with `POTHOLE_SMALL_MAX_CM2`, `POTHOLE_MEDIUM_MAX_CM2`, and `POTHOLE_LARGE_MAX_CM2`. Severity uses the first two calibrated area thresholds and remains unavailable without calibration. Depth is never inferred from a single 2D image.

Original and detection images are kept separately under `backend/uploads/pothole-analyses/`, and records are stored in the existing database. Optional future damage and repaired-road illustrations use the existing `OPENAI_API_KEY` with the OpenAI Responses image-generation tool. Configure `POTHOLE_IMAGE_MODEL` (default `gpt-image-2.5-sunburst`) in `backend/.env`. Users request both images explicitly after analysis; without a key, the API explains how to enable them. The outputs remain separate and never enter detection or measurement. Image generation incurs API usage charges.

PDF reports include source and detection images, detections, calibration state, measurements, GPS coordinates when entered, and explicit unavailable depth/visualization notes. Existing user authentication protects the analysis and report endpoints.

## Run the application

Use the existing project setup in the main README for starting the FastAPI server and Vite frontend. Sign in, open **Report Issue**, and select **Pothole**. The configured weights path must exist on the backend host. A failed or unavailable detection is shown clearly; reports can still be submitted without an AI result.
