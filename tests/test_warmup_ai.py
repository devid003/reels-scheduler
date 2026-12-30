"""Auto AI warm-up: scheduler timing, rule-based brain, run-now route."""
import asyncio, datetime as dt, os, re, subprocess, sys, textwrap
from zoneinfo import ZoneInfo

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
import warmup_ai  # noqa: E402

TZ = ZoneInfo("Asia/Manila")


def test_due_and_next_run():
    now = dt.datetime(2026, 12, 30, 9, 0, tzinfo=TZ)
    assert not warmup_ai.due(now, "10:00", "")
    assert warmup_ai.next_run(now, "10:00", "").hour == 10
    later = dt.datetime(2026, 12, 30, 15, 0, tzinfo=TZ)  # missed while asleep
    assert warmup_ai.due(later, "10:00", "")
    assert warmup_ai.next_run(later, "10:00", "") == later  # catch-up now
    assert not warmup_ai.due(later, "10:00", "2026-12-30")  # already ran today
    assert warmup_ai.next_run(later, "10:00", "2026-12-30").day == 31
    assert not warmup_ai.due(later, "10:00", "", enabled=False)


def test_hooks_and_insights():
    comps = [{"title": "Numberblocks Crying Because Paint Spilled Giant Tears",
              "channel": "Rival", "views": 6363, "url": "https://youtu.be/x"}]
    h = warmup_ai.hooks("Numberblocks Klasky Csupo effects", comps, "2026-12-30")
    assert len(h) == 5 and all("Crying Because" in x for x in h)
    assert h != warmup_ai.hooks("Numberblocks Klasky Csupo effects", comps, "2026-12-31")
    snap = {"youtube": [{"name": "Mega Editzzzz", "subs": 28,
                         "analytics": {"views": 100, "subs_gained": 3, "revenue": None,
                                       "note": "x"},
                         "videos": [{"title": "Big Hair", "views": 50}], "error": ""}],
            "facebook": [{"name": "Mang David", "views": "1.2K", "health": "ok"}]}
    ins = warmup_ai.insights(snap, comps, {"fb": 1, "yt": 2, "total": 3})
    text = " ".join(ins)
    assert "28 subs" in text and "Top competitor" in text and "3 pending" in text
    assert "earnings not available" in text  # honest, never fake


SCRIPT = textwrap.dedent("""
    import asyncio, os, re, sys, time
    os.environ.update(ADMIN_PASSWORD='pw', SECRET_KEY='test-secret',
                      WARMUP_SCHEDULER='0')
    sys.path.insert(0, ROOT)
    from starlette.testclient import TestClient
    import app, yt
    # Mock competitor search: no network, no fake engagement anywhere.
    async def fake_search(query, token='', limit=8, days=30):
        return [{'video_id': 'x', 'title': 'Rival Crying Because Paint Spilled',
                 'channel': 'Rival', 'published': '', 'url': 'https://youtu.be/x',
                 'views': 6363}]
    yt.search_niche = fake_search
    with TestClient(app.app, raise_server_exceptions=False) as c:
        r = c.get('/login')
        csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        assert c.post('/login', data={'password': 'pw', 'csrf': csrf},
                      follow_redirects=False).status_code == 303
        r = c.get('/bg.jpg')  # samurai background, public for login
        assert r.status_code == 200 and r.headers['content-type'].startswith('image/jpeg')
        assert len(r.content) > 10000
        r = c.get('/')
        assert 'Upload Reels once' not in r.text  # subtitle removed
        assert 'samurai-pan' in r.text and '/bg.jpg' in r.text
        assert 'class="pend-badge"' in r.text and 'badge go' not in r.text
        assert 'prefers-reduced-motion' in r.text
        r = c.get('/warmup')
        assert 'AI auto warm-up' in r.text and 'Last AI run' in r.text
        assert 'Next AI run' in r.text and 'Render free tier sleeps' in r.text
        csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        assert c.post('/warmup/settings',
                      data={'csrf': csrf, 'niche': 'Numberblocks Klasky Csupo effects',
                            'auto_time': '09:30', 'enabled': 'on'},
                      follow_redirects=False).status_code == 303
        assert c.post('/warmup/run', data={'csrf': csrf},
                      follow_redirects=False).status_code == 303
        for _ in range(50):  # background run finishes fast with mocks
            r = c.get('/warmup')
            if 'Results to check' in r.text:
                break
            time.sleep(0.2)
        assert 'Results to check' in r.text, r.text[-2000:]
        assert 'Rival Crying Because Paint Spilled' in r.text
        assert 'Hook / title ideas' in r.text and 'Crying Because' in r.text
        assert '09:30' in r.text  # saved daily time
        assert 'AI auto warm-up done (manual)' in r.text
    print('ok')
""").replace("ROOT", repr(ROOT))


def test_run_now_route(tmp_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path}/w.db"}
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "ok" in r.stdout
