"""Route/DB regression: fresh DB, pre-YouTube DB, partial yt table, warm-up."""
import os, sqlite3, subprocess, sys, textwrap

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import os, re, sys
    os.environ.update(ADMIN_PASSWORD='pw', SECRET_KEY='s'*40)
    sys.path.insert(0, ROOT)
    from starlette.testclient import TestClient
    import app
    with TestClient(app.app, raise_server_exceptions=False) as c:
        r = c.get('/profile.jpg')  # public: login uses full photo pre sign-in
        assert r.status_code == 200 and r.headers['content-type'].startswith('image/jpeg')
        assert r.content[0] == 0xFF and r.content[1] == 0xD8 and len(r.content) > 5000
        r = c.get('/favicon.jpg')  # square, full photo contained
        assert r.status_code == 200 and r.headers['content-type'].startswith('image/jpeg')
        r = c.get('/login')
        assert '/profile.jpg' in r.text and 'href="/favicon.jpg"' in r.text
        assert 'object-fit:contain' in r.text  # full photo, no crop
        csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        assert c.post('/login', data={'password':'pw','csrf':csrf},
                      follow_redirects=False).status_code == 303
        for p in ['/', '/youtube', '/warmup', '/pages', '/analytics', '/health']:
            r = c.get(p); assert r.status_code == 200, (p, r.status_code)
        r = c.get('/')
        assert 'class="profile" src="/profile.jpg"' in r.text  # sidebar logo
        r = c.get('/warmup')
        assert 'Auto Warm-Up' in r.text and 'No fake views' in r.text
        csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        if '1/6 done' not in r.text:
            assert c.post('/warmup/toggle', data={'csrf':csrf,'task':'snapshot'},
                          follow_redirects=False).status_code == 303
        assert c.post('/warmup/log', data={'csrf':csrf,'text':'Hook idea test'},
                      follow_redirects=False).status_code == 303
        r = c.get('/warmup')
        assert '1/6 done' in r.text and 'Hook idea test' in r.text
    print('ok')
""").replace("ROOT", repr(ROOT))


def run(db_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "ok" in r.stdout


def test_fresh_db(tmp_path):
    run(tmp_path / "fresh.db")


def test_pre_youtube_db(tmp_path):
    db = tmp_path / "old.db"
    c = sqlite3.connect(db)
    c.executescript("""
        CREATE TABLE accounts (id INTEGER PRIMARY KEY, fb_user_id VARCHAR(40) UNIQUE,
            name VARCHAR(200), token_enc TEXT, connected_at DATETIME, problem VARCHAR(300));
        CREATE TABLE pages (id INTEGER PRIMARY KEY, fb_page_id VARCHAR(40) UNIQUE,
            account_id INTEGER, name VARCHAR(200), picture VARCHAR(600), token_enc TEXT,
            slots VARCHAR(300), tags VARCHAR(500), active BOOLEAN, gone BOOLEAN);
        CREATE TABLE posts (id INTEGER PRIMARY KEY, page_id INTEGER, batch VARCHAR(40),
            file_name VARCHAR(200), caption TEXT, scheduled_at DATETIME, ai BOOLEAN,
            status VARCHAR(20), video_id VARCHAR(40), error VARCHAR(500),
            created_at DATETIME, sent_at DATETIME, checked_at DATETIME);
        INSERT INTO accounts VALUES (1,'1','Dave','x',NULL,'');
        INSERT INTO pages VALUES (1,'2',1,'Mang David','','x','08:00','',1,0);
    """)
    c.commit(); c.close()
    run(db)
    tables = {r[0] for r in sqlite3.connect(db).execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"yt_channels", "yt_posts"} <= tables


def test_partial_yt_table(tmp_path):
    db = tmp_path / "partial.db"
    run(db)
    c = sqlite3.connect(db)
    c.execute("DROP TABLE yt_channels")
    c.execute("CREATE TABLE yt_channels (id INTEGER PRIMARY KEY, yt_channel_id VARCHAR(60))")
    c.execute("INSERT INTO yt_channels VALUES (1,'UC1')")
    c.commit(); c.close()
    run(db)
    cols = {r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(yt_channels)")}
    assert {"name", "handle", "refresh_enc", "problem"} <= cols
