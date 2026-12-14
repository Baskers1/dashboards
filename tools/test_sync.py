"""Self-check for sync.py: python3 tools/test_sync.py"""
import importlib.util, os

spec = importlib.util.spec_from_file_location("sync", os.path.join(os.path.dirname(__file__), "sync.py"))
s = importlib.util.module_from_spec(spec); spec.loader.exec_module(s)

known = s.M["dashboards"][0]
out = s.rewrite_links(f'<a href="https://claude.ai/artifact/{known["id"]}">x</a> https://claude.ai/artifact/ZZZZZZZZZZZZZZZZZZZZZZ')
assert s.BASE_URL + known["area"] + "/" + known["slug"] + "/" in out, out
assert "https://claude.ai/artifact/ZZZZZZZZZZZZZZZZZZZZZZ" in out, "unknown links must be left alone"
assert len({(d["area"], d["slug"]) for d in s.M["dashboards"]}) == len(s.M["dashboards"]), "duplicate folder"
assert len({d["id"] for d in s.M["dashboards"]}) == len(s.M["dashboards"]), "duplicate id"

# harden.py
import base64, hashlib, re
from harden import harden, unwrap, GUARD_ID

def sha(t):
    return "'sha256-" + base64.b64encode(hashlib.sha256(t.encode()).digest()).decode() + "'"

wrapper = '<!doctype html><html><head><meta charset=utf8><style>x{}</style></head><body>\n'
page = wrapper + '<title>T</title><script>var A=1;</script><p>hi</p></body></html>'
out = harden(page)
policy = re.search(r'Content-Security-Policy" content="([^"]+)"', out).group(1)
assert sha("var A=1;") in policy, "page's own script must be allowed by hash"
assert "'unsafe-inline'" not in policy.split("script-src")[1].split(";")[0], "no unsafe-inline for scripts"
assert sha("this.remove()") in policy and "'unsafe-hashes'" in policy, "Menu Watch thumbnail handler allowed"
assert "object-src 'none'" in policy and "base-uri 'none'" in policy
assert out.index("Content-Security-Policy") < out.index("<script"), "CSP must come before every script"
assert out.index("<meta charset") < out.index("Content-Security-Policy"), "charset stays first"
assert '<html lang="en-GB">' in out, out[:200]
assert f'<script id="{GUARD_ID}">' in out
assert harden(out) == out, "harden must be idempotent"
assert '<html lang="cy">' in harden(wrapper.replace("<html>", '<html lang="cy">') + "</body></html>"), "keep an existing lang"

# A link smuggled in by scraped data is not trusted: its handler isn't hashed into the policy.
evil = page.replace("<p>hi</p>", '<a href="x" onmouseover="steal()">x</a>')
assert sha("steal()") not in harden(evil)

# Double-wrapped page: one doctype, head content moved into head, body attributes kept.
double = (wrapper + '<!doctype html>\n<html lang="en">\n<head><style>y{}</style>'
          '<script>var B=2;</script></head>\n<body class="big">\n<p>inner</p>\n</body></html>\n\n</body></html>')
u = unwrap(double)
assert len(re.findall(r"(?i)<!doctype", u)) == 1 and len(re.findall(r"(?i)<html", u)) == 1, u
assert len(re.findall(r"(?i)<body", u)) == 1 and len(re.findall(r"(?i)</body>", u)) == 1, u
assert u.index("y{}") < u.index("</head>") and u.index("var B=2;") < u.index("</head>")
assert '<body class="big">' in u and '<html lang="en">' in u and "<p>inner</p>" in u
assert sha("var B=2;") in harden(double)
assert unwrap(page) == page, "single documents are left alone"

# --- publishing rules (aliases, folder names, redaction, file filter, safe swap) ---
import shutil, tempfile
ids = [d["id"] for d in s.M["dashboards"]] + [a for d in s.M["dashboards"] for a in d.get("aliases", [])]
assert len(set(ids)) == len(ids), "duplicate id or alias"
for d in s.M["dashboards"]:
    s.folder(d)  # raises on unsafe names
