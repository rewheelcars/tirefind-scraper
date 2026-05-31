"""
TireFind UAE — Scraper v3 with Free Rotating Proxies
Uses free proxy lists to bypass IP blocking
"""

from flask import Flask, jsonify, request
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import re
import concurrent.futures
import logging
import random
import time

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TIMEOUT = 15

# ════════════════════════════════════════
#  FREE PROXY MANAGER
# ════════════════════════════════════════

# Free proxy sources
PROXY_SOURCES = [
    'https://api.proxyscrape.com/v2/?request=getproxies&protocol=http&timeout=5000&country=all&ssl=all&anonymity=all',
    'https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt',
    'https://raw.githubusercontent.com/ShiftyTR/Proxy-List/master/http.txt',
    'https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt',
]

proxy_pool = []
last_proxy_refresh = 0
PROXY_REFRESH_INTERVAL = 300  # refresh every 5 minutes

def refresh_proxies():
    """Fetch fresh proxies from free sources"""
    global proxy_pool, last_proxy_refresh
    
    proxies = set()
    for source in PROXY_SOURCES:
        try:
            r = requests.get(source, timeout=10)
            if r.status_code == 200:
                lines = r.text.strip().split('\n')
                for line in lines:
                    line = line.strip()
                    if re.match(r'^\d+\.\d+\.\d+\.\d+:\d+$', line):
                        proxies.add(line)
        except:
            continue
    
    proxy_pool = list(proxies)
    last_proxy_refresh = time.time()
    logger.info(f"Loaded {len(proxy_pool)} proxies")
    return proxy_pool

def get_proxy():
    """Get a random proxy from the pool"""
    global proxy_pool, last_proxy_refresh
    
    # Refresh if empty or stale
    if not proxy_pool or (time.time() - last_proxy_refresh) > PROXY_REFRESH_INTERVAL:
        refresh_proxies()
    
    if proxy_pool:
        proxy = random.choice(proxy_pool)
        return {
            'http': f'http://{proxy}',
            'https': f'http://{proxy}',
        }
    return None

def remove_bad_proxy(proxy_dict):
    """Remove a failed proxy from the pool"""
    global proxy_pool
    if proxy_dict:
        proxy_str = proxy_dict.get('http', '').replace('http://', '')
        if proxy_str in proxy_pool:
            proxy_pool.remove(proxy_str)

# ════════════════════════════════════════
#  SMART HTTP FETCHER
# ════════════════════════════════════════

# Rotate user agents to look like different browsers
USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1',
    'Mozilla/5.0 (iPad; CPU OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1',
]

def get_headers():
    """Get randomized headers to look like a real browser"""
    return {
        'User-Agent': random.choice(USER_AGENTS),
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9,ar;q=0.8',
        'Accept-Encoding': 'gzip, deflate, br',
        'Connection': 'keep-alive',
        'Cache-Control': 'no-cache',
        'Pragma': 'no-cache',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'none',
        'Upgrade-Insecure-Requests': '1',
    }

def fetch_page(url, use_proxy=True, retries=3):
    """
    Fetch a page with proxy rotation and retries.
    Falls back to direct connection if proxies fail.
    """
    last_error = None
    
    # Try with proxies first
    if use_proxy:
        for attempt in range(retries):
            proxy = get_proxy()
            if not proxy:
                break
            try:
                r = requests.get(
                    url,
                    headers=get_headers(),
                    proxies=proxy,
                    timeout=10,
                    allow_redirects=True
                )
                if r.status_code == 200 and len(r.text) > 500:
                    logger.info(f"Fetched via proxy: {url[:50]}")
                    return BeautifulSoup(r.text, 'html.parser'), r.text
                elif r.status_code in [403, 429, 503]:
                    remove_bad_proxy(proxy)
            except Exception as e:
                remove_bad_proxy(proxy)
                last_error = e
                continue
    
    # Fallback: direct connection with randomized headers
    try:
        r = requests.get(
            url,
            headers=get_headers(),
            timeout=TIMEOUT,
            allow_redirects=True
        )
        if r.status_code == 200:
            logger.info(f"Fetched directly: {url[:50]}")
            return BeautifulSoup(r.text, 'html.parser'), r.text
    except Exception as e:
        last_error = e
    
    logger.warning(f"Failed to fetch {url[:50]}: {last_error}")
    return None, ''


