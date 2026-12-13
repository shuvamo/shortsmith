import hmac
import logging
import os
import re
import secrets
import shutil
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from . import config, db, pages, security, worker, youtube

logging.basicConfig(level=logging.INFO)
HERE = Path(__file__).parent
templates = Jinja2Templates(directory=HERE / "templates")

LANGUAGES = ["English", "Nepali", "Hindi", "Spanish"]
VOICES = ["Kore", "Puck", "Charon", "Zephyr", "Sulafat"]
STYLES = ["cinematic photo", "3D animation", "flat cartoon illustration", "watercolor"]
LENGTHS = [20, 30, 45, 60]


@asynccontextmanager
async def lifespan(app):
    db.init()
    if os.getenv("DISABLE_WORKER") != "1":
        worker.start()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, same_site="lax",
                   https_only=config.BASE_URL.startswith("https://"))
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


class LoginNeeded(Exception):
    pass


@app.exception_handler(LoginNeeded)
def login_needed(request, exc):
    return RedirectResponse("/login", 303)


def current_user(request: Request):
    uid = request.session.get("uid")
    user = uid and db.one("SELECT * FROM users WHERE id=?", uid)
    if not user:
        raise LoginNeeded()
    return user


async def csrf(request: Request):
    form = await request.form()
    sent = str(form.get("csrf", ""))
    if not sent or not hmac.compare_digest(sent.encode(), request.session.get("csrf", "").encode()):
        raise HTTPException(403, "Form expired. Go back, reload the page and try again.")


def page(request, name, **context):
    token = request.session.setdefault("csrf", secrets.token_hex(16))
    client = pages.publisher_id()
    context.update(adsense=f"ca-{client}" if client else "", csrf=token, flash=request.session.pop("flash", None),
                   logged_in=bool(request.session.get("uid")))
    return templates.TemplateResponse(request, name, context)


def back(request, url, message=None):
    if message:
        request.session["flash"] = message
    return RedirectResponse(url, 303)


# ---- accounts ----
attempts = defaultdict(list)


def throttle(request):
    ip = request.client.host if request.client else "?"
    now = time.time()
    attempts[ip] = [t for t in attempts[ip] if now - t < 600]
    if len(attempts[ip]) >= 10:
        raise HTTPException(429, "Too many attempts. Wait ten minutes.")
    attempts[ip].append(now)


@app.get("/signup")
def signup_page(request: Request):
    return page(request, "auth.html", mode="signup", allow=config.ALLOW_SIGNUP)


@app.get("/login")
def login_page(request: Request):
    return page(request, "auth.html", mode="login", allow=config.ALLOW_SIGNUP)


@app.post("/signup", dependencies=[Depends(csrf)])
def signup(request: Request, email: str = Form(...), password: str = Form(...)):
    throttle(request)
    if not config.ALLOW_SIGNUP:
        raise HTTPException(403, "Sign-ups are closed.")
    email = email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or len(password) < 10:
        return back(request, "/signup", "Use a valid email and a password of 10+ characters.")
    if db.one("SELECT 1 FROM users WHERE email=?", email):
        return back(request, "/signup", "That email already has an account.")
    uid = db.run("INSERT INTO users(email,password) VALUES(?,?)",
                 email, security.hash_password(password))
    request.session.clear()
    request.session["uid"] = uid
    return back(request, "/settings", "Welcome. Add your Gemini key and connect YouTube.")


@app.post("/login", dependencies=[Depends(csrf)])
def login(request: Request, email: str = Form(...), password: str = Form(...)):
    throttle(request)
    user = db.one("SELECT * FROM users WHERE email=?", email.strip().lower())
    if not user or not security.check_password(password, user["password"]):
        return back(request, "/login", "Wrong email or password.")
    request.session.clear()
    request.session["uid"] = user["id"]
    return back(request, "/")


@app.post("/logout", dependencies=[Depends(csrf)])
def logout(request: Request):
    request.session.clear()
    return back(request, "/login")


# ---- settings and YouTube ----
@app.get("/settings")
def settings(request: Request, user=Depends(current_user)):
    return page(request, "settings.html", user=user,
                google_ready=bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET))


@app.post("/settings/key", dependencies=[Depends(csrf)])
def save_key(request: Request, key: str = Form(...), user=Depends(current_user)):
    db.run("UPDATE users SET gemini_key=? WHERE id=?", security.encrypt(key.strip()), user["id"])
    return back(request, "/settings", "Gemini key saved.")


@app.get("/youtube/connect")
def youtube_connect(request: Request, user=Depends(current_user)):
    f = youtube.flow()
    url, state = f.authorization_url(access_type="offline", prompt="consent")
    request.session["oauth"] = {"state": state, "verifier": f.code_verifier}
    return RedirectResponse(url, 303)


@app.get("/youtube/callback")
def youtube_callback(request: Request, state: str = "", code: str = "",
                     user=Depends(current_user)):
    saved = request.session.pop("oauth", None)
    if not saved or not code or state != saved["state"]:
        return back(request, "/settings", "YouTube connection was cancelled or expired.")
    try:
        f = youtube.flow(state, saved["verifier"])
        f.fetch_token(code=code)
        name = youtube.channel_name(f.credentials)
    except Exception:
        logging.exception("OAuth failed")
        return back(request, "/settings",
                    "Could not connect. Allow both YouTube permissions and use an account with a channel.")
    db.run("UPDATE users SET youtube_token=?, youtube_channel=? WHERE id=?",
           security.encrypt(f.credentials.to_json()), name, user["id"])
    return back(request, "/settings", f"Connected to {name}.")


