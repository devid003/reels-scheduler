"""Stale thumbnail warning: cleared after successful edit / when cover exists."""
import os, subprocess, sys, textwrap
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import io, os, re, sqlite3, sys
    os.environ.update(ADMIN_PASSWORD='pw', SECRET_KEY='k',
                      DATABASE_URL='sqlite:///' + os.environ['DBP'],
                      UPLOAD_DIR=os.environ['UPD'], UPLOAD_RESERVE_MB='10')
    sys.path.insert(0, ROOT)
    from PIL import Image
    from starlette.testclient import TestClient
    import app, db, fb
    db.init()
    WARN = ("Thumbnail wasn't accepted, so Facebook will pick the cover. "
            "Facebook said: (#100) Invalid image file. Expected file of one of "
            "the following types: image/jpeg, image/png")
    # strip keeps other notes, drops only the warning
    assert db.strip_thumb_warning(WARN) == ''
    assert db.strip_thumb_warning(WARN + ' New video scheduled, but old one could not be removed from Facebook: x Cancel it manually.').startswith('New video scheduled')
    assert db.strip_thumb_warning('Other problem.') == 'Other problem.'
    con = sqlite3.connect(os.environ['DBP'])
    con.execute("INSERT INTO accounts (id, fb_user_id, name, token_enc, connected_at, problem) VALUES (1,'1','Dave',?,CURRENT_TIMESTAMP,'')", (app.enc('tok'),))
    con.execute("INSERT INTO pages (id, fb_page_id, account_id, name, picture, token_enc, slots, tags, active, gone)"
                " VALUES (1,'2',1,'Mang David','',?,'19:00','',1,0)", (app.enc('tok'),))
    # 1: old #100 warning + cover preview -> auto-clear on queue load
    # 2: old #100 warning, no cover yet -> warning stays
    # 3: fresh non-#100 warning + cover -> warning stays (still true)
    # 4: old #100 warning + cover URL from Facebook -> auto-clear
    for pid, err, tdata, turl in [(1, WARN, 'abc', ''), (2, WARN, '', ''),
                                  (3, "Thumbnail wasn't accepted, so Facebook will pick the cover. Facebook said: too small", 'abc', ''),
                                  (4, WARN, '', 'https://fb/cover.jpg')]:
        con.execute("INSERT INTO posts (id,page_id,batch,file_name,caption,scheduled_at,ai,status,video_id,thumb_name,thumb_data,thumb_url,error,created_at,replace_of)"
                    " VALUES (?,1,'b',?,'kwento','2027-01-02 11:00:00',1,'scheduled',?,'preview.webp',?,?,?,CURRENT_TIMESTAMP,0)",
                    (pid, f'v{pid}.mp4', f'vid{pid}', tdata, turl, err))
    con.commit(); con.close()
    async def fake_update(vid, tok, desc, when_ts=None): return {}
    async def fake_thumb(vid, tok, path): return None
    fb.update_video, fb.set_thumbnail = fake_update, fake_thumb
    app.spawn = lambda coro: coro.close()
    with TestClient(app.app, raise_server_exceptions=False) as c:
        r = c.get('/login'); csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        assert c.post('/login', data={'password':'pw','csrf':csrf}, follow_redirects=False).status_code == 303
        r = c.get('/')
        assert r.status_code == 200
        assert r.text.count("Thumbnail wasn") == 2, r.text.count("Thumbnail wasn")  # posts 2+3 only
        con = sqlite3.connect(os.environ['DBP'])
        errs = dict(con.execute("SELECT id,error FROM posts").fetchall()); con.close()
        assert errs[1] == '' and errs[4] == '' and errs[2] == WARN and 'too small' in errs[3], errs
        # successful new thumbnail edit clears a fresh warning too (post 3)
        csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        buf = io.BytesIO(); Image.new('RGB',(600,900),(9,9,9)).save(buf,'WEBP')
        r = c.post('/posts/edit', data={'csrf':csrf,'id':'3','caption':'kwento','hashtags':'','at':'2027-01-02T19:00'},
                   files={'thumb':('preview.webp', buf.getvalue(), 'image/webp')}, follow_redirects=False)
        assert r.status_code == 303, r.text
        con = sqlite3.connect(os.environ['DBP'])
        err3 = con.execute("SELECT error FROM posts WHERE id=3").fetchone()[0]; con.close()
        assert err3 == '', err3
        # thumbnail refused on edit -> fresh warning saved (post 1)
        async def refuse_thumb(vid, tok, path): raise fb.FBError('(#100) Invalid image file')
        fb.set_thumbnail = refuse_thumb
        r = c.post('/posts/edit', data={'csrf':csrf,'id':'1','caption':'kwento','hashtags':'','at':'2027-01-02T19:00'},
                   files={'thumb':('preview.webp', buf.getvalue(), 'image/webp')}, follow_redirects=False)
        assert r.status_code == 303
        con = sqlite3.connect(os.environ['DBP'])
        err1 = con.execute("SELECT error FROM posts WHERE id=1").fetchone()[0]; con.close()
        assert "Thumbnail wasn't accepted" in err1, err1
    print('ok')
""").replace("ROOT", repr(ROOT))

def test_stale_thumb_warning_cleared(tmp_path):
    env = {**os.environ, "DBP": str(tmp_path/"t.db"), "UPD": str(tmp_path/"up")}
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:] + r.stdout[-1000:]
    assert "ok" in r.stdout