# ════════════════════════════════════════
#  DATA EXTRACTION HELPERS
# ════════════════════════════════════════

def extract_price(text):
    """Extract AED price from text"""
    if not text:
        return None
    text = str(text).replace(',', '').replace('\xa0', ' ')
    m = re.search(r'(\d+(?:\.\d{1,2})?)', text)
    if m:
        val = float(m.group(1))
        if 50 < val < 10000:
            return f"AED {val:.0f}"
    return None

def extract_brand_model(full_name):
    """Split tire name into brand and model"""
    # Remove size patterns
    clean = re.sub(r'\d{3}/\d{2}\s*[Rr]\d{2}[^\s]*', '', full_name)
    clean = re.sub(r'\s+', ' ', clean).strip()
    parts = clean.split()
    if len(parts) >= 2:
        return parts[0], ' '.join(parts[1:])
    elif len(parts) == 1:
        return parts[0], ''
    return 'Unknown', full_name

def extract_from_json_ld(html, w, a, r):
    """Extract product data from JSON-LD structured data"""
    results = []
    try:
        import json
        # Find all JSON-LD blocks
        json_blocks = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.DOTALL)
        for block in json_blocks:
            try:
                data = json.loads(block)
                # Handle both single product and array
                if isinstance(data, list):
                    items = data
                elif isinstance(data, dict):
                    items = [data]
                else:
                    continue
                
                for item in items:
                    if item.get('@type') not in ['Product', 'Offer']:
                        continue
                    name = item.get('name', '')
                    size_check = f"{w}/{a}" 
                    if size_check not in name and f"{w}-{a}" not in name:
                        continue
                    
                    price = None
                    offers = item.get('offers', {})
                    if isinstance(offers, dict):
                        price = extract_price(str(offers.get('price', '')))
                    elif isinstance(offers, list) and offers:
                        price = extract_price(str(offers[0].get('price', '')))
                    
                    if name and price:
                        brand, model = extract_brand_model(name)
                        results.append({
                            'brand': brand, 'model': model,
                            'size': f"{w}/{a}R{r}",
                            'price': price, 'stock': 'in',
                            'tags': [], 'link': ''
                        })
            except:
                continue
    except:
        pass
    return results

def extract_known_brands(html, w, a, r, site_url):
    """Last resort: find known tire brands and nearby prices"""
    results = []
    BRANDS = [
        'Michelin', 'Continental', 'Bridgestone', 'Pirelli', 'Goodyear',
        'Dunlop', 'Yokohama', 'Hankook', 'Falken', 'Toyo', 'Nexen',
        'Kumho', 'Maxxis', 'Nitto', 'Cooper', 'BFGoodrich', 'Roadstone',
        'Accelera', 'Zeetex', 'Linglong', 'Blackhawk', 'Hifly', 'Sailun',
        'Landsail', 'Rotalla', 'Firemax', 'Habilead', 'Roadx', 'Kapsen',
        'Triangle', 'Westlake', 'Ovation', 'Vitour', 'Aplus', 'Fullrun'
    ]
    
    size_str = f"{w}/{a}"
    if size_str not in html and f"{w}-{a}" not in html:
        return []
    
    # Find prices in the page
    prices = re.findall(r'AED\s*([\d,]+(?:\.\d{2})?)', html)
    prices = [float(p.replace(',', '')) for p in prices if 50 < float(p.replace(',', '')) < 8000]
    
    seen_brands = set()
    for brand in BRANDS:
        if brand.lower() in html.lower() and brand not in seen_brands:
            seen_brands.add(brand)
            # Try to find model near brand name
            pattern = brand + r'\s+([\w\s\+\-\.]+?)(?=\s*(?:AED|\d{3}/|\n|<))'
            model_match = re.search(pattern, html, re.IGNORECASE)
            model = model_match.group(1).strip()[:40] if model_match else 'Available'
            
            price_idx = len(seen_brands) - 1
            price = f"AED {prices[price_idx]:.0f}" if price_idx < len(prices) else 'Call for price'
            
            results.append({
                'brand': brand, 'model': model,
                'size': f"{w}/{a}R{r}",
                'price': price, 'stock': 'in',
                'tags': ['Visit site for details'],
                'link': site_url
            })
            
            if len(results) >= 5:
                break
    
    return results


