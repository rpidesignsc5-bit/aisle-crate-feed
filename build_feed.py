#!/usr/bin/env python3
"""Build the Aisle & Crate OpenAI (ChatGPT) product feed as JSONL.

Uses Shopify's public (tokenless) Storefront API. Shopify caps any one product
list at 25,000 items, so we read in created-date windows: sorted by created
date, read up to ~24,750, then start a new window at the last created date and
skip ids we already have. This keeps working past 25K products.
"""
import json, re, html, sys, urllib.request, time

BASE = "https://aisleandcrate.com"
API = f"{BASE}/api/2025-07/graphql.json"
OUT = sys.argv[1] if len(sys.argv) > 1 else "aisle-crate-openai-feed.jsonl"
WINDOW_CAP = 24750  # stay under Shopify's 25,000 pagination limit

QUERY = """query($c:String,$q:String){ products(first:250, after:$c, query:$q, sortKey:CREATED_AT){
 pageInfo{hasNextPage endCursor}
 nodes{ id handle title vendor productType isGiftCard createdAt descriptionHtml
  images(first:6){nodes{url}} options{name}
  variants(first:100){nodes{ id title sku availableForSale price{amount} compareAtPrice{amount}
   image{url} selectedOptions{name value} }} } } }"""


def post(cursor, q):
    body = json.dumps({"query": QUERY, "variables": {"c": cursor, "q": q}}).encode()
    req = urllib.request.Request(API, data=body, headers={
        "Content-Type": "application/json", "User-Agent": "AisleCrateFeed/2.0"})
    last = None
    for i in range(8):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                j = json.load(r)
            if j.get("errors"):
                raise RuntimeError(j["errors"][0].get("message"))
            return j["data"]["products"]
        except Exception as e:
            last = e
            wait = min(15 * (i + 1), 90)
            hdrs = getattr(e, "headers", None)
            ra = hdrs.get("Retry-After") if hdrs else None
            if ra and ra.isdigit(): wait = max(wait, int(ra))
            print(f"request try {i+1}/8 failed: {e!r}; retrying in {wait}s", flush=True)
            time.sleep(wait)
    raise SystemExit(f"failed request: {last!r}")


def all_products():
    seen, since, window = set(), None, 0
    while True:
        window += 1
        q = f"created_at:>={since}" if since else None
        cursor, n, added, last = None, 0, 0, None
        while True:
            page = post(cursor, q)
            for p in page["nodes"]:
                n += 1; last = p["createdAt"]
                if p["id"] in seen: continue
                seen.add(p["id"]); added += 1
                yield p
            if not page["pageInfo"]["hasNextPage"]:
                print(f"window {window}: read {n}, new {added}, done", flush=True)
                return
            if n >= WINDOW_CAP: break
            cursor = page["pageInfo"]["endCursor"]
            time.sleep(0.2)
        print(f"window {window}: read {n}, new {added}, next from {last}", flush=True)
        if added == 0:
            print("WARNING: no new products in window; over 25K share one created date. Stopping.", flush=True)
            return
        since = last


def text(h):
    h = re.sub(r"(?is)<(script|style|iframe)[^>]*>.*?</\1>", " ", h or "")
    h = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r"\s*\n\s*", "\n", t).strip()
    return t[:4990]


def num(gid): return gid.rsplit("/", 1)[-1]
def money(v): return f"{float(v):.2f} USD"


rows, products, skipped = [], 0, 0
for p in all_products():
    products += 1
    imgs = [i["url"] for i in p["images"]["nodes"]]
    if not imgs or p.get("isGiftCard") or (p.get("productType") or "").lower() == "gift card":
        skipped += 1; continue
    first, extra = imgs[0], imgs[1:6]
    variants = [v for v in p["variants"]["nodes"] if float((v.get("price") or {}).get("amount") or 0) > 0]
    multi = len(variants) > 1
    desc = text(p.get("descriptionHtml")) or p["title"]
    pid = num(p["id"])
    for v in variants:
        vid = num(v["id"])
        vd = {}
        for so in v.get("selectedOptions") or []:
            val, n = so.get("value"), so.get("name") or ""
            if val and val != "Default Title":
                vd[re.sub(r"(?i)^please (choose|select) an? |:$", "", n).strip().lower() or n] = val
        price = float(v["price"]["amount"])
        cmp = float((v.get("compareAtPrice") or {}).get("amount") or 0)
        row = {
            "item_id": vid,
            "title": (p["title"] + (f" - {v['title']}" if multi and v["title"] != "Default Title" else ""))[:150],
            "description": desc,
            "url": f"{BASE}/products/{p['handle']}?variant={vid}",
            "brand": p.get("vendor") or "Aisle & Crate",
            "seller_name": "Aisle & Crate",
            "seller_url": BASE,
            "image_url": (v.get("image") or {}).get("url") or first,
            "additional_image_urls": extra,
            "availability": "in_stock" if v.get("availableForSale") else "out_of_stock",
            "price": money(cmp if cmp > price else price),
            "condition": "new",
            "target_countries": ["US"],
            "store_country": "US",
            "is_eligible_search": True,
            "accepts_returns": True,
            "return_deadline_in_days": 30,
            "return_policy": f"{BASE}/policies/refund-policy",
            "seller_privacy_policy": f"{BASE}/policies/privacy-policy",
            "seller_tos": f"{BASE}/policies/terms-of-service",
        }
        if cmp > price: row["sale_price"] = money(price)
        if p.get("productType"): row["product_category"] = p["productType"]
        if v.get("sku"): row["mpn"] = v["sku"]
        if multi:
            row.update(group_id=f"P{pid}", listing_has_variations=True, variant_dict=vd)
            if "color" in vd: row["color"] = vd["color"]
            if "size" in vd: row["size"] = vd["size"]
        rows.append(row)

with open(OUT, "w") as f:
    for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")
print(f"rows={len(rows)} products={products} skipped_products={skipped} out={OUT}")
