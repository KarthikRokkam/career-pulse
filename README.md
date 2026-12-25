# CareerPulse — Direct Official Portal Sync + Live Website

This single repository hosts **both**:
1. Your **live CareerPulse website** (`docs/index.html`, hosted free on GitHub Pages) that reads directly from your `CareerPulse Live Tracker` Google Sheet.
2. A **free 6-hour GitHub Actions Python bot** (`fetch_jobs.py`) that pulls live India jobs & internships straight from official company Workday ATS JSON endpoints and official `.gov.in` / PSU recruitment pages into your Google Sheet — preserving your `My Status` and `Personal Notes`.

## 5-Minute Setup Guide

### Step 1 — Publish Your Google Sheet for the Website
1. Open your **CareerPulse Live Tracker** Google Sheet.
2. Click **Share → General access → Anyone with the link (Viewer)** so the website can read live rows.

### Step 2 — Create a Free Google Service Account (So GitHub Actions Can Write to Your Sheet)
1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a free project.
2. Enable **Google Sheets API** and **Google Drive API**.
3. Go to **IAM & Admin → Service Accounts → Create Service Account** → open it → **Keys → Add Key → Create new key (JSON)**.
4. Copy the service account email (looks like `careerpulse@...iam.gserviceaccount.com`), open your **CareerPulse Live Tracker** Sheet, and **Share** it with that email as **Editor**.

### Step 3 — Push to GitHub & Add Secrets
1. Create a new GitHub repository and upload all files from this ZIP (keeping `.github/workflows/sync_careers.yml` and `docs/index.html`).
2. In your GitHub repo, go to **Settings → Secrets and variables → Actions → New repository secret**:
   - `GOOGLE_CREDENTIALS_JSON`: Paste the entire contents of the Service Account JSON file.
   - `GEMINI_API_KEY` *(optional)*: Free API key from [Google AI Studio](https://aistudio.google.com/) to parse vacancies, fees, and deadlines from new government notices.

### Step 4 — Turn On Your Live Website & Test the Bot
1. **Website:** Go to **Settings → Pages → Build and deployment → Deploy from a branch → `main` / `/docs` → Save**. GitHub will publish your permanent live website URL (`https://<your-username>.github.io/<repo-name>/`).
2. **Bot:** Go to **Actions → CareerPulse Live Portal Sync → Run workflow** to run your first live sync immediately. After that, it runs automatically every 6 hours.

### Customizing Companies & Portals
Edit `config.json` to add or remove Workday portals, government sites, or ECE/VLSI/software role keywords without modifying Python code.
