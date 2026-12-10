import re, json, html, datetime as dt, requests

MIN_SALARY, MAX_FULFILLMENT_YEARS = 50000, 5
COMPANIES = json.load(open("companies.json"))

AREA = re.compile(r"phoenix|tempe|chandler|mesa|scottsdale|gilbert|glendale|peoria|goodyear|avondale|surprise|"
                  r"tolleson|buckeye|queen creek|casa grande|coolidge|maricopa|litchfield|fountain hills|sun city|"
                  r"apache junction|florence|laveen|cave creek|paradise valley|wickenburg|eloy|prescott", re.I)
STATE = re.compile(r"\bAZ\b|arizona", re.I)
SC_TITLE = re.compile(r"supply chain|procurement|purchasing|buyer|logistics|planner|planning|sourcing|inventory|"
                      r"transportation|materials|demand|supplier|import|export|trade compliance|category|"
                      r"commodity|operations analyst|order management|fulfillment analyst", re.I)
BAD_TITLE = re.compile(r"warehouse|forklift|picker|packer|material handler|order selector|loader|driver|cdl|"
                       r"stocker|shipping clerk|receiving|dock|production|machine operator|general labor|"
                       r"senior|sr\.|director|vp\b|vice president|head of|principal|manager|\blead\b|staff", re.I)
BAD_DESC = re.compile(r"forklift|warehouse associate|pallet jack|lift(ing)? (up to )?\d+ ?(lbs|pounds)", re.I)
FULFIL = re.compile(r"fulfillment|warehouse|distribution|inventory|logistics|operations|supply chain", re.I)
YEARS = re.compile(r"(\d+)(?:\s*(?:-|to)\s*\d+)?\+?\s*(?:years|yrs)", re.I)

def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).strip()

def in_area(loc):
    return bool(AREA.search(loc) and (STATE.search(loc) or re.fullmatch(r"\s*(phoenix|tempe|chandler|scottsdale|mesa)\s*", loc, re.I)))

def fit(text):
    req = max([int(m) for m in YEARS.findall(text)] or [0])
    if req == 0: return "entry"
    if req <= MAX_FULFILLMENT_YEARS and FULFIL.search(text): return "experience-match"
    return None

def salary_from_text(t):
    nums = []
    for m in re.finditer(r"\$\s?(\d{2,3}(?:,\d{3})+|\d{2,3}(?:\.\d+)?\s?[kK])\b", t):
        s = m.group(1).lower().replace(",", "")
        v = float(s[:-1].strip()) * 1000 if s.endswith("k") else float(s)
        if 30000 <= v <= 400000: nums.append(v)
    return (min(nums), max(nums)) if nums else (None, None)

def greenhouse(c):
    r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{c['slug']}/jobs", params={"content": "true"}, timeout=30)
    r.raise_for_status()
    for j in r.json().get("jobs", []):
        smin = smax = None
        for p in j.get("pay_input_ranges") or []:
            lo, hi = (p.get("min_cents") or 0) / 100, (p.get("max_cents") or 0) / 100
            if lo >= 20000: smin, smax = lo, hi or lo
        yield {"id": f"gh-{c['slug']}-{j['id']}", "title": j.get("title", ""), "loc": (j.get("location") or {}).get("name", ""),
               "url": j.get("absolute_url"), "posted": j.get("updated_at"), "text": clean(j.get("content")), "smin": smin, "smax": smax}

def lever(c):
    r = requests.get(f"https://api.lever.co/v0/postings/{c['slug']}", params={"mode": "json"}, timeout=30)
    r.raise_for_status()
    for j in r.json():
        cat = j.get("categories") or {}
        loc = " | ".join([cat.get("location") or ""] + (cat.get("allLocations") or []))
        text = (j.get("descriptionPlain") or "") + " " + " ".join(clean(l.get("content")) for l in j.get("lists", []))
        sr, smin, smax = j.get("salaryRange") or {}, None, None
        if sr.get("min") and "year" in (sr.get("interval") or "") : smin, smax = sr["min"], sr.get("max") or sr["min"]
        posted = dt.datetime.utcfromtimestamp(j["createdAt"] / 1000).isoformat() + "Z" if j.get("createdAt") else None
        yield {"id": f"lv-{c['slug']}-{j['id']}", "title": j.get("text", ""), "loc": loc, "url": j.get("hostedUrl"),
               "posted": posted, "text": text, "smin": smin, "smax": smax}

FETCH = {"greenhouse": greenhouse, "lever": lever}
now = dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"
path = "docs/jobs.json"
store = {j["id"]: j for j in json.load(open(path))["jobs"]}

for c in COMPANIES:
    kept = seen = 0
    try:
        for j in FETCH[c["type"]](c):
            seen += 1
            title, text = j["title"], j["text"]
            if not in_area(j["loc"]) or not SC_TITLE.search(title): continue
            if BAD_TITLE.search(title) or BAD_DESC.search(text): continue
            f = fit(title + " " + text)
            if not f: continue
            smin, smax = j["smin"], j["smax"]
            if not smin: smin, smax = salary_from_text(text)
            if smin or smax:
                if (smax or smin) < MIN_SALARY: continue
                stype = "listed"
            else: stype = "unknown"
            old = store.get(j["id"], {})
            store[j["id"]] = {"id": j["id"], "title": title, "company": c["name"], "location": j["loc"],
                "salary_min": smin, "salary_max": smax, "salary_type": stype, "fit": f, "url": j["url"],
                "posted": j["posted"], "snippet": text[:300], "first_seen": old.get("first_seen", now), "last_seen": now}
            kept += 1
        print(f"OK     {c['name']}: {seen} jobs checked, {kept} matched")
    except Exception as e:
        print(f"FAILED {c['name']} ({c['slug']}): {e}")

cutoff = (dt.datetime.utcnow() - dt.timedelta(days=14)).isoformat() + "Z"
jobs = [j for j in store.values() if j["last_seen"] >= cutoff]
json.dump({"updated": now, "jobs": jobs}, open(path, "w"), indent=1)
print(len(jobs), "jobs saved")
