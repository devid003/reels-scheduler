# Dav3sss

Upload Reels once; each goes to the next free posting time on every Facebook Page you pick, and Facebook posts it at that time.

Also: **YouTube** tab — connect channels, upload/schedule videos (Premiere time = private + `publishAt`), optional thumbnail, not-made-for-kids, AI disclosure, and a live monitoring dashboard (auto-refresh 30s) with subscribers, total/28-day views, watch time, latest videos' views/likes/comments, and 28-day estimated earnings when the channel is monetized and monetary permission was granted. If earnings aren't available, it says so — it never invents a number.

Render settings:
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn app:app --host 0.0.0.0 --port $PORT`

Environment variables: `ADMIN_PASSWORD`, `SECRET_KEY`, `DATABASE_URL`, `FB_APP_ID`, `FB_APP_SECRET`, `PUBLIC_URL`, optional `TIMEZONE` (default Asia/Manila), optional `YOUTUBE_API_KEY` (competitor research without a connected channel).

## Auto Warm-Up (AI runs it, you check)

Daily at the time set on the **Auto Warm-Up** tab, the server by itself: refreshes FB analytics, pulls YouTube channel/analytics numbers, researches top in-niche competitor videos (YouTube Data API search, ~100 quota units/run), generates rule-based insights + hook/title ideas (no external AI key), auto-checks the tasks it did, and logs everything. Dashboard shows last/next run + results. Read-only research/planning only — **no fake views, likes, subs, comments or follows**. Real comments and tomorrow's video stay manual.

Render free tier sleeps when idle: the run fires while the server is awake and **catches up on wake** if the time passed while asleep. For exact-minute runs, keep the service awake (paid plan or a daily external ping to `/health`).

## YouTube setup (one time)

1. Google Cloud Console → create/select a project.
2. APIs & Services → Library → enable **YouTube Data API v3** and **YouTube Analytics API**.
3. OAuth consent screen: External; add your Google account(s) as **Test users** (or publish the app). Add scopes if asked: `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`, `yt-analytics-monetary.readonly`.
4. Credentials → Create OAuth client ID → **Web application**. Authorized redirect URI must be exactly:
   `https://YOUR-SITE.onrender.com/yt/callback` (your `PUBLIC_URL` + `/yt/callback`; the YouTube tab shows the exact value).
5. On Render add env vars `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, redeploy.
6. Open the **YouTube** tab → **Connect YouTube channel** → pick the Google account that owns the channel (repeat for each channel/account). Approve all permissions, including monetary, or earnings will show "Not available".

Notes:
- Uploads use the resumable protocol; quota: a `videos.insert` costs ~1600 units of the default 10,000/day, so about 6 uploads/day per Google Cloud project until you request more quota.
- Earnings come from YouTube Analytics `estimatedRevenue` (USD, last 28 days, delayed ~2 days by YouTube). Non-monetized channels return no revenue — the dashboard shows that honestly.
- Tokens are encrypted with `SECRET_KEY` like Facebook tokens. Don't change `SECRET_KEY` later or you'll need to reconnect everything.

## Uploads (up to 10 GB, chunked + resumable)

Videos upload in 4 MB chunks streamed straight to a temp file on disk (never loaded into RAM),
with progress, automatic retry on connection drops / server wake-up, and resume from the last
saved byte — including after a server restart on the same instance (a redeploy wipes the temp
disk, so that upload must restart). The ceiling is 10 GB (`MAX_VIDEO_MB`), but the real limit
is free temp disk: if the file won't fit, the app says how many GB are free instead of failing
mid-upload. Render's free-tier temp disk is small and the instance sleeps when idle, so very
large files need a paid instance with enough disk and a fast, stable connection; keep the tab
open while uploading. Facebook Reels are short/small — Facebook may reject very large files;
10 GB is mainly useful for YouTube. Temp files are cleaned up after sending or after 3 hours.
