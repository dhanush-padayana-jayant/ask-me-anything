"""Ask-me-anything inbox: share a link, people send anonymous questions, you choose which ones to answer publicly.

Safety design (read README): no links in messages, a blocklist, per-visitor rate limits, the owner can
pause the inbox, delete anything, and only questions the owner chooses to answer are ever shown publicly.
"""
import hashlib, os, re, secrets, sqlite3, time
from flask import Flask, abort, g, redirect, render_template_string, request, url_for

HERE = os.path.dirname(__file__)
DB = os.environ.get("ASK_DB", os.path.join(HERE, "ask.db"))
SALT = os.environ.get("ASK_SALT", "change-me-in-production")
MAX_Q, MAX_A = 300, 600
RATE_LIMIT, RATE_WINDOW = 3, 600     # 3 questions per 10 min per visitor per inbox
MAX_PENDING = 300
now = lambda: int(time.time())

def load_blocklist():
    p = os.path.join(HERE, "blocked_terms.txt")
    return [l.strip().lower() for l in open(p) if l.strip() and not l.startswith("#")] if os.path.exists(p) else []
BLOCK = load_blocklist()
URL_RE = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|org|io|me|co|in|ly|xyz|app|link)\b)", re.I)

def check_message(text):
    """Return an error string, or None if the message is allowed."""
    t = text.lower()
    if URL_RE.search(text): return "Links are not allowed."
    squashed = re.sub(r"[^a-z0-9 ]", "", t)
    for term in BLOCK:
        pat = r"\b" + re.escape(term) + r"\b"
        if re.search(pat, t) or re.search(pat, squashed): return "That message was blocked. Please be kind."
    return None

app = Flask(__name__)
def db():
    if "db" not in g: g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
    return g.db
@app.teardown_appcontext
def close(_):
    d = g.pop("db", None)
    if d: d.close()
def init():
    with sqlite3.connect(DB) as c:
        c.executescript("""CREATE TABLE IF NOT EXISTS inboxes(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, token TEXT UNIQUE, name TEXT, paused INTEGER DEFAULT 0, created_at INTEGER);
        CREATE TABLE IF NOT EXISTS questions(id INTEGER PRIMARY KEY, inbox_id INTEGER, body TEXT, answer TEXT, created_at INTEGER);
        CREATE TABLE IF NOT EXISTS rate(inbox_id INTEGER, visitor TEXT, at INTEGER);""")

def visitor_hash(inbox_id):
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
    return hashlib.sha256(f"{SALT}|{inbox_id}|{ip}".encode()).hexdigest()   # raw IP is never stored

STYLE = """<style>body{font-family:system-ui,Arial;background:#1a0f2e;color:#f3ecff;margin:0;padding:20px;display:flex;justify-content:center}.w{max-width:560px;width:100%}
.card{background:#2a1a4d;border-radius:16px;padding:18px;margin:14px 0}input,textarea,button{box-sizing:border-box;font:inherit;width:100%;padding:12px;border-radius:10px;border:1px solid #4a3480;background:#190d33;color:#f3ecff;margin-top:8px}
button{background:#ff7ab8;color:#1a1a1a;font-weight:700;border:0;cursor:pointer}button.s{background:#3b2866;color:#f3ecff}.m{color:#bba8e6;font-size:14px}.err{background:#5a1f2a;padding:10px;border-radius:10px}
.q{font-weight:700}.a{margin-top:6px;color:#e6dcff}code{word-break:break-all}a{color:#ff9fcf}.row{display:flex;gap:8px}.row form{flex:1}</style>"""
def shell(body, **ctx):
    return render_template_string("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Ask me anything</title>" + STYLE + "<div class=w>" + body + "</div>", **ctx)

@app.route("/")
def home():
    return shell("""<h1>💬 Ask Me Anything</h1><p class=m>Make a link. People send you anonymous questions. Only the ones you answer become public.</p>
<form class=card method=post action=/create><label>Your name</label><input name=name maxlength=40 required><button>Create my inbox</button></form>
<p class=m>Messages are anonymous to you, but abusive ones are blocked, links are not allowed, and you can pause or delete anything.</p>""")

@app.post("/create")
def create():
    name = request.form.get("name", "").strip()[:40]
    if not name: return shell("<div class=err>Enter your name.</div><a href=/>Back</a>"), 400
    slug, token = secrets.token_urlsafe(5).replace("_", "x").replace("-", "y"), secrets.token_urlsafe(18)
    db().execute("INSERT INTO inboxes(slug,token,name,created_at) VALUES(?,?,?,?)", (slug, token, name, now())); db().commit()
    return redirect(url_for("manage", token=token))

def inbox_by_slug(slug): return db().execute("SELECT * FROM inboxes WHERE slug=?", (slug,)).fetchone() or abort(404)
def inbox_by_token(tok): return db().execute("SELECT * FROM inboxes WHERE token=?", (tok,)).fetchone() or abort(404)

