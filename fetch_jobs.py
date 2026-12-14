"""Daily job alerts: fetch roles, email the new ones, update the phone page."""
import os, re, json, time, hashlib, smtplib, datetime as dt
import xml.etree.ElementTree as ET
from html import escape
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import requests
from urllib.parse import urljoin

ROOT = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
JOBS_FILE = os.path.join(ROOT, "docs", "jobs.json")
STATE_FILE = os.path.join(ROOT, "state.json")
TODAY = dt.date.today().isoformat()
UA = {"User-Agent": "job-alerts/1.0"}
DOMAIN = re.compile(r"\b(?:" + "|".join(CFG["domain_words"]) + r")\b", re.I)
ROLE = re.compile(r"\b(?:" + "|".join(CFG["role_words"]) + r")", re.I)
EXCL = [w.lower() for w in CFG["exclude_title_words"]]


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def from_adzuna(country, what, app_id, app_key):
    r = requests.get(
        f"https://api.adzuna.com/v1/api/jobs/{country}/search/1",
        params={"app_id": app_id, "app_key": app_key, "what_phrase": what,
                "results_per_page": 30, "max_days_old": CFG["max_days_old"],
                "sort_by": "date", "content-type": "application/json"},
        timeout=30)
    r.raise_for_status()
    out = []
    for j in r.json().get("results", []):
        out.append({
            "id": "az" + str(j["id"]),
            "title": clean(j.get("title")),
            "company": clean((j.get("company") or {}).get("display_name")),
            "location": clean((j.get("location") or {}).get("display_name")),
            "url": j.get("redirect_url", ""),
            "posted": (j.get("created") or "")[:10],
            "summary": clean(j.get("description"))[:240],
            "text": clean(j.get("description"))[:1500],
            "source": "Adzuna",
        })
    return out


def from_rss(url):
    r = requests.get(url, timeout=30, headers=UA)
    r.raise_for_status()
    out = []
    for it in ET.fromstring(r.content).iter("item"):
        link = (it.findtext("link") or "").strip()
        out.append({
            "id": "rs" + hashlib.md5(link.encode()).hexdigest(),
            "title": clean(it.findtext("title")), "company": "", "location": "",
            "url": link, "posted": (it.findtext("pubDate") or "")[:16],
            "summary": clean(it.findtext("description"))[:240], "text": clean(it.findtext("description"))[:1500], "source": "RSS feed",
        })
    return out


def relevant(text):
    return bool(DOMAIN.search(text) or ROLE.search(text))


def is_relevant(j):
    """Keep only forestry, wood and biomaterials roles; drop trades, sales and senior posts."""
    title = j["title"]
    if any(w in title.lower() for w in EXCL):
        return False
    if j.get("trusted") or DOMAIN.search(title):
        return True
    if not ROLE.search(title):
        return False
    hits = {m.group(0).lower() for m in DOMAIN.finditer(j.get("text") or j.get("summary", ""))}
    return len(hits) >= CFG.get("min_text_hits", 2)


def from_jsearch(query, key):
    """Google for Jobs via JSearch: LinkedIn, Indeed, Glassdoor and company sites."""
    r = requests.get("https://jsearch.p.rapidapi.com/search",
                     headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": "jsearch.p.rapidapi.com"},
                     params={"query": query, "page": "1", "num_pages": "1", "date_posted": "week"},
                     timeout=40)
    r.raise_for_status()
    out = []
    for j in r.json().get("data") or []:
        loc = ", ".join(x for x in (j.get("job_city"), j.get("job_state"), j.get("job_country")) if x)
        out.append({"id": "js" + str(j.get("job_id")), "title": clean(j.get("job_title")),
                    "company": clean(j.get("employer_name")), "location": loc,
                    "url": j.get("job_apply_link") or "",
                    "posted": (j.get("job_posted_at_datetime_utc") or "")[:10],
                    "summary": clean(j.get("job_description"))[:240],
                    "text": clean(j.get("job_description"))[:1500],
                    "source": j.get("job_publisher") or "Google Jobs"})
    return out


