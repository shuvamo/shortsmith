"""Background jobs: one thread renders videos, another uploads them."""
import logging
import threading
import time

from . import config, db, gemini, render, security, youtube

log = logging.getLogger("worker")


def video_dir(video_id: int):
    return config.DATA_DIR / "videos" / str(video_id)


def claim(waiting: str, working: str):
    with db.connect() as c:
        return c.execute(
            f"UPDATE videos SET status=?, error='' WHERE id=(SELECT id FROM videos "
            f"WHERE status=? ORDER BY id LIMIT 1) RETURNING *", (working, waiting)).fetchone()


def progress(video_id, text):
    db.run("UPDATE videos SET progress=? WHERE id=?", text, video_id)


def generate(v):
    user = db.one("SELECT * FROM users WHERE id=?", v["user_id"])
    key = security.decrypt(user["gemini_key"])
    folder = video_dir(v["id"])
    folder.mkdir(parents=True, exist_ok=True)
    progress(v["id"], "Writing the script")
    script = gemini.write_script(key, v["topic"], v["language"], v["seconds"], v["style"])
    clips = []
    count = len(script["scenes"])
    for i, scene in enumerate(script["scenes"]):
        progress(v["id"], f"Scene {i+1} of {count}")
        image, audio, clip = (folder / f"{i}.jpg", folder / f"{i}.wav", folder / f"{i}.mp4")
        gemini.make_image(key, scene["image_prompt"], image)
        gemini.make_speech(key, scene["narration"], v["voice"], audio)
        render.render_scene(image, audio, scene["narration"], clip)
        clips.append(clip)
    progress(v["id"], "Joining scenes")
    render.concat(clips, folder / "final.mp4")
    for f in folder.iterdir():
        if f.name != "final.mp4":
            f.unlink()
    db.run("UPDATE videos SET status='ready', progress='', title=?, description=?, tags=? WHERE id=?",
           script["title"][:100], script["description"], ", ".join(script["tags"]), v["id"])


def publish(v):
    user = db.one("SELECT * FROM users WHERE id=?", v["user_id"])
    youtube_id = youtube.upload(user, v, video_dir(v["id"]) / "final.mp4")
    db.run("UPDATE videos SET status='uploaded', youtube_id=?, uploaded_at=CURRENT_TIMESTAMP "
           "WHERE id=?", youtube_id, v["id"])


def step(waiting, working, job, on_fail) -> bool:
    v = claim(waiting, working)
    if not v:
        return False
    try:
        job(v)
    except Exception as e:
        log.exception("Video %s failed", v["id"])
        db.run("UPDATE videos SET status=?, progress='', error=? WHERE id=?",
               on_fail, str(e)[:500], v["id"])
    return True


def recover():
    # Never silently repeat paid generation or an upload after a restart.
    db.run("UPDATE videos SET status='failed', error='Server restarted while generating. "
           "Create it again.' WHERE status='generating'")
    db.run("UPDATE videos SET status='ready', error='Server restarted during upload. Check "
           "YouTube Studio before retrying.' WHERE status='uploading'")


def loop(*args):
    while True:
        try:
            if not step(*args):
                time.sleep(2)
        except Exception:
            log.exception("Worker error")
            time.sleep(5)


def start():
    recover()
    for args in (("queued", "generating", generate, "failed"),
                 ("upload_queued", "uploading", publish, "ready")):
        threading.Thread(target=loop, args=args, daemon=True).start()
