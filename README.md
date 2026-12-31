# Ask Me Anything

Share a link. People send you anonymous questions. Only the questions you choose to answer ever appear publicly.

## Run
```bash
pip install -r requirements.txt
python app.py          # http://localhost:5000
python -m pytest -q    # 9 tests
```
Set `ASK_DB` (database path) and `ASK_SALT` (any random string) in production.

## How it works
- Make an inbox, get a **public link** and a **private manage page** (secret address, no accounts).
- Visitors send a question (300 characters max). It goes to your private inbox, not the public page.
- You publish an answer (the question and answer then show publicly), or delete it. You can also pause the inbox.

## Safety design
Anonymous messaging is easy to abuse, so these are built in and tested:
- Unanswered questions are never public.
- Links and web addresses are rejected (blocks spam and phishing).
- A blocklist (`blocked_terms.txt`) rejects threats and sexual-harassment phrases. It matches whole words, so "skill" is fine, and it catches simple tricks like "k.y.s".
- Rate limit: 3 questions per 10 minutes per visitor per inbox, using a salted hash. IP addresses are not stored.
- The owner can delete anything, remove published answers, or pause the inbox.
- All text is escaped.

## Limits you should know about
- **The blocklist is short and easy to get around** (misspellings, other languages, creative abuse). It reduces abuse; it does not stop it. Read your own inbox before publishing anything.
- There is no way for a sender to report a message to anyone but you, no IP bans, and no account system. Do not launch this to a large public audience without proper moderation.
- This is anonymous to you, but the server could be set up to log more. Do not promise senders more than "your IP is not stored by this app".
- A free host with a disk that resets would lose all questions on restart.

## Not built
Notifications when a question arrives, images, reply threads, and a report button.