def from_jooble(kw, loc, key):
    r = requests.post(f"https://jooble.org/api/{key}", json={"keywords": kw, "location": loc}, timeout=30)
    r.raise_for_status()
    out = []
    for j in (r.json().get("jobs") or [])[:20]:
        link = j.get("link", "")
        out.append({"id": "jb" + hashlib.md5(link.encode()).hexdigest(), "title": clean(j.get("title")),
                    "company": clean(j.get("company")), "location": clean(j.get("location")),
                    "url": link, "posted": (j.get("updated") or "")[:10],
                    "summary": clean(j.get("snippet"))[:240], "text": clean(j.get("snippet")), "source": j.get("source") or "Jooble"})
    return out


def from_board(b):
    """Company job boards that publish open JSON (Greenhouse, Lever)."""
    out = []
    if b["type"] == "greenhouse":
        data = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{b['token']}/jobs", timeout=30).json().get("jobs", [])
        rows = [(f"gh{j['id']}", j["title"], (j.get("location") or {}).get("name", ""), j.get("absolute_url", ""), (j.get("updated_at") or "")[:10]) for j in data]
    elif b["type"] == "lever":
        data = requests.get(f"https://api.lever.co/v0/postings/{b['token']}?mode=json", timeout=30).json()
        rows = [(f"lv{j['id']}", j["text"], (j.get("categories") or {}).get("location", ""), j.get("hostedUrl", ""), "") for j in data]
    else:
        return out
    for i, title, loc, url, posted in rows:
        if relevant(title):
            out.append({"id": i, "title": clean(title), "company": b["name"], "location": loc, "url": url,
                        "posted": posted, "summary": "", "source": b["name"], "trusted": True})
    return out


def from_page(p):
    """Any careers page: collect links whose text looks relevant (works on plain HTML pages)."""
    r = requests.get(p["url"], timeout=30, headers=UA)
    r.raise_for_status()
    out = []
    for href, text in re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', r.text, flags=re.S | re.I):
        t = clean(text)
        if 8 < len(t) < 140 and relevant(t):
            url = urljoin(p["url"], href)
            out.append({"id": "pg" + hashlib.md5(url.encode()).hexdigest(), "title": t, "company": p.get("name", ""),
                        "location": "", "url": url, "posted": "", "summary": "", "source": p.get("name", "Company site"), "trusted": True})
    return out


def category(j):
    s = (j["title"] + " " + j["company"]).lower()
    if any(w in s for w in ("government", "forest department", "icfre", "icar", "ministry", "council", "public service")):
        return "Government"
    if any(w in s for w in ("university", "institute", "college", "postdoc", "research associate", "lecturer", "academ", "fellow")):
        return "Academic"
    return "Industry"


def fetch_all():
    jobs, errors = [], []
    app_id, app_key = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    if app_id and app_key:
        for c in CFG["countries"]:
            for kw in CFG["keywords"]:
                try:
                    jobs += from_adzuna(c, kw, app_id, app_key)
                except Exception as e:
                    errors.append(f"Adzuna {c}/{kw}: {e}")
                time.sleep(2.5)  # stay under the free rate limit
    else:
        errors.append("Adzuna keys are missing")
    for url in CFG.get("rss_feeds", []):
        try:
            jobs += from_rss(url)
        except Exception as e:
            errors.append(f"RSS {url}: {e}")
    jkey = os.environ.get("JSEARCH_API_KEY")
    qs = CFG.get("jsearch_queries", [])
    if jkey and qs:  # free plan is 200 requests a month, so only a few per day
        n = CFG.get("jsearch_per_run", 5)
        start = (dt.date.today().toordinal() * n) % len(qs)
        for i in range(n):
            q = qs[(start + i) % len(qs)]
            try:
                jobs += from_jsearch(q, jkey)
            except Exception as e:
                errors.append(f"JSearch {q}: {e}")
    okey = os.environ.get("JOOBLE_API_KEY")
    if okey:
        for kw in CFG["keywords"]:
            for loc in CFG.get("jooble_locations", []):
                try:
                    jobs += from_jooble(kw, loc, okey)
                except Exception as e:
                    errors.append(f"Jooble {kw}/{loc}: {e}")
    for b in CFG.get("company_boards", []):
        try:
            jobs += from_board(b)
        except Exception as e:
            errors.append(f"Board {b.get('name')}: {e}")
    for p in CFG.get("career_pages", []):
        try:
            jobs += from_page(p)
        except Exception as e:
            errors.append(f"Page {p.get('name')}: {e}")
    return jobs, errors