# ════════════════════════════════════════
#  SITE SCRAPERS
# ════════════════════════════════════════

def scrape_proshop(w, a, r):
    url = f"https://proshop.ae/tyres?width={w}&ratio={a}&diameter={r}"
    results = []
    try:
        soup, html = fetch_page(url)
        if not soup: return []

        # Try JSON-LD first
        results = extract_from_json_ld(html, w, a, r)
        for res in results: res['link'] = url; res['source'] = 'proshop.ae'
        if results: return results

        # Try structured HTML
        products = soup.select('.product-item-info, li.item.product, .product-item')
        for p in products[:10]:
            try:
                name_el = p.select_one('.product-item-link, a.product-item-link')
                if not name_el: continue
                full_name = name_el.get_text(strip=True)
                if w not in full_name and w not in name_el.get('href', ''): continue

                special = p.select_one('.special-price .price')
                regular = p.select_one('.old-price .price, .regular-price .price')
                any_price = p.select_one('.price')

                price = extract_price(special.get_text() if special else (any_price.get_text() if any_price else ''))
                orig_price = extract_price(regular.get_text()) if regular else None
                if not price: continue

                brand, model = extract_brand_model(full_name)
                link = name_el.get('href', url)
                if link.startswith('/'): link = 'https://proshop.ae' + link

                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'original_price': orig_price,
                    'stock': 'in', 'tags': [],
                    'link': link, 'source': 'proshop.ae'
                })
            except: continue

        # Brand fallback
        if not results:
            results = extract_known_brands(html, w, a, r, url)
            for res in results: res['source'] = 'proshop.ae'

    except Exception as e:
        logger.error(f"proshop: {e}")
    return results


def scrape_pitstop(w, a, r):
    url = f"https://www.pitstoparabia.com/en/tyres/{w}-{a}-r{r}"
    results = []
    try:
        soup, html = fetch_page(url)
        if not soup: return []

        results = extract_from_json_ld(html, w, a, r)
        for res in results: res['link'] = url; res['source'] = 'pitstoparabia.com'
        if results: return results

        products = soup.select('.product-item-info, .product-item, li.item')
        for p in products[:8]:
            try:
                name_el = p.select_one('a, .product-name, h2, h3')
                price_el = p.select_one('.price, [class*="price"]')
                if not name_el or not price_el: continue
                full_name = name_el.get_text(strip=True)
                price = extract_price(price_el.get_text())
                if not price: continue
                brand, model = extract_brand_model(full_name)
                link = name_el.get('href', url)
                if link.startswith('/'): link = 'https://www.pitstoparabia.com' + link
                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'stock': 'in', 'tags': [],
                    'link': link, 'source': 'pitstoparabia.com'
                })
            except: continue

        if not results:
            results = extract_known_brands(html, w, a, r, url)
            for res in results: res['source'] = 'pitstoparabia.com'

    except Exception as e:
        logger.error(f"pitstop: {e}")
    return results


def scrape_yallatyre(w, a, r):
    url = f"https://www.yallatyre.com/tyres/{w}-{a}-r{r}.html"
    results = []
    try:
        soup, html = fetch_page(url)
        if not soup: return []

        results = extract_from_json_ld(html, w, a, r)
        for res in results: res['link'] = url; res['source'] = 'yallatyre.com'
        if results: return results

        products = soup.select('.product-item-info, li.item.product')
        for p in products[:8]:
            try:
                name_el = p.select_one('.product-item-link')
                price_el = p.select_one('[data-price-type="finalPrice"] .price, .special-price .price, .price')
                old_el = p.select_one('[data-price-type="oldPrice"] .price, .old-price .price')
                if not name_el: continue
                price = extract_price(price_el.get_text()) if price_el else None
                if not price: continue
                orig = extract_price(old_el.get_text()) if old_el else None
                brand, model = extract_brand_model(name_el.get_text(strip=True))
                stock = 'in'
                stock_el = p.select_one('.stock')
                if stock_el and 'out' in stock_el.get_text().lower(): stock = 'out'
                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'original_price': orig,
                    'stock': stock, 'tags': [],
                    'link': name_el.get('href', url), 'source': 'yallatyre.com'
                })
            except: continue

        if not results:
            results = extract_known_brands(html, w, a, r, url)
            for res in results: res['source'] = 'yallatyre.com'

    except Exception as e:
        logger.error(f"yallatyre: {e}")
    return results


