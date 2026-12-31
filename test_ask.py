import os, tempfile, importlib, pytest

@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("ASK_DB", tempfile.mktemp(suffix=".db"))
    import app as m; importlib.reload(m)
    t = {"now": 1_800_000_000}; m.now = lambda: t["now"]
    return m, m.app.test_client(), t

def make(c):
    r = c.post("/create", data={"name": "Dhanush"}); tok = r.headers["Location"].rsplit("/", 1)[1]
    slug = c.get(f"/m/{tok}").get_data(as_text=True).split("/u/")[1].split("<")[0]
    return tok, slug
def ask(c, slug, text, ip="1.1.1.1"):
    return c.post(f"/u/{slug}/ask", data={"body": text}, headers={"X-Forwarded-For": ip})

def test_unanswered_questions_never_public(env):
    m, c, t = env; tok, slug = make(c)
    assert ask(c, slug, "What is your favourite language?").status_code == 200
    assert "favourite language" not in c.get(f"/u/{slug}").get_data(as_text=True)
    assert "favourite language" in c.get(f"/m/{tok}").get_data(as_text=True)

def test_answer_publishes_and_delete_removes(env):
    m, c, t = env; tok, slug = make(c); ask(c, slug, "Best project?")
    c.post(f"/m/{tok}/answer/1", data={"answer": "The prep assistant"})
    page = c.get(f"/u/{slug}").get_data(as_text=True)
    assert "Best project?" in page and "The prep assistant" in page
    c.post(f"/m/{tok}/delete/1"); assert "Best project?" not in c.get(f"/u/{slug}").get_data(as_text=True)

def test_links_blocked(env):
    m, c, t = env; tok, slug = make(c)
    for bad in ["visit http://evil.example", "go to www.evil.com now", "my site is evil.xyz", "join t.me/x? no: bit.ly/abc.io"]:
        assert ask(c, slug, bad).status_code == 400, bad

def test_blocklist(env):
    m, c, t = env; tok, slug = make(c)
    assert ask(c, slug, "you should kill yourself").status_code == 400
    assert ask(c, slug, "KYS").status_code == 400
    assert ask(c, slug, "should I go diet or keto?", ip="8.8.8.8").status_code == 200   # no substring false positive
    assert ask(c, slug, "k.y.s", ip="7.7.7.7").status_code == 400                       # punctuation trick is caught
    assert ask(c, slug, "What is your skill level in Python?", ip="9.9.9.9").status_code == 200   # no false positive on 'skill'

def test_rate_limit_per_visitor(env):
    m, c, t = env; tok, slug = make(c)
    codes = [ask(c, slug, f"question {i}").status_code for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    assert ask(c, slug, "different person", ip="2.2.2.2").status_code == 200
    t["now"] += 700; assert ask(c, slug, "later").status_code == 200

def test_pause(env):
    m, c, t = env; tok, slug = make(c)
    c.post(f"/m/{tok}/pause"); assert ask(c, slug, "hello?").status_code == 403
    assert "not taking questions" in c.get(f"/u/{slug}").get_data(as_text=True)
    c.post(f"/m/{tok}/pause"); assert ask(c, slug, "hello?").status_code == 200

def test_html_escaped_and_length_capped(env):
    m, c, t = env; tok, slug = make(c)
    ask(c, slug, "<script>alert(1)</script>" + "x" * 400)
    c.post(f"/m/{tok}/answer/1", data={"answer": "<b>bold</b>"})
    page = c.get(f"/u/{slug}").get_data(as_text=True)
    assert "<script>alert" not in page and "&lt;script&gt;" in page and "<b>bold</b>" not in page
    import sqlite3; body = sqlite3.connect(os.environ["ASK_DB"]).execute("select body from questions").fetchone()[0]
    assert len(body) <= 300

def test_other_owner_cannot_touch_my_questions(env):
    m, c, t = env; tok1, s1 = make(c); tok2, s2 = make(c); ask(c, s1, "private to inbox one")
    c.post(f"/m/{tok2}/answer/1", data={"answer": "hijack"}); c.post(f"/m/{tok2}/delete/1")
    assert "private to inbox one" in c.get(f"/m/{tok1}").get_data(as_text=True)
    assert "hijack" not in c.get(f"/u/{s1}").get_data(as_text=True)
    assert c.get("/m/bad").status_code == 404 and c.get("/u/bad").status_code == 404

def test_ip_not_stored(env):
    m, c, t = env; tok, slug = make(c); ask(c, slug, "hello there", ip="203.0.113.7")
    import sqlite3; assert "203.0.113.7" not in str(sqlite3.connect(os.environ["ASK_DB"]).execute("select * from rate").fetchall())