for bad in ("../x", "a/b", "", "X"):
    try:
        s.folder({"area": bad, "slug": "weather"}); raise AssertionError(f"accepted {bad!r}")
    except ValueError:
        pass

aliased = next(d for d in s.M["dashboards"] if d.get("aliases"))
out = s.rewrite_links(f'href="https://claude.ai/code/artifact/{aliased["aliases"][0]}"')
assert out == f'href="{s.BASE_URL}{aliased["area"]}/{aliased["slug"]}/"', out
unknown_uuid = "https://claude.ai/code/artifact/00000000-0000-0000-0000-000000000000"
assert s.rewrite_links(unknown_uuid) == unknown_uuid

r = s.REDACT[0]
assert r["find"] not in s.redact("x " + r["find"] + " y") and r["replace"] in s.redact(r["find"])

tmp = tempfile.mkdtemp()
try:
    for rel, body in {"index.html": "<html><head><title>t</title></head><body>" + r["find"] + "</body></html>",
                      "thumbs/a.jpg": "x", "hero.JPG": "x", "data/data.json": "{}",
                      "data/build.py.txt": "x", "data/notes.md": "x", "design/shell.txt": "x"}.items():
        os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
        open(os.path.join(tmp, rel), "w").write(body)
    removed = s.fix_pages(tmp)
    assert sorted(removed) == sorted(["data/data.json", "data/build.py.txt", "data/notes.md", "design/shell.txt"]), removed
    assert not os.path.exists(os.path.join(tmp, "data")) and not os.path.exists(os.path.join(tmp, "design"))
    assert os.path.exists(os.path.join(tmp, "thumbs/a.jpg")) and os.path.exists(os.path.join(tmp, "hero.JPG"))
    page_out = open(os.path.join(tmp, "index.html")).read()
    assert "Content-Security-Policy" in page_out and r["find"] not in page_out
finally:
    shutil.rmtree(tmp)

# sync_one: a rejected download leaves the live folder alone
src = tempfile.mkdtemp()
try:
    os.makedirs(os.path.join(src, known["id"]))
    open(os.path.join(src, known["id"], "index.html"), "w").write("<title>tiny</title>")
    dst = s.folder(known)
    before = sorted(os.listdir(dst)) if os.path.isdir(dst) else None
    assert "too small" in s.sync_one(src, known)
    assert (sorted(os.listdir(dst)) if os.path.isdir(dst) else None) == before
finally:
    shutil.rmtree(src)

# sync_one success: new copy replaces old (stale files dropped), rules applied, no temp left
root, src = tempfile.mkdtemp(), tempfile.mkdtemp()
real_root, s.ROOT = s.ROOT, root
try:
    dst = s.folder(known); os.makedirs(dst)
    open(os.path.join(dst, "stale.html"), "w").write("old")
    os.makedirs(os.path.join(src, known["id"], "data"))
    open(os.path.join(src, known["id"], "index.html"), "w").write("<html><head><title>t</title></head><body>" + "x" * 10_000 + "</body></html>")
    open(os.path.join(src, known["id"], "data", "d.json"), "w").write("{}")
    assert s.sync_one(src, known) is None
    assert os.listdir(dst) == ["index.html"], os.listdir(dst)
    assert "Content-Security-Policy" in open(os.path.join(dst, "index.html")).read()
    assert [n for n in os.listdir(os.path.dirname(dst)) if n.startswith(".sync-")] == [], "temp dir left behind"
finally:
    s.ROOT = real_root; shutil.rmtree(root); shutil.rmtree(src)