def scrape_tyresonline(w, a, r):
    url = f"https://www.tyresonline.ae/en/all-tyres/tyre-size/{w}-{a}-r{r}.html"
    results = []
    try:
        soup, html = fetch_page(url)
        if not soup: return []

        results = extract_from_json_ld(html, w, a, r)
        for res in results: res['link'] = url; res['source'] = 'tyresonline.ae'
        if results: return results

        products = soup.select('.product-item-info, li.item.product')
        for p in products[:8]:
            try:
                name_el = p.select_one('.product-item-link, a.product-item-link')
                price_el = p.select_one('[data-price-type="finalPrice"] .price, .price')
                old_el = p.select_one('[data-price-type="oldPrice"] .price, .old-price .price')
                if not name_el: continue
                price = extract_price(price_el.get_text()) if price_el else None
                if not price: continue
                orig = extract_price(old_el.get_text()) if old_el else None
                brand, model = extract_brand_model(name_el.get_text(strip=True))
                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'original_price': orig,
                    'stock': 'in', 'tags': [],
                    'link': name_el.get('href', url), 'source': 'tyresonline.ae'
                })
            except: continue

        if not results:
            results = extract_known_brands(html, w, a, r, url)
            for res in results: res['source'] = 'tyresonline.ae'

    except Exception as e:
        logger.error(f"tyresonline: {e}")
    return results


def scrape_myzdegree(w, a, r):
    url = f"https://www.myzdegree.com/shop/tyres/car-tyres?width={w}&height={a}&rim={r}"
    results = []
    try:
        soup, html = fetch_page(url)
        if not soup: return []

        results = extract_from_json_ld(html, w, a, r)
        for res in results: res['link'] = url; res['source'] = 'myzdegree.com'
        if results: return results

        size_str = f"{w}/{a}"
        products = soup.select('.product-item, li.item, .tyre-item, .product-card')
        for p in products[:8]:
            try:
                text = p.get_text()
                if size_str not in text and f"{w}-{a}" not in text: continue
                name_el = p.select_one('a, h2, h3, .name')
                price_els = p.select('.price, [class*="price"]')
                if not name_el: continue
                price = extract_price(price_els[-1].get_text()) if price_els else None
                orig = extract_price(price_els[0].get_text()) if len(price_els) > 1 else None
                if not price: continue
                brand, model = extract_brand_model(name_el.get_text(strip=True))
                link = name_el.get('href', url)
                if link.startswith('/'): link = 'https://www.myzdegree.com' + link
                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'original_price': orig,
                    'stock': 'in', 'tags': [],
                    'link': link, 'source': 'myzdegree.com'
                })
            except: continue

        if not results:
            results = extract_known_brands(html, w, a, r, url)
            for res in results: res['source'] = 'myzdegree.com'

    except Exception as e:
        logger.error(f"myzdegree: {e}")
    return results


