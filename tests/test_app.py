"""End-to-end test with Gemini and YouTube faked. No keys or money needed."""
import os
import re
import tempfile
import wave

os.environ.update(SECRET_KEY="t" * 40, DATA_DIR=tempfile.mkdtemp(), DISABLE_WORKER="1",
                  BASE_URL="http://testserver")

from fastapi.testclient import TestClient
from PIL import Image

from app import db, gemini, security, worker, youtube
from app.main import app


def fake_script(*a):
    return {"title": "Octopus facts", "description": "Three facts.", "tags": ["octopus"],
            "scenes": [{"narration": "An octopus has three hearts and blue blood.", "image_prompt": "x"},
                       {"narration": "अक्टोपसका तीनवटा मुटु हुन्छन्।", "image_prompt": "y"}]}


def fake_image(key, prompt, path):
    Image.new("RGB", (768, 1376), (20, 90, 130)).save(path)


def fake_speech(key, text, voice, path):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(b"\0\0" * 48000)


def token(client, url):
    return re.search(r'name="csrf" value="(\w+)"', client.get(url).text).group(1)


def signup(client, email):
    t = token(client, "/signup")
    client.post("/signup", data={"csrf": t, "email": email, "password": "long-password-1"})
    return token(client, "/settings")


def test_flow(monkeypatch):
    monkeypatch.setattr(gemini, "write_script", fake_script)
    monkeypatch.setattr(gemini, "make_image", fake_image)
    monkeypatch.setattr(gemini, "make_speech", fake_speech)
    sent = []
    monkeypatch.setattr(youtube, "upload", lambda user, v, path: sent.append(youtube.video_body(v)) or "abc123")

    with TestClient(app) as a, TestClient(app) as b:
        assert a.get("/settings", follow_redirects=False).headers["location"] == "/login"
        t = signup(a, "a@example.com")
        assert a.post("/settings/key", data={"key": "k"}).status_code == 403  # no CSRF token
        a.post("/settings/key", data={"csrf": t, "key": "secret-key"})
        assert "secret-key" not in db.one("SELECT gemini_key FROM users")["gemini_key"]

        a.post("/videos", data={"csrf": t, "topic": "octopus", "language": "English",
                                "voice": "Kore", "style": "watercolor", "seconds": 20})
        assert worker.step("queued", "generating", worker.generate, "failed")
        v = db.one("SELECT * FROM videos")
        assert v["status"] == "ready", v["error"]
        assert (worker.video_dir(v["id"]) / "final.mp4").stat().st_size > 10_000

        # Another user cannot see or touch it.
        t2 = signup(b, "b@example.com")
        assert b.get(f"/videos/{v['id']}").status_code == 404
        assert b.get(f"/videos/{v['id']}/file").status_code == 404
        assert b.post(f"/videos/{v['id']}/delete", data={"csrf": t2}).status_code == 404

        db.run("UPDATE users SET youtube_token=? WHERE email='a@example.com'", security.encrypt("{}"))
        form = {"csrf": t, "title": "Octopus facts", "mode": "schedule", "audience": "general",
                "publish_at": "2000-01-01T00:00:00Z"}
        a.post(f"/videos/{v['id']}/upload", data=form)
        assert db.one("SELECT status FROM videos")["status"] == "ready"  # past date refused
        a.post(f"/videos/{v['id']}/upload", data=form | {"publish_at": "2099-01-01T10:00:00+05:45"})
        assert worker.step("upload_queued", "uploading", worker.publish, "ready")
        assert db.one("SELECT status FROM videos")["status"] == "uploaded"
        assert sent[0]["status"]["publishAt"] == "2099-01-01T04:15:00Z"
        assert sent[0]["status"]["privacyStatus"] == "private"

        a.post("/account/delete", data={"csrf": t, "password": "long-password-1"})
        assert not db.all_("SELECT * FROM videos")
        assert not worker.video_dir(v["id"]).exists()


def test_public_pages(monkeypatch):
    from app import config, pages
    with TestClient(app) as c:
        for path in ["/", "/login", "/signup", "/robots.txt", "/sitemap.xml", *pages.PAGES]:
            assert c.get(path).status_code == 200, path
        assert c.get("/ads.txt").status_code == 404
        assert "adsbygoogle" not in c.get("/").text
        monkeypatch.setattr(config, "ADSENSE_CLIENT", "ca-pub-1234567890123456")
        assert c.get("/ads.txt").text.startswith("google.com, pub-1234567890123456, DIRECT")
        assert "adsbygoogle" in c.get("/").text
        assert "adsbygoogle" not in c.get("/login").text
        assert "Google AdSense" in c.get("/privacy").text