# redact.json patterns: mobiles and personal-provider emails go, images and kept values don't
t = s.redact('"how":"contact chair Anna on 07700 900123.","get":"Email example.group@yahoo.com.","c":"example.club@hotmail.co.uk"')
assert "07700 900123" not in t and "example.group" not in t and "example.club@" not in t, t
assert "(number on group website)" in t and "(email on group website)." in t, t
assert s.redact("call 07700900456 or help@example.gov.uk") == "call (number on group website) or help@example.gov.uk"
img = "data:image/png;base64,AAAA+07123456789/BBBB=="
assert s.redact(f'<img src="{img}">') == f'<img src="{img}">', "base64 must never be edited"
assert "'" not in s.PATTERNS[0][1] + s.PATTERNS[1][1], "replacements sit inside JS strings: no quotes"
s.KEEP.add("07700 900789")
assert s.redact("ring 07700 900789") == "ring 07700 900789", "keep list"
s.KEEP.discard("07700 900789")
# --- PUBLIC_DATA: a root data.json is published and redacted; elsewhere it still goes ---
tmp = tempfile.mkdtemp()
try:
    body = '{"how":"contact chair Anna on 07700 900123.","u":"https://claude.ai/artifact/' + known["id"] + '"}'
    for rel, text in {"index.html": "<html><head><title>t</title></head><body>x</body></html>",
                      "data.json": body,
                      "nested/data.json": "{}", "other.json": "{}"}.items():
        os.makedirs(os.path.dirname(os.path.join(tmp, rel)) or tmp, exist_ok=True)
        open(os.path.join(tmp, rel), "w").write(text)
    removed = s.fix_pages(tmp)
    assert "data.json" not in removed, "a root data.json must survive: the page fetches it"
    assert sorted(removed) == sorted(["nested/data.json", "other.json"]), removed
    kept = open(os.path.join(tmp, "data.json")).read()
    assert "07700 900123" not in kept, "a published data file MUST be redacted like a page"
    assert "(number on group website)" in kept, kept
    assert s.BASE_URL + known["area"] in kept, "artifact links in data are repointed at the mirror"
    import json as _j
    _j.loads(kept)  # redaction must leave it valid JSON
finally:
    shutil.rmtree(tmp)

# check_data: valid, absent, and corrupt
tmp = tempfile.mkdtemp()
try:
    assert s.check_data(tmp) is None, "no data file is fine"
    open(os.path.join(tmp, "data.json"), "w").write('{"a":1}')
    assert s.check_data(tmp) is None
    open(os.path.join(tmp, "data.json"), "w").write('{"a":1,')
    assert "not valid JSON" in s.check_data(tmp)
finally:
    shutil.rmtree(tmp)

# sync_one rejects a corrupt data file and leaves the live folder untouched
root, src = tempfile.mkdtemp(), tempfile.mkdtemp()
real_root, s.ROOT = s.ROOT, root
try:
    dst = s.folder(known); os.makedirs(dst)
    open(os.path.join(dst, "index.html"), "w").write("live page")
    os.makedirs(os.path.join(src, known["id"]))
    open(os.path.join(src, known["id"], "index.html"), "w").write("<html><head><title>t</title></head><body>" + "x" * 10_000 + "</body></html>")
    open(os.path.join(src, known["id"], "data.json"), "w").write("{oops")
    assert "not valid JSON" in s.sync_one(src, known)
    assert open(os.path.join(dst, "index.html")).read() == "live page", "live page must be untouched"
finally:
    s.ROOT = real_root; shutil.rmtree(root); shutil.rmtree(src)

# --- chunk files (Leeds Menu Watch): root venues-N.json is published like data.json ---
assert s.is_public_data("venues-1.json") and s.is_public_data("venues-12.json")
for bad in ("venues-0.json", "venues-.json", "venues-backup.json", "venues-1.json.bak", "Venues-1.json", "other.json"):
    assert not s.is_public_data(bad), bad
