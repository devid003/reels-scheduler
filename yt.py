"""YouTube client: Google OAuth, Data API upload/list, Analytics API (views/revenue).

Scopes requested at connect time:
  youtube.upload                 upload + set thumbnail + delete own scheduled video
  youtube.readonly               channel/video statistics
  yt-analytics.readonly          watch time / views reports
  yt-analytics-monetary.readonly estimatedRevenue (only returns data for monetized
                                 channels in YPP; otherwise the API errors and the
                                 caller shows "not available" - never a fake number)
"""
import asyncio
import datetime as dt
import os
from urllib.parse import urlencode

import aiohttp

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_API = "https://www.googleapis.com/upload/youtube/v3"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
SCOPES = ("https://www.googleapis.com/auth/youtube.upload "
          "https://www.googleapis.com/auth/youtube.readonly "
          "https://www.googleapis.com/auth/yt-analytics.readonly "
          "https://www.googleapis.com/auth/yt-analytics-monetary.readonly")
CHUNK = 8 * 1024 * 1024


class YTError(Exception):
    def __init__(self, message, status=0, reason=""):
        super().__init__(message)
        self.message, self.status, self.reason = message, status, reason

    @property
    def token_bad(self):
        return self.status in (400, 401) and self.reason in ("invalid_grant", "authError", "unauthorized", "")


def client_id():
    return os.getenv("GOOGLE_CLIENT_ID", "").strip()


def client_secret():
    return os.getenv("GOOGLE_CLIENT_SECRET", "").strip()


def configured():
    return bool(client_id() and client_secret())


def auth_url(redirect_uri, state):
    q = {"client_id": client_id(), "redirect_uri": redirect_uri, "response_type": "code",
         "scope": SCOPES, "access_type": "offline", "prompt": "consent select_account",
         "include_granted_scopes": "true", "state": state}
    return AUTH + "?" + urlencode(q)


def _err(body, status):
    e = (body or {}).get("error") or {}
    if isinstance(e, str):                      # OAuth token endpoint shape
        return YTError(str((body or {}).get("error_description") or e)[:400], status, e)
    errs = e.get("errors") or [{}]
    return YTError(str(e.get("message") or f"HTTP {status}")[:400], status,
                   str(errs[0].get("reason") or e.get("status") or ""))


async def _json(method, url, token="", params=None, data=None, headers=None, timeout=60):
    h = dict(headers or {})
    if token:
        h["Authorization"] = f"Bearer {token}"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
            async with s.request(method, url, params=params, data=data, headers=h) as r:
                try:
                    body = await r.json(content_type=None)
                except Exception:
                    body = {}
                if r.status >= 400:
                    raise _err(body, r.status)
                return body, r.headers, r.status
    except asyncio.TimeoutError:
        raise YTError("YouTube took too long to answer.")
    except aiohttp.ClientError as e:
        raise YTError(f"Could not reach YouTube ({type(e).__name__}).")