@app.post("/youtube/disconnect", dependencies=[Depends(csrf)])
def youtube_disconnect(request: Request, user=Depends(current_user)):
    youtube.revoke(user)
    db.run("UPDATE users SET youtube_token=NULL, youtube_channel=NULL WHERE id=?", user["id"])
    return back(request, "/settings", "YouTube disconnected.")


@app.post("/account/delete", dependencies=[Depends(csrf)])
def delete_account(request: Request, password: str = Form(...), user=Depends(current_user)):
    if not security.check_password(password, user["password"]):
        return back(request, "/settings", "Wrong password.")
    if db.one("SELECT 1 FROM videos WHERE user_id=? AND status IN ('generating','uploading')",
              user["id"]):
        return back(request, "/settings", "Wait for the running job to finish first.")
    youtube.revoke(user)
    ids = [r["id"] for r in db.all_("SELECT id FROM videos WHERE user_id=?", user["id"])]
    db.run("DELETE FROM users WHERE id=?", user["id"])
    for vid in ids:
        shutil.rmtree(worker.video_dir(vid), ignore_errors=True)
    request.session.clear()
    return back(request, "/signup", "Account deleted.")


# ---- videos ----
def own_video(video_id: int, user=Depends(current_user)):
    v = db.one("SELECT * FROM videos WHERE id=? AND user_id=?", video_id, user["id"])
    if not v:
        raise HTTPException(404, "Video not found.")
    return v


@app.get("/")
def home(request: Request):
    try:
        user = current_user(request)
    except LoginNeeded:
        return page(request, "landing.html", title="Make YouTube Shorts from a topic", ads=True,
                    description="Turn a topic into a narrated, captioned vertical video, "
                                "review it, then upload or schedule it.")
    videos = db.all_("SELECT * FROM videos WHERE user_id=? ORDER BY id DESC", user["id"])
    return page(request, "home.html", user=user, videos=videos, languages=LANGUAGES,
                voices=VOICES, styles=STYLES, lengths=LENGTHS)


@app.post("/videos", dependencies=[Depends(csrf)])
def create(request: Request, topic: str = Form(...), language: str = Form(...),
           voice: str = Form(...), style: str = Form(...), seconds: int = Form(...),
           user=Depends(current_user)):
    topic = topic.strip()[:500]
    if not user["gemini_key"]:
        return back(request, "/settings", "Add your Gemini API key first.")
    if not (topic and language in LANGUAGES and voice in VOICES and style in STYLES
            and seconds in LENGTHS):
        return back(request, "/", "Check the form and try again.")
    pending = db.one("SELECT COUNT(*) n FROM videos WHERE user_id=? AND status IN "
                     "('queued','generating')", user["id"])["n"]
    if pending >= config.MAX_PENDING:
        return back(request, "/", "Wait for your current videos to finish.")
    vid = db.run("INSERT INTO videos(user_id,topic,language,voice,style,seconds) "
                 "VALUES(?,?,?,?,?,?)", user["id"], topic, language, voice, style, seconds)
    return back(request, f"/videos/{vid}")


@app.get("/videos/{video_id}")
def show(request: Request, v=Depends(own_video), user=Depends(current_user)):
    return page(request, "video.html", v=v, user=user)


@app.get("/videos/{video_id}/file")
def video_file(v=Depends(own_video)):
    path = worker.video_dir(v["id"]) / "final.mp4"
    if not path.exists():
        raise HTTPException(404, "Not ready.")
    return FileResponse(path, media_type="video/mp4")


@app.post("/videos/{video_id}/upload", dependencies=[Depends(csrf)])
def queue_upload(request: Request, title: str = Form(...), description: str = Form(""),
                 tags: str = Form(""), mode: str = Form(...), publish_at: str = Form(""),
                 audience: str = Form(...), v=Depends(own_video), user=Depends(current_user)):
    url = f"/videos/{v['id']}"
    if v["status"] != "ready":
        return back(request, url, "This video is not ready to upload.")
    if not user["youtube_token"]:
        return back(request, "/settings", "Connect your YouTube channel first.")
    title = title.strip()
    if not title or len(title) > 100 or "<" in title + description or ">" in title + description:
        return back(request, url, "Title must be 1-100 characters, with no < or >.")
    if mode not in ("private", "unlisted", "public", "schedule") or audience not in ("kids", "general"):
        return back(request, url, "Choose visibility and audience.")
    when = None
    if mode == "schedule":
        try:
            dt = datetime.fromisoformat(publish_at.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            return back(request, url, "Pick a date and time (JavaScript must be on).")
        if dt < datetime.now(timezone.utc) + timedelta(minutes=15):
            return back(request, url, "Schedule at least 15 minutes ahead.")
        when = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    used = db.one("SELECT COUNT(*) n FROM videos WHERE user_id=? AND (status IN "
                  "('upload_queued','uploading') OR uploaded_at > datetime('now','-1 day'))",
                  user["id"])["n"]
    if used >= config.MAX_UPLOADS_PER_DAY:
        return back(request, url, "Daily upload limit reached.")
    db.run("UPDATE videos SET status='upload_queued', error='', title=?, description=?, tags=?, "
           "privacy=?, publish_at=?, made_for_kids=? WHERE id=? AND status='ready'",
           title, description, tags, "private" if mode == "schedule" else mode, when,
           int(audience == "kids"), v["id"])
    return back(request, url)


@app.post("/videos/{video_id}/delete", dependencies=[Depends(csrf)])
def delete_video(request: Request, v=Depends(own_video)):
    if not db.run("DELETE FROM videos WHERE id=? AND status NOT IN ('generating','uploading')",
                  v["id"]):
        return back(request, f"/videos/{v['id']}", "Wait for the running job to finish.")
    shutil.rmtree(worker.video_dir(v["id"]), ignore_errors=True)
    return back(request, "/", "Deleted from this site. Anything on YouTube stays there.")


pages.register(app, page)