tmp = tempfile.mkdtemp()
try:
    chunk = '{"venues":[{"name":"Cafe","how":"contact chair Anna on 07700 900123."}]}'
    for rel, text in {"index.html": "<html><head><title>t</title></head><body>x</body></html>",
                      "data.json": '{"chunks":["venues-1.json","venues-3.json"]}',
                      "venues-1.json": chunk, "venues-3.json": chunk,
                      "nested/venues-3.json": "{}", "venues-backup.json": "{}"}.items():
        os.makedirs(os.path.dirname(os.path.join(tmp, rel)) or tmp, exist_ok=True)
        open(os.path.join(tmp, rel), "w").write(text)
    removed = s.fix_pages(tmp)
    assert sorted(removed) == sorted(["nested/venues-3.json", "venues-backup.json"]), removed
    for n in ("venues-1.json", "venues-3.json"):
        kept = open(os.path.join(tmp, n)).read()
        assert "07700 900123" not in kept, "a published chunk MUST be redacted like data.json"
        _j.loads(kept)
    assert s.check_data(tmp) is None
    open(os.path.join(tmp, "venues-3.json"), "w").write('{"venues":[')
    assert "venues-3.json is not valid JSON" in s.check_data(tmp)
finally:
    shutil.rmtree(tmp)

# sync_one: a corrupt chunk stops the page and leaves the live copy; good chunks are published
root, src = tempfile.mkdtemp(), tempfile.mkdtemp()
real_root, s.ROOT = s.ROOT, root
try:
    dst = s.folder(known); os.makedirs(dst)
    open(os.path.join(dst, "index.html"), "w").write("live page")
    a = os.path.join(src, known["id"]); os.makedirs(a)
    open(os.path.join(a, "index.html"), "w").write("<html><head><title>t</title></head><body>" + "x" * 10_000 + "</body></html>")
    open(os.path.join(a, "data.json"), "w").write('{"chunks":["venues-1.json","venues-2.json"]}')
    open(os.path.join(a, "venues-1.json"), "w").write('{"venues":[]}')
    open(os.path.join(a, "venues-2.json"), "w").write('{oops')
    assert "venues-2.json is not valid JSON" in s.sync_one(src, known)
    assert open(os.path.join(dst, "index.html")).read() == "live page", "live page must be untouched"
    open(os.path.join(a, "venues-2.json"), "w").write('{"venues":[]}')
    assert s.sync_one(src, known) is None
    assert sorted(os.listdir(dst)) == ["data.json", "index.html", "venues-1.json", "venues-2.json"], os.listdir(dst)
finally:
    s.ROOT = real_root; shutil.rmtree(root); shutil.rmtree(src)

print("ok")

# hub + area pages (build_hub writes into the repo, so check the result in place)
s.build_hub()
hub = open(os.path.join(s.ROOT, "index.html"), encoding="utf-8").read()
assert '<h2><a href="east-kent/">' in hub, "area headings must link to the area page"
ek = open(os.path.join(s.ROOT, "east-kent", "index.html"), encoding="utf-8").read()
assert 'href="../sky/ramsgate/"' in ek, "Ramsgate night sky must show on the East Kent page"
assert 'href="../tayside/' not in ek, "area page must list only its own area"
assert 'href="../sky/space-weather/?place=thanet"' in ek, "links: Space Weather opens for Thanet from the East Kent page"
assert 'sky/space-weather/?place=tayside"' in hub, "links: and for Tayside under Tayside on the hub"
sky = hub.split('<a href="sky/">')[1]
assert "night sky" not in sky, "night-sky pages move to their own areas"
print("hub ok")
npt = open(os.path.join(s.ROOT, "neath-port-talbot", "index.html"), encoding="utf-8").read()
assert npt.count('<p class="lede">') == 2 and "Croeso!" in npt, "intros: NPT page opens with its two intro paragraphs"
assert npt.count("<small>") == 12 and 'title="Your stargazing guide for Neath' in npt, "blurbs: every NPT tile has hover text and a subtitle"
assert "Croeso!" not in hub and "<small>" not in hub, "intros and blurbs stay off the main hub"
for key in s.M["areas"]:
    page = open(os.path.join(s.ROOT, key, "index.html"), encoding="utf-8").read()
    assert page.count("<li>") == page.count("<small>") > 0, f"blurbs: every tile on the {key} page has a subtitle"
# an area with no intro keeps the default lede and plain tiles
saved = s.M.pop("intros"); s.build_hub(); s.M["intros"] = saved
ek = open(os.path.join(s.ROOT, "east-kent", "index.html"), encoding="utf-8").read()
assert "Every dashboard for East Kent" in ek and "<small>" not in ek, "no intro: default lede, no subtitles"
s.build_hub()
print("intro ok")