async def exchange_code(code, redirect_uri):
    body, _, _ = await _json("POST", TOKEN, data={
        "code": code, "client_id": client_id(), "client_secret": client_secret(),
        "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
    return body          # access_token, refresh_token (first consent), expires_in, scope


async def refresh(refresh_token):
    body, _, _ = await _json("POST", TOKEN, data={
        "refresh_token": refresh_token, "client_id": client_id(),
        "client_secret": client_secret(), "grant_type": "refresh_token"})
    return body


# ---------- pure helpers (unit-tested) ----------
def channel_row(item):
    sn, st = item.get("snippet") or {}, item.get("statistics") or {}
    thumbs = (sn.get("thumbnails") or {})
    pic = ((thumbs.get("medium") or thumbs.get("default") or {}).get("url") or "")
    def n(k):
        try:
            return int(st[k])
        except (KeyError, TypeError, ValueError):
            return None
    return {"channel_id": str(item.get("id") or ""), "name": sn.get("title") or "",
            "handle": sn.get("customUrl") or "", "picture": pic,
            "uploads_playlist": (((item.get("contentDetails") or {}).get("relatedPlaylists") or {})
                                 .get("uploads") or ""),
            "subs": n("subscriberCount"), "views": n("viewCount"), "videos": n("videoCount"),
            "hidden_subs": bool(st.get("hiddenSubscriberCount"))}


def video_row(item):
    sn, st, status = item.get("snippet") or {}, item.get("statistics") or {}, item.get("status") or {}
    def n(k):
        try:
            return int(st[k])
        except (KeyError, TypeError, ValueError):
            return None
    vid = str(item.get("id") or "")
    return {"video_id": vid, "title": sn.get("title") or "", "published": sn.get("publishedAt") or "",
            "privacy": status.get("privacyStatus") or "", "publish_at": status.get("publishAt") or "",
            "views": n("viewCount"), "likes": n("likeCount"), "comments": n("commentCount"),
            "url": f"https://youtu.be/{vid}" if vid else ""}


def video_body(title, description, tags, privacy="private", publish_at=None, ai=True, category="22"):
    """publish_at: aware UTC datetime or None. Scheduled/Premiere = private + publishAt."""
    status = {"privacyStatus": "private" if publish_at else privacy,
              "selfDeclaredMadeForKids": False,       # Dave: NOT made for kids
              "containsSyntheticMedia": bool(ai)}     # AI disclosure
    if publish_at:
        status["publishAt"] = publish_at.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    tag_list = [t.strip().lstrip("#") for t in str(tags or "").replace(",", " ").split() if t.strip()][:30]
    return {"snippet": {"title": str(title)[:100], "description": str(description or "")[:5000],
                        "tags": tag_list, "categoryId": str(category or "22")},
            "status": status}


def parse_analytics(payload):
    """Analytics report -> {metric: value}. Empty/missing stays empty (no fake zeros)."""
    headers = [h.get("name") for h in (payload or {}).get("columnHeaders") or []]
    rows = (payload or {}).get("rows") or []
    if not headers or not rows:
        return {}
    return {h: v for h, v in zip(headers, rows[0]) if h}


# ---------- Data API ----------
async def channels(token):
    body, _, _ = await _json("GET", f"{API}/channels", token,
                             params={"part": "snippet,statistics,contentDetails", "mine": "true"})
    return [channel_row(i) for i in body.get("items") or []]


async def recent_videos(token, uploads_playlist, limit=10):
    if not uploads_playlist:
        return []
    body, _, _ = await _json("GET", f"{API}/playlistItems", token,
                             params={"part": "contentDetails", "playlistId": uploads_playlist,
                                     "maxResults": str(min(limit, 50))})
    ids = [((i.get("contentDetails") or {}).get("videoId") or "") for i in body.get("items") or []]
    ids = [i for i in ids if i]
    if not ids:
        return []
    body, _, _ = await _json("GET", f"{API}/videos", token,
                             params={"part": "snippet,statistics,status", "id": ",".join(ids)})
    by_id = {v["video_id"]: v for v in (video_row(i) for i in body.get("items") or [])}
    return [by_id[i] for i in ids if i in by_id]


async def analytics(token, channel_id, days=28):
    """Totals for the last `days`. Revenue only if monetized+permitted; else revenue=None + note."""
    end = dt.date.today()
    start = end - dt.timedelta(days=days - 1)
    base = {"ids": f"channel=={channel_id}", "startDate": start.isoformat(), "endDate": end.isoformat()}
    note = ""
    try:
        body, _, _ = await _json("GET", ANALYTICS, token, params={
            **base, "metrics": "views,estimatedMinutesWatched,subscribersGained,estimatedRevenue"})
        vals = parse_analytics(body)
        revenue = vals.get("estimatedRevenue")
    except YTError as e:
        # Not monetized / no monetary permission / revenue metric refused: retry without it.
        body, _, _ = await _json("GET", ANALYTICS, token, params={
            **base, "metrics": "views,estimatedMinutesWatched,subscribersGained"})
        vals = parse_analytics(body)
        revenue = None
        note = ("Earnings not available (channel may not be monetized yet, or monetary "
                f"permission was not granted). YouTube said: {e.message[:160]}")
    return {"days": days, "views": vals.get("views"),
            "watch_minutes": vals.get("estimatedMinutesWatched"),
            "subs_gained": vals.get("subscribersGained"),
            "revenue": revenue, "revenue_currency": "USD" if revenue is not None else "",
            "note": note}


async def search_niche(query, token="", limit=8, days=30):
    """Competitor research: most-viewed recent videos for a niche query.

    Uses the connected channel's OAuth token, or a plain YOUTUBE_API_KEY env
    var when set (public data only). Read-only: no views/likes/subs faked.
    search.list costs ~100 quota units of the default 10,000/day."""
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = {"part": "snippet", "q": str(query)[:120], "type": "video",
              "order": "viewCount", "publishedAfter": since,
              "maxResults": str(min(limit, 25)), "safeSearch": "none"}
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not token and api_key:
        params["key"] = api_key
    elif not token:
        raise YTError("No YouTube channel connected and no YOUTUBE_API_KEY set.")
    body, _, _ = await _json("GET", f"{API}/search", token, params=params)
    found = []
    for i in body.get("items") or []:
        vid = ((i.get("id") or {}).get("videoId") or "")
        sn = i.get("snippet") or {}
        if vid:
            found.append({"video_id": vid, "title": sn.get("title") or "",
                          "channel": sn.get("channelTitle") or "",
                          "published": sn.get("publishedAt") or "",
                          "url": f"https://youtu.be/{vid}", "views": None})
    if found:
        vparams = {"part": "statistics", "id": ",".join(f["video_id"] for f in found)}
        if not token and api_key:
            vparams["key"] = api_key
        vbody, _, _ = await _json("GET", f"{API}/videos", token, params=vparams)
        stats = {v["video_id"]: v for v in (video_row(i) for i in vbody.get("items") or [])}
        for f in found:
            f["views"] = (stats.get(f["video_id"]) or {}).get("views")
    return sorted(found, key=lambda f: f.get("views") or 0, reverse=True)


async def upload_video(token, path, size, body, content_type="video/mp4"):
    """Resumable upload. Returns the new video id."""
    import json as _json_mod
    _, headers, _ = await _json(
        "POST", f"{UPLOAD_API}/videos", token,
        params={"uploadType": "resumable", "part": "snippet,status"},
        data=_json_mod.dumps(body),
        headers={"Content-Type": "application/json; charset=UTF-8",
                 "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": content_type})
    session = headers.get("Location") or headers.get("location")
    if not session:
        raise YTError("YouTube did not start the upload session.")
    offset = 0
    with open(path, "rb") as f:
        while offset < size:
            f.seek(offset)
            chunk = f.read(min(CHUNK, size - offset))
            end = offset + len(chunk) - 1
            try:
                async with aiohttp.ClientSession(
                        timeout=aiohttp.ClientTimeout(total=1800)) as s:
                    async with s.put(session, data=chunk, headers={
                            "Content-Length": str(len(chunk)),
                            "Content-Range": f"bytes {offset}-{end}/{size}"}) as r:
                        if r.status in (200, 201):
                            return str((await r.json(content_type=None)).get("id") or "")
                        if r.status == 308:      # Resume Incomplete
                            rng = r.headers.get("Range", "")
                            offset = int(rng.rsplit("-", 1)[-1]) + 1 if "-" in rng else end + 1
                            continue
                        raise _err(await r.json(content_type=None), r.status)
            except (asyncio.TimeoutError, aiohttp.ClientError) as e:
                raise YTError(f"Upload interrupted ({type(e).__name__}). Upload again.")
    raise YTError("Upload finished without a video id from YouTube.")


async def set_thumbnail(token, video_id, path, content_type="image/jpeg"):
    with open(path, "rb") as f:
        data = f.read()
    await _json("POST", f"{UPLOAD_API}/thumbnails/set", token,
                params={"videoId": video_id, "uploadType": "media"}, data=data,
                headers={"Content-Type": content_type}, timeout=120)


async def delete_video(token, video_id):
    await _json("DELETE", f"{API}/videos", token, params={"id": video_id})
