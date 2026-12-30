import datetime as dt, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import yt

def test_auth_url_scopes():
    os.environ["GOOGLE_CLIENT_ID"] = "cid"
    u = yt.auth_url("https://x.onrender.com/yt/callback", "st")
    assert "access_type=offline" in u and "prompt=consent" in u
    assert "youtube.upload" in u and "yt-analytics-monetary.readonly" in u

def test_scheduled_body_is_private_premiere_not_kids_ai():
    at = dt.datetime(2026, 12, 30, 12, 15, tzinfo=dt.timezone.utc)
    b = yt.video_body("T", "D", "#numberblocks, klasky", "public", at, True)
    assert b["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                           "containsSyntheticMedia": True, "publishAt": "2026-12-30T12:15:00.000Z"}
    assert b["snippet"]["tags"] == ["numberblocks", "klasky"]

def test_public_body_no_publish_at():
    b = yt.video_body("T", "", "", "unlisted", None, False)
    assert b["status"]["privacyStatus"] == "unlisted" and "publishAt" not in b["status"]
    assert b["status"]["containsSyntheticMedia"] is False

def test_parse_analytics_and_empty():
    p = {"columnHeaders": [{"name": "views"}, {"name": "estimatedRevenue"}], "rows": [[123, 4.56]]}
    assert yt.parse_analytics(p) == {"views": 123, "estimatedRevenue": 4.56}
    assert yt.parse_analytics({"columnHeaders": [{"name": "views"}], "rows": []}) == {}
    assert yt.parse_analytics({}) == {}

def test_channel_and_video_rows():
    c = yt.channel_row({"id": "UC1", "snippet": {"title": "Mega", "customUrl": "@mega",
        "thumbnails": {"medium": {"url": "p"}}},
        "statistics": {"subscriberCount": "28", "viewCount": "9000", "videoCount": "12"},
        "contentDetails": {"relatedPlaylists": {"uploads": "UU1"}}})
    assert (c["subs"], c["views"], c["uploads_playlist"]) == (28, 9000, "UU1")
    v = yt.video_row({"id": "abc", "snippet": {"title": "T"}, "statistics": {"viewCount": "7"},
                      "status": {"privacyStatus": "private", "publishAt": "2026-12-30T12:15:00Z"}})
    assert v["views"] == 7 and v["likes"] is None and v["url"] == "https://youtu.be/abc"
