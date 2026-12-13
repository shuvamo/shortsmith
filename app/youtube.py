import json

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from . import config, db, security

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def flow(state=None, code_verifier=None) -> Flow:
    web = {
        "client_id": config.GOOGLE_CLIENT_ID,
        "client_secret": config.GOOGLE_CLIENT_SECRET,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
    }
    f = Flow.from_client_config({"web": web}, scopes=SCOPES, state=state)
    f.redirect_uri = config.BASE_URL + "/youtube/callback"
    if code_verifier:
        f.code_verifier = code_verifier
    return f


def channel_name(creds) -> str:
    items = build("youtube", "v3", credentials=creds, cache_discovery=False) \
        .channels().list(part="snippet", mine=True).execute().get("items")
    if not items:
        raise RuntimeError("That Google account has no YouTube channel.")
    return items[0]["snippet"]["title"]


def credentials(user) -> Credentials:
    if not user["youtube_token"]:
        raise RuntimeError("Connect your YouTube channel in Settings first.")
    creds = Credentials.from_authorized_user_info(
        json.loads(security.decrypt(user["youtube_token"])), SCOPES)
    if not creds.valid:
        creds.refresh(Request())
        db.run("UPDATE users SET youtube_token=? WHERE id=?",
               security.encrypt(creds.to_json()), user["id"])
    return creds


def video_body(v) -> dict:
    status = {
        "privacyStatus": "private" if v["publish_at"] else v["privacy"],
        "selfDeclaredMadeForKids": bool(v["made_for_kids"]),
        "containsSyntheticMedia": True,
    }
    if v["publish_at"]:
        status["publishAt"] = v["publish_at"]
    return {
        "snippet": {
            "title": v["title"][:100],
            "description": v["description"][:4900],
            "tags": [t.strip() for t in v["tags"].split(",") if t.strip()][:15],
            "categoryId": "22",
        },
        "status": status,
    }


def upload(user, v, path) -> str:
    yt = build("youtube", "v3", credentials=credentials(user), cache_discovery=False)
    request = yt.videos().insert(
        part="snippet,status", body=video_body(v),
        media_body=MediaFileUpload(str(path), mimetype="video/mp4", chunksize=8 * 1024 * 1024,
                                   resumable=True))
    response = None
    while response is None:
        _, response = request.next_chunk(num_retries=3)
    return response["id"]


def revoke(user):
    if not user["youtube_token"]:
        return
    import httpx
    try:
        token = json.loads(security.decrypt(user["youtube_token"]))
        httpx.post("https://oauth2.googleapis.com/revoke",
                   data={"token": token.get("refresh_token") or token.get("token")}, timeout=10)
    except Exception:
        pass  # The local copy is deleted either way.