def scrape_generic(site_name, domain, url, w, a, r):
    results = []
    try:
        soup, html = fetch_page(url)
        if not soup: return []

        results = extract_from_json_ld(html, w, a, r)
        for res in results: res['link'] = url; res['source'] = site_name
        if results: return results

        size_str = f"{w}/{a}"
        if size_str not in html and f"{w}-{a}" not in html:
            return []

        selectors = ['.product-item-info', 'li.item.product', '.product-card',
                     '.product-item', 'article', '[class*="product"]']
        products = []
        for sel in selectors:
            products = soup.select(sel)
            if len(products) > 1: break

        for p in products[:6]:
            try:
                text = p.get_text()
                if size_str not in text and f"{w}-{a}" not in text: continue
                name_el = p.select_one('a, h2, h3, .name, [class*="name"]')
                price_el = p.select_one('.price, [class*="price"]')
                if not name_el or not price_el: continue
                price = extract_price(price_el.get_text())
                if not price: continue
                brand, model = extract_brand_model(name_el.get_text(strip=True))
                link = name_el.get('href', url)
                if link.startswith('/'): link = f'https://{domain}' + link
                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'stock': 'in', 'tags': [],
                    'link': link, 'source': site_name
                })
            except: continue

        if not results:
            results = extract_known_brands(html, w, a, r, url)
            for res in results: res['source'] = site_name

    except Exception as e:
        logger.error(f"{site_name}: {e}")
    return results


def scrape_tire_ae(w, a, r):
    return scrape_generic('tire.ae', 'tire.ae',
        f"https://tire.ae/catalogsearch/result/?q={w}%2F{a}R{r}", w, a, r)

def scrape_dubaityreshop(w, a, r):
    return scrape_generic('dubaityreshop.com', 'www.dubaityreshop.com',
        f"https://www.dubaityreshop.com/tyres/{w}-{a}-r{r}", w, a, r)

def scrape_formulauae(w, a, r):
    return scrape_generic('formulauae.com', 'www.formulauae.com',
        f"https://www.formulauae.com/tyres?width={w}&profile={a}&rim={r}", w, a, r)

def scrape_dialatire(w, a, r):
    return scrape_generic('dialatire.com', 'www.dialatire.com',
        f"https://www.dialatire.com/tyre-search?w={w}&p={a}&r={r}", w, a, r)


# ════════════════════════════════════════
#  API ROUTES
# ════════════════════════════════════════

@app.route('/')
def home():
    return jsonify({'status': 'TireFind Scraper v3 with Rotating Proxies'})

@app.route('/ping')
def ping():
    return jsonify({'ok': True, 'proxies': len(proxy_pool)})

@app.route('/search')
def search():
    w = request.args.get('width', '').strip()
    a = request.args.get('aspect', '').strip()
    r = request.args.get('rim', '').strip()

    if not w or not a or not r:
        return jsonify({'ok': False, 'error': 'Missing parameters'}), 400

    logger.info(f"Search: {w}/{a}R{r} | Proxies available: {len(proxy_pool)}")

    scrapers = [
        ('proshop.ae',        lambda: scrape_proshop(w, a, r)),
        ('pitstoparabia.com', lambda: scrape_pitstop(w, a, r)),
        ('yallatyre.com',     lambda: scrape_yallatyre(w, a, r)),
        ('tyresonline.ae',    lambda: scrape_tyresonline(w, a, r)),
        ('myzdegree.com',     lambda: scrape_myzdegree(w, a, r)),
        ('tire.ae',           lambda: scrape_tire_ae(w, a, r)),
        ('dubaityreshop.com', lambda: scrape_dubaityreshop(w, a, r)),
        ('formulauae.com',    lambda: scrape_formulauae(w, a, r)),
        ('dialatire.com',     lambda: scrape_dialatire(w, a, r)),
    ]

    all_results = []
    total = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=9) as executor:
        futures = {executor.submit(fn): name for name, fn in scrapers}
        for future in concurrent.futures.as_completed(futures):
            name = futures[future]
            try:
                tires = future.result()
                if tires:
                    all_results.append({
                        'source': name, 'badge': 'live',
                        'tires': tires, 'count': len(tires)
                    })
                    total += len(tires)
                    logger.info(f"✅ {name}: {len(tires)} results")
                else:
                    logger.info(f"❌ {name}: 0 results")
            except Exception as e:
                logger.error(f"{name}: {e}")

    all_results.sort(key=lambda x: x['count'], reverse=True)

    return jsonify({
        'ok': True,
        'size': f"{w}/{a}R{r}",
        'total': total,
        'sources': len(all_results),
        'results': all_results,
    })


# Pre-load proxies on startup
refresh_proxies()

if __name__ == '__main__':
    app.run(debug=False, host='0.0.0.0', port=5000)
