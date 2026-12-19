#!/usr/bin/env python3
"""Build the Aisle & Crate OpenAI (ChatGPT) product feed as JSONL from the public storefront."""
import json, re, html, sys, urllib.request, time
BASE = "https://aisleandcrate.com"
OUT = sys.argv[1] if len(sys.argv) > 1 else "aisle-crate-openai-feed.jsonl"

def fetch(page):
    url = f"{BASE}/products.json?limit=250&page={page}"
    req = urllib.request.Request(url, headers={"User-Agent": "AisleCrateFeed/1.0"})
    last = None
    for i in range(8):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)["products"]
        except Exception as e:
            last = e
            wait = min(15 * (i + 1), 90)
            hdrs = getattr(e, "headers", None)
            ra = hdrs.get("Retry-After") if hdrs else None
            if ra and ra.isdigit(): wait = max(wait, int(ra))
            print(f"page {page} try {i+1}/8 failed: {e!r}; retrying in {wait}s", flush=True)
            time.sleep(wait)
    raise SystemExit(f"failed page {page}: {last!r}")

def text(h):
    h = re.sub(r"(?is)<(script|style|iframe)[^>]*>.*?</\1>", " ", h or "")
    h = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    t = re.sub(r"\s*\n\s*", "\n", t).strip()
    return t[:4990]

def money(v): return f"{float(v):.2f} USD"

rows, page, skipped = [], 1, 0
while True:
    prods = fetch(page)
    if not prods: break
    for p in prods:
        if not p.get("images") or (p.get("product_type") or "").lower() == "gift card":
            skipped += 1; continue
        imgs = {i["id"]: i["src"] for i in p["images"]}
        first = p["images"][0]["src"]
        extra = [i["src"] for i in p["images"][1:6]]
        opts = [o["name"] for o in p.get("options", [])]
        variants = [v for v in p["variants"] if float(v.get("price") or 0) > 0]
        multi = len(variants) > 1
        desc = text(p.get("body_html")) or p["title"]
        for v in variants:
            vd = {}
            for n, key in zip(opts, ("option1", "option2", "option3")):
                val = v.get(key)
                if val and val != "Default Title":
                    vd[re.sub(r"(?i)^please (choose|select) an? |:$", "", n).strip().lower() or n] = val
            price, cmp = float(v["price"]), float(v.get("compare_at_price") or 0)
            row = {
                "item_id": str(v["id"]),
                "title": (p["title"] + (f" - {v['title']}" if multi and v["title"] != "Default Title" else ""))[:150],
                "description": desc,
                "url": f"{BASE}/products/{p['handle']}?variant={v['id']}",
                "brand": p.get("vendor") or "Aisle & Crate",
                "seller_name": "Aisle & Crate",
                "seller_url": BASE,
                "image_url": imgs.get(v.get("image_id")) or (v.get("featured_image") or {}).get("src") or first,
                "additional_image_urls": extra,
                "availability": "in_stock" if v.get("available") else "out_of_stock",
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
            if p.get("product_type"): row["product_category"] = p["product_type"]
            if v.get("sku"): row["mpn"] = v["sku"]
            if multi:
                row.update(group_id=f"P{p['id']}", listing_has_variations=True, variant_dict=vd)
                if "color" in vd: row["color"] = vd["color"]
                if "size" in vd: row["size"] = vd["size"]
            rows.append(row)
    page += 1
    time.sleep(0.5)
with open(OUT, "w") as f:
    for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")
print(f"rows={len(rows)} products_pages={page-1} skipped_products={skipped} out={OUT}")
