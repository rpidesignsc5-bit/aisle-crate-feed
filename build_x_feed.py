"""Turn the Aisle & Crate ChatGPT feed (JSONL) into CSV parts for X Shopping Manager / Grok Bot.
An item always lands in the same part. Usage: python3 build_x_feed.py feed.jsonl outdir"""
import csv, json, os, re, sys

PARTS = 4
MAX_BYTES = 95_000_000  # GitHub refuses files of 100 MB and up
COLS = ['id', 'title', 'description', 'availability', 'condition', 'price', 'link', 'image_link', 'brand',
        'mpn', 'sale_price', 'product_type', 'item_group_id', 'color', 'size', 'additional_image_link']


def main(src, outdir):
    files = [open(os.path.join(outdir, f'aac-x-feed-{i + 1}.csv'), 'w', newline='', encoding='utf-8') for i in range(PARTS)]
    writers = [csv.DictWriter(f, COLS) for f in files]
    for w in writers:
        w.writeheader()
    n = 0
    for line in open(src, encoding='utf-8'):
        r = json.loads(line)
        desc = re.sub(r'\s+', ' ', r['description']).strip()
        if len(desc) > 900:
            desc = desc[:900].rsplit(' ', 1)[0]
        writers[int(r['item_id']) // 1000 % PARTS].writerow({
            'id': r['item_id'], 'title': r['title'], 'description': desc,
            'availability': r['availability'].replace('_', ' '), 'condition': r['condition'], 'price': r['price'],
            'link': r['url'], 'image_link': r['image_url'], 'brand': r['brand'][:100], 'mpn': r.get('mpn', '')[:100],
            'sale_price': r.get('sale_price', ''), 'product_type': r.get('product_category', ''),
            'item_group_id': r.get('group_id', ''), 'color': r.get('color', '')[:100], 'size': r.get('size', '')[:100],
            'additional_image_link': ','.join((r.get('additional_image_urls') or [])[:2])})
        n += 1
    sizes = [f.tell() for f in files]
    print(f'x_rows={n} bytes={sizes}')
    if max(sizes) > MAX_BYTES:
        sys.exit('An X feed part is too big for GitHub')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
