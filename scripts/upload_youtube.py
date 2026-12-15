"""Upload one built video to YouTube with an explicit DB idempotency state."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

CHUNK_SIZE = 8 * 1024 * 1024
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
RETRYABLE = (408, 429, 500, 502, 503, 504)


class UploadUnknown(RuntimeError):
    """The upload may have reached YouTube; never retry it automatically."""


class FatalYouTubeError(RuntimeError):
    pass


def required_env(name):
    value = os.environ.get(name)
    if not value:
        raise SystemExit(f"missing required secret: {name}")
    return value


def youtube_client():
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise SystemExit("Google API dependencies are required") from exc
    credentials = Credentials(
        token=None,
        refresh_token=required_env("YOUTUBE_REFRESH_TOKEN"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=required_env("YOUTUBE_CLIENT_ID"),
        client_secret=required_env("YOUTUBE_CLIENT_SECRET"),
        scopes=[SCOPE],
    )
    return build("youtube", "v3", credentials=credentials, cache_discovery=False)


def db_connect():
    try:
        import psycopg
    except ImportError as exc:
        raise SystemExit("psycopg is required") from exc
    return psycopg.connect(required_env("DATABASE_URL"))


def classify_http(exc):
    status = getattr(getattr(exc, "resp", None), "status", None)
    reason = str(exc).lower()
    if status in (401, 403) or "unauthorized" in reason or "invalid" in reason or "quota" in reason or "daily limit" in reason:
        return "fatal"
    if status in RETRYABLE or status is None:
        return "retryable"
    return "fatal"


def set_state(conn, video_key, status, video_id=None):
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO youtube_uploads(video_key, status, video_id, updated_at)
            VALUES (%s, %s, %s, now())
            ON CONFLICT (video_key) DO UPDATE SET status=EXCLUDED.status,
              video_id=COALESCE(EXCLUDED.video_id, youtube_uploads.video_id), updated_at=now()
        """, (video_key, status, video_id))
    conn.commit()


def claim(conn, video_key):
    with conn.cursor() as cur:
        cur.execute("SELECT status, video_id FROM youtube_uploads WHERE video_key=%s FOR UPDATE", (video_key,))
        row = cur.fetchone()
        if row is None:
            cur.execute("INSERT INTO youtube_uploads(video_key,status) VALUES (%s,'uploading')", (video_key,))
            conn.commit()
            return "new", None
        status, video_id = row
        if status == "done":
            conn.commit()
            return "done", video_id
        if status == "uploaded" and video_id:
            conn.commit()
            return "thumbnail", video_id
        if status == "uploading":
            cur.execute("UPDATE youtube_uploads SET status='failed', updated_at=now() WHERE video_key=%s", (video_key,))
            conn.commit()
            raise FatalYouTubeError("uploading state already exists; inspect YouTube Studio before retrying")
        cur.execute("UPDATE youtube_uploads SET status='uploading', updated_at=now() WHERE video_key=%s", (video_key,))
        conn.commit()
        return "new", None


def execute_with_retry(operation, *, unknown_on_failure=False, attempts=4):
    for attempt in range(attempts):
        try:
            return operation()
        except Exception as exc:
            kind = classify_http(exc)
            if kind == "fatal":
                raise FatalYouTubeError(str(exc)) from exc
            if attempt + 1 == attempts:
                if unknown_on_failure:
                    raise UploadUnknown(str(exc)) from exc
                raise FatalYouTubeError(str(exc)) from exc
            time.sleep(2 ** attempt)


def upload_video(youtube, metadata, video_path):
    from googleapiclient.http import MediaFileUpload
    body = {"snippet": {"title": metadata["title"], "description": Path(metadata["description_file"]).read_text(encoding="utf-8"), "categoryId": str(metadata.get("category_id", "22")), "tags": metadata.get("tags", [])}, "status": {"privacyStatus": metadata.get("privacy_status", "private"), "selfDeclaredMadeForKids": False}}
    publish_at = metadata.get("publish_at")
    if publish_at and body["status"]["privacyStatus"] == "private":
        body["status"]["publishAt"] = publish_at
    media = MediaFileUpload(str(video_path), chunksize=CHUNK_SIZE, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    def operation():
        response = None
        while response is None:
            _, response = request.next_chunk()
        return response["id"]

    return execute_with_retry(operation, unknown_on_failure=True)


def set_thumbnail(youtube, video_id, thumbnail_path):
    from googleapiclient.http import MediaFileUpload
    media = MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg", resumable=False)
    return execute_with_retry(lambda: youtube.thumbnails().set(videoId=video_id, media_body=media).execute(), attempts=4)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", default="out/video.mp4")
    parser.add_argument("--thumbnail", default="out/thumbnail.jpg")
    parser.add_argument("--metadata", default="out/metadata.json")
    args = parser.parse_args()
    metadata = json.loads(Path(args.metadata).read_text(encoding="utf-8"))
    privacy = os.environ.get("YOUTUBE_PRIVACY", metadata.get("privacy_status", "private")).lower()
    if privacy not in {"private", "unlisted", "public"}:
        raise SystemExit("YOUTUBE_PRIVACY must be private, unlisted, or public")
    metadata["privacy_status"] = privacy
    video_key = metadata["video_key"]
    conn = db_connect()
    try:
        action, video_id = claim(conn, video_key)
        if action == "done":
            print(json.dumps({"video_key": video_key, "status": "skipped", "video_id": video_id, "url": f"https://youtu.be/{video_id}"}))
            return
        youtube = youtube_client()
        if action == "new":
            try:
                video_id = upload_video(youtube, metadata, Path(args.video))
            except UploadUnknown as exc:
                # Preserve uploading: an automatic retry could double-post.
                raise SystemExit(f"upload result unknown; inspect YouTube Studio before retrying: {exc}") from exc
            except FatalYouTubeError as exc:
                set_state(conn, video_key, "failed")
                raise SystemExit(f"YouTube upload failed: {exc}") from exc
            set_state(conn, video_key, "uploaded", video_id)
        try:
            set_thumbnail(youtube, video_id, Path(args.thumbnail))
        except FatalYouTubeError as exc:
            print(json.dumps({"video_key": video_key, "status": "uploaded", "video_id": video_id, "url": f"https://youtu.be/{video_id}", "thumbnail_error": str(exc)}))
            raise SystemExit(1) from exc
        set_state(conn, video_key, "done", video_id)
        print(json.dumps({"video_key": video_key, "status": "done", "video_id": video_id, "url": f"https://youtu.be/{video_id}"}))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