@app.route("/u/<slug>")
def public(slug):
    i = inbox_by_slug(slug)
    answered = db().execute("SELECT body, answer FROM questions WHERE inbox_id=? AND answer IS NOT NULL ORDER BY id DESC", (i["id"],)).fetchall()
    return shell("""<h1>Ask {{i.name}} anything</h1>
{% if i.paused %}<div class=card>{{i.name}} is not taking questions right now.</div>{% else %}
<form class=card method=post action="/u/{{i.slug}}/ask"><textarea name=body maxlength=300 rows=3 required placeholder="Send an anonymous question"></textarea>
<button>Send anonymously</button><p class=m>Be kind. No links. Abusive messages are blocked, and {{i.name}} can delete anything.</p></form>{% endif %}
{% for x in answered %}<div class=card><div class=q>{{x.body}}</div><div class=a>{{x.answer}}</div></div>{% endfor %}
<p class=m><a href=/>Make your own inbox</a></p>""", i=i, answered=answered)

@app.post("/u/<slug>/ask")
def ask(slug):
    i = inbox_by_slug(slug)
    if i["paused"]: return shell("<div class=err>This inbox is paused.</div>"), 403
    body = request.form.get("body", "").strip()[:MAX_Q]
    if not body: return shell("<div class=err>Write a question first.</div>"), 400
    err = check_message(body)
    if err: return shell("<div class=err>{{e}}</div><a href='/u/{{s}}'>Back</a>", e=err, s=slug), 400
    if db().execute("SELECT COUNT(*) FROM questions WHERE inbox_id=? AND answer IS NULL", (i["id"],)).fetchone()[0] >= MAX_PENDING:
        return shell("<div class=err>This inbox is full right now.</div>"), 409
    v = visitor_hash(i["id"])
    db().execute("DELETE FROM rate WHERE at < ?", (now() - RATE_WINDOW,))
    if db().execute("SELECT COUNT(*) FROM rate WHERE inbox_id=? AND visitor=?", (i["id"], v)).fetchone()[0] >= RATE_LIMIT:
        return shell("<div class=err>Too many questions. Try again in a few minutes.</div>"), 429
    db().execute("INSERT INTO rate VALUES(?,?,?)", (i["id"], v, now()))
    db().execute("INSERT INTO questions(inbox_id,body,created_at) VALUES(?,?,?)", (i["id"], body, now())); db().commit()
    return shell("<div class=card><h1>Sent ✔</h1><p class=m>Your question is anonymous. It only appears publicly if it gets answered.</p><a href='/u/{{s}}'>Back</a></div>", s=slug)

@app.route("/m/<token>")
def manage(token):
    i = inbox_by_token(token)
    pending = db().execute("SELECT * FROM questions WHERE inbox_id=? AND answer IS NULL ORDER BY id DESC", (i["id"],)).fetchall()
    answered = db().execute("SELECT * FROM questions WHERE inbox_id=? AND answer IS NOT NULL ORDER BY id DESC", (i["id"],)).fetchall()
    link = request.host_url.rstrip("/") + url_for("public", slug=i["slug"])
    return shell("""<h1>Your inbox</h1><div class=card><b>Share this link</b><p><code>{{link}}</code></p>
<p class=m>Keep this private page's address safe. It is the only way to manage the inbox.</p>
<form method=post action="/m/{{t}}/pause"><button class=s>{{'Resume inbox' if i.paused else 'Pause inbox'}}</button></form></div>
<h2>New questions ({{pending|length}})</h2>
{% for q in pending %}<div class=card><div class=q>{{q.body}}</div>
<form method=post action="/m/{{t}}/answer/{{q.id}}"><textarea name=answer maxlength=600 rows=2 required placeholder="Your answer (this will be public with the question)"></textarea><div class=row><button>Publish answer</button></form>
<form method=post action="/m/{{t}}/delete/{{q.id}}"><button class=s>Delete</button></form></div></div>{% else %}<p class=m>Nothing new.</p>{% endfor %}
<h2>Answered ({{answered|length}})</h2>
{% for q in answered %}<div class=card><div class=q>{{q.body}}</div><div class=a>{{q.answer}}</div>
<form method=post action="/m/{{t}}/delete/{{q.id}}"><button class=s>Remove</button></form></div>{% endfor %}""", i=i, pending=pending, answered=answered, link=link, t=token)

@app.post("/m/<token>/answer/<int:qid>")
def answer(token, qid):
    i = inbox_by_token(token); a = request.form.get("answer", "").strip()[:MAX_A]
    if a: db().execute("UPDATE questions SET answer=? WHERE id=? AND inbox_id=?", (a, qid, i["id"])); db().commit()
    return redirect(url_for("manage", token=token))
@app.post("/m/<token>/delete/<int:qid>")
def delete(token, qid):
    i = inbox_by_token(token); db().execute("DELETE FROM questions WHERE id=? AND inbox_id=?", (qid, i["id"])); db().commit()
    return redirect(url_for("manage", token=token))
@app.post("/m/<token>/pause")
def pause(token):
    i = inbox_by_token(token); db().execute("UPDATE inboxes SET paused=1-paused WHERE id=?", (i["id"],)); db().commit()
    return redirect(url_for("manage", token=token))

init()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