def check_pages(state):
    changed = []
    for p in CFG.get("watch_pages", []):
        try:
            r = requests.get(p["url"], timeout=30, headers=UA)
            r.raise_for_status()
            h = hashlib.md5(clean(r.text).encode()).hexdigest()
            old = state["pages"].get(p["url"])
            state["pages"][p["url"]] = h
            if old and old != h:
                changed.append(p)
        except Exception as e:
            print("WARN page", p["url"], e)
    return changed


def send_email(new, changed):
    user, pw = os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"]
    to = [a.strip() for a in os.environ["TO_EMAIL"].split(",") if a.strip()]
    page = os.environ.get("PAGE_URL", "")
    shown = new[:CFG.get("email_max", 40)]
    body = []
    for cat in ("Academic", "Industry", "Government"):
        items = [j for j in shown if j["category"] == cat]
        if not items:
            continue
        body.append(f"<h3>{cat}</h3>")
        for j in items:
            meta = ", ".join(x for x in (j["company"], j["location"], j.get("source"), j["posted"]) if x)
            body.append(f'<p><a href="{escape(j["url"])}"><b>{escape(j["title"])}</b></a><br>'
                        f'{escape(meta)}<br><span style="color:#555">{escape(j["summary"])}</span></p>')
    if len(new) > len(shown):
        body.append(f"<p>+{len(new) - len(shown)} more on the page.</p>")
    if changed:
        body.append("<h3>Pages that changed</h3>")
        for p in changed:
            body.append(f'<p><a href="{escape(p["url"])}">{escape(p.get("name", p["url"]))}</a></p>')
    if page:
        body.append(f'<hr><p><a href="{escape(page)}#prep">Open interview prep</a> &middot; <a href="{escape(page)}">All roles</a></p>')
    if not new and not changed:
        body.insert(0, "<p>No new matching roles today.</p>")
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"{len(new)} new roles for you ({TODAY})"
    msg["From"], msg["To"] = user, ", ".join(to)
    msg.attach(MIMEText("".join(body), "html", "utf-8"))
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(user, pw)
        s.sendmail(user, to, msg.as_string())


def main():
    state = load(STATE_FILE, {"seen": [], "pages": {}})
    state.setdefault("pages", {})
    seen = set(state["seen"])
    fetched, errors = fetch_all()
    for e in errors:
        print("WARN", e)
    fresh, ids = [], set()
    for j in fetched:
        if j["id"] in ids or not is_relevant(j):
            continue
        ids.add(j["id"])
        j["category"] = category(j)
        j["ok"] = True
        fresh.append(j)
    print(f"Fetched {len(fetched)}, relevant {len(fresh)}")
    new = [j for j in fresh if j["id"] not in seen]
    for j in new:
        j["added"] = TODAY
    new_ids = {j["id"] for j in new}
    cutoff = (dt.date.today() - dt.timedelta(days=45)).isoformat()
    old = [j for j in load(JOBS_FILE, {"jobs": []})["jobs"] if j["id"] not in new_ids and j.get("ok")]
    store = [j for j in new + old if j.get("added", TODAY) >= cutoff]
    for j in store:
        j.pop("text", None)
    save(JOBS_FILE, {"updated": TODAY, "jobs": store})
    changed = check_pages(state)
    if new or changed or CFG.get("send_empty"):
        send_email(new, changed)  # if this fails, nothing is marked as seen
    state["seen"] = (state["seen"] + [i for i in ids if i not in seen])[-5000:]
    save(STATE_FILE, state)
    if errors and not fetched:
        raise SystemExit("All sources failed")


if __name__ == "__main__":
    main()