# --- dead-link safety net (LINKS.md, dashboards-source): ledger-dead URLs lose their link
import json as _json
dead = ["https://gone.example/events/72", "https://gone.example/events/7"]
page = ('const DATA={"events":[{"title":"A","url":"https://gone.example/events/72"},'
        '{"title":"B","url":"https:\\/\\/gone.example\\/events\\/7"},'
        '{"title":"C","url":"https://gone.example/events/72?x=1"},'
        '{"title":"D","url":"https://ok.example/"}]};'
        'const t="see https://gone.example/events/72 for details";')
out = s.drop_dead(page, dead)
assert '"url":"","title"' not in out and out.count('"url":""') == 2, out
assert "events/72?x=1" in out, "a longer URL that merely starts with a dead one must stay"
assert "https://ok.example/" in out
assert "see https://gone.example/events/72 for details" in out, "only whole quoted values change"
assert s.drop_dead(out, dead) == out, "drop_dead must be idempotent"
assert s.drop_dead(page, []) == page

with tempfile.TemporaryDirectory() as tmp:
    p = os.path.join(tmp, "ledger.json")
    with open(p, "w") as f:
        _json.dump({"urls": {
            "https://a.example/1": {"state": "dead", "dead_runs": 2},
            "https://a.example/12": {"state": "dead", "dead_runs": 3},
            "https://b.example/": {"state": "dead", "dead_runs": 1},
            "https://c.example/": {"state": "cant_check", "cant_check_runs": 5}}}, f)
    assert s.dead_links(p) == ["https://a.example/12", "https://a.example/1"], \
        "only dead on 2+ runs, longest first; one dead run or cant_check never hides a link"
    assert s.dead_links(os.path.join(tmp, "missing.json")) == []
print("dead links ok")

# --- Sarah's corrections: replace swaps a whole quoted URL, before drop_dead could blank it
swaps = [("https://www.dundeeramblers.org.uk/", "https://www.ramblers.org.uk/go-walking/ramblers-groups/dundee-district-group")]
pg = ('{"clubs":[{"name":"Ramblers","url":"https://www.dundeeramblers.org.uk/"},'
      '{"name":"Esc","url":"https:\\/\\/www.dundeeramblers.org.uk\\/"},'
      '{"name":"Longer","url":"https://www.dundeeramblers.org.uk/walks"}]}')
out = s.apply_swaps(pg, swaps)
assert out.count("dundee-district-group") == 2, out
assert "https:\\/\\/www.ramblers.org.uk\\/go-walking" in out, "JSON-escaped spelling swapped in escaped form"
assert "https://www.dundeeramblers.org.uk/walks" in out, "a longer URL is left alone"
assert s.apply_swaps(out, swaps) == out, "idempotent"
assert s.drop_dead(out, ["https://www.dundeeramblers.org.uk/"]).count("dundee-district-group") == 2, "a swapped URL is not blanked"
with tempfile.TemporaryDirectory() as tmp:
    p = os.path.join(tmp, "c.json")
    with open(p, "w") as f:
        _json.dump({"corrections": [
            {"action": "replace", "old_urls": ["https://a.example/", "https://www.a.example/"], "new_url": "https://a.org/"},
            {"action": "keep_review", "old_urls": ["https://k.example/"], "new_url": "https://k.org/"},
            {"action": "keep_review", "old_urls": ["https://n.example/"], "new_url": None},
            {"action": "remove", "old_urls": ["https://gone.example/"], "new_url": None},
            {"action": "drop_link", "old_urls": ["https://d.example/"], "new_url": None}]}, f)
    got = s.url_swaps(p)
    assert set(got) == {("https://a.example/", "https://a.org/"), ("https://www.a.example/", "https://a.org/"),
                        ("https://k.example/", "https://k.org/")}, got
    assert got[0][0] == "https://www.a.example/", "longest first"
    assert s.url_swaps(os.path.join(tmp, "missing.json")) == []
print("corrections ok")
