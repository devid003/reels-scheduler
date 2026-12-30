"""Shopee affiliate link: default, setting, per-upload, auto-append once."""
import os, subprocess, sys, textwrap
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = textwrap.dedent("""
    import asyncio, os, re, sys
    os.environ.update(ADMIN_PASSWORD='pw', SECRET_KEY='test-secret')
    sys.path.insert(0, ROOT)
    from starlette.testclient import TestClient
    import app, db
    D = app.DEFAULT_AFFILIATE_LINK
    assert 'collshp.com/dav33d' in D
    assert app.append_affiliate('hello', D, 2200).endswith(D)
    assert app.append_affiliate('x ' + D, D, 2200).count(D) == 1
    assert app.append_affiliate('hello', '', 2200) == 'hello'
    long = app.append_affiliate('y' * 5000, D, 2200)
    assert len(long) <= 2200 and long.endswith(D)
    assert app.clean_affiliate_link('javascript:alert(1)') is None
    assert app.clean_affiliate_link('https://s.shopee.ph/abc') == 'https://s.shopee.ph/abc'
    with TestClient(app.app, raise_server_exceptions=False) as c:
        r = c.get('/login'); csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        assert c.post('/login', data={'password':'pw','csrf':csrf}, follow_redirects=False).status_code == 303
        r = c.get('/'); assert 'Linked' in r.text and 'Unlink' in r.text and 'afffield" hidden' in r.text
        r = c.get('/youtube'); assert 'Linked' in r.text and 'Unlink' in r.text
        csrf = re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)
        custom = 'https://s.shopee.ph/custom123'
        assert c.post('/affiliate/settings', data={'csrf':csrf,'affiliate_link':custom,'back':'/youtube'},
                      follow_redirects=False).status_code == 303
        assert db.get_setting('affiliate_link') == custom
        _t = c.get('/').text; assert 'Linked' in _t and 'afffield" hidden' in _t
        # absent per-upload field -> saved; explicit blank -> none; override wins
        assert asyncio.run(app.affiliate_link_for({})) == custom
        assert asyncio.run(app.affiliate_link_for({'affiliate_link':''})) == ''
        assert asyncio.run(app.affiliate_link_for({'affiliate_link':D})) == D
        # unlink -> field revealed, nothing auto-appends
        assert c.post('/affiliate/settings', data={'csrf':csrf,'affiliate_link':'','back':'/'},
                      follow_redirects=False).status_code == 303
        _t = c.get('/').text; assert 'afffield" hidden' not in _t and 'Unlink' not in _t
        assert asyncio.run(app.affiliate_link_for({})) == ''
    print('ok')
""").replace("ROOT", repr(ROOT))

def test_affiliate(tmp_path):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path/'a.db'}"}
    r = subprocess.run([sys.executable, "-c", SCRIPT], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    assert "ok" in r.stdout
