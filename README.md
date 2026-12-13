# Shortsmith

Type a topic, get a narrated vertical video (AI script, pictures, voice, captions), review it,
then upload or schedule it on YouTube. Each user brings their own Gemini API key.

## 1. Google setup
1. In Google Cloud Console create a project and enable **YouTube Data API v3**.
2. Configure the OAuth consent screen (External) and add the scopes
   `youtube.upload` and `youtube.readonly`.
3. Create an OAuth client of type **Web application**. Redirect URI:
   `http://localhost:8000/youtube/callback` (online: `https://YOUR-DOMAIN/youtube/callback`).
4. While the app is in Testing, add each person as a test user.

## 2. Settings
    cp .env.example .env
Fill in SECRET_KEY, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and CONTACT_EMAIL.
Never share or commit .env. Keep SECRET_KEY: changing it makes saved keys unreadable.

## 3a. Try it on your computer (needs Docker)
    docker compose build app
    docker compose run --rm -p 8000:8000 app
Then open http://localhost:8000.

## 3b. Put it online
1. Rent a small Linux server (2 CPU / 4 GB is a sensible start) and point a domain at it.
2. Install Docker, copy this folder over, and in .env set
   `DOMAIN=shorts.example.com` and `BASE_URL=https://shorts.example.com`.
3. `docker compose up -d --build`. Caddy gets the HTTPS certificate itself.
4. Back up the `data` volume.

## Before opening it to the public
- **YouTube API audit.** Until your project passes it, every uploaded video is locked to private,
  so public and scheduled publishing will not work. Apply through the YouTube API Services
  audit form.
- **Google OAuth verification.** In Testing, YouTube connections expire after 7 days. Unverified
  published apps show a warning and are capped at 100 users. Verification needs your domain,
  a privacy policy and terms (starter pages are at /privacy and /terms: edit them to be accurate).
- **Upload quota** is shared by all users (100 uploads a day by default). Check your console.
- Not built yet: email verification, password reset, payments. Login rate limiting is basic.
  Set `ALLOW_SIGNUP=false` to close registration once your users have accounts.

## AdSense
1. Put the site online on your own domain and set a real CONTACT_EMAIL.
2. Edit About, Privacy and Terms so they describe you accurately. Add your own guides
   (a template in app/templates plus a line in app/pages.py).
3. In AdSense add your site, set `ADSENSE_CLIENT=ca-pub-...` in .env and restart.
   This adds the ad code to public content pages, the account meta tag and /ads.txt.
4. In AdSense, under Privacy & messaging, publish the European regulations message
   (needed for personalised ads in the EEA, UK and Switzerland).
Ads are left off the logged-in pages, sign-in forms and legal pages. Approval is Google's
decision and these pages do not guarantee it.

## Costs
Each user's Gemini key is billed for text, images (one per scene, about 5 for 30 s) and voice.
Check current prices: https://ai.google.dev/gemini-api/docs/pricing

## Development
    pip install -r requirements.txt pytest
    python -m pytest tests          # Gemini and YouTube are faked; needs ffmpeg
    uvicorn app.main:app --reload
Model names can be changed with TEXT_MODEL, IMAGE_MODEL and TTS_MODEL in .env.
