"""
TireFind UAE — Python Scraper Server v2
Improved parsers for all 9 UAE tire websites
"""

from flask import Flask, jsonify, request
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import re
import concurrent.futures
import logging

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
    'Accept-Encoding': 'gzip, deflate, br',
    'Connection': 'keep-alive',
    'Cache-Control': 'no-cache',
}
TIMEOUT = 15


def get_page(url):
    """Fetch a page and return BeautifulSoup object"""
    r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    return BeautifulSoup(r.text, 'html.parser'), r.text


def extract_price(text):
    """Extract AED price from text"""
    text = text.replace(',', '').replace('\xa0', ' ')
    m = re.search(r'(?:AED|aed)?\s*([\d]+(?:\.\d{1,2})?)', text)
    if m:
        val = float(m.group(1))
        if 50 < val < 10000:
            return f"AED {val:.0f}"
    return None


def extract_brand_model(full_name, size_str=''):
    """Split a full tire name into brand and model"""
    # Remove size from name if present
    clean = re.sub(r'\d{3}/\d{2}\s*[Rr]\d{2}[^\s]*', '', full_name).strip()
    clean = re.sub(r'\s+', ' ', clean).strip()
    parts = clean.split()
    if len(parts) >= 2:
        return parts[0], ' '.join(parts[1:])
    elif len(parts) == 1:
        return parts[0], ''
    return 'Unknown', full_name


# ════════════════════════════════════════
#  SCRAPER: proshop.ae
# ════════════════════════════════════════
def scrape_proshop(w, a, r):
    """proshop.ae has clean product pages with size in URL"""
    url = f"https://proshop.ae/tyres?width={w}&ratio={a}&diameter={r}"
    results = []
    try:
        soup, html = get_page(url)
        # Products are in list items with class product-item
        products = soup.select('.product-item-info, .product-item, li.item')
        
        for p in products[:10]:
            try:
                name_el = p.select_one('.product-item-link, a.product-item-link, h2 a, h3 a')
                if not name_el:
                    continue
                    
                full_name = name_el.get_text(strip=True)
                size_check = f"{w}/{a}" 
                if size_check not in full_name and f"{w}-{a}" not in full_name and f"{w}55" not in full_name:
                    # Try checking the link text
                    link_href = name_el.get('href', '')
                    if w not in link_href and w not in full_name:
                        continue

                # Get prices — proshop shows regular and special price
                special_el = p.select_one('.special-price .price, .price-wrapper .price')
                old_el = p.select_one('.old-price .price, .regular-price .price')
                
                price = None
                orig_price = None
                
                if special_el:
                    price = extract_price(special_el.get_text())
                if old_el:
                    orig_price = extract_price(old_el.get_text())
                if not price:
                    price_el = p.select_one('.price')
                    if price_el:
                        price = extract_price(price_el.get_text())
                
                if not price:
                    continue

                brand, model = extract_brand_model(full_name)
                
                # Stock
                stock = 'in'
                stock_el = p.select_one('.stock, .availability')
                if stock_el:
                    st = stock_el.get_text(strip=True).lower()
                    if 'out' in st: stock = 'out'
                    elif 'low' in st: stock = 'low'

                link = name_el.get('href', url)
                if link.startswith('/'): link = 'https://proshop.ae' + link

                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'original_price': orig_price,
                    'stock': stock, 'tags': [],
                    'link': link, 'source': 'proshop.ae'
                })
            except Exception as e:
                logger.warning(f"proshop row: {e}")
                continue

        # If structured scraping failed, try text extraction
        if not results:
            # Search for price patterns near size mentions
            size_pattern = f"{w}/{a}"
            if size_pattern in html:
                # Find product names from page title patterns
                name_matches = re.findall(r'([A-Z][a-z]+(?:\s[A-Z][a-z]+)*)\s+' + w + r'/' + a + r'\s*[Rr]?' + r + r'\s+\w+\s+([\w\s\+\-]+?)(?=\s*AED|\s*Price)', html)
                price_matches = re.findall(r'Special Price\s*AED\s*([\d,]+)', html)
                old_matches = re.findall(r'Regular Price\s*AED\s*([\d,]+)', html)
                
                for i, (brand_part, model_part) in enumerate(name_matches[:6]):
                    price = f"AED {price_matches[i]}" if i < len(price_matches) else 'Call for price'
                    orig = f"AED {old_matches[i]}" if i < len(old_matches) else None
                    results.append({
                        'brand': brand_part.strip(), 'model': model_part.strip(),
                        'size': f"{w}/{a}R{r}",
                        'price': price, 'original_price': orig,
                        'stock': 'in', 'tags': [],
                        'link': url, 'source': 'proshop.ae'
                    })

    except Exception as e:
        logger.error(f"proshop error: {e}")
    return results


# ════════════════════════════════════════
#  SCRAPER: pitstoparabia.com
# ════════════════════════════════════════
def scrape_pitstop(w, a, r):
    url = f"https://www.pitstoparabia.com/en/tyres/{w}-{a}-r{r}"
    results = []
    try:
        soup, html = get_page(url)
        
        # PitStop Arabia uses product cards
        products = soup.select('.product-item, .tyre-card, [class*="product"]')
        
        for p in products[:8]:
            try:
                name_el = p.select_one('a, h2, h3, .product-name')
                price_el = p.select_one('.price, [class*="price"], .amount')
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

        # Text-based fallback
        if not results and (f"{w}/{a}" in html or f"{w}-{a}" in html):
            brands = re.findall(r'(Michelin|Continental|Bridgestone|Pirelli|Goodyear|Dunlop|Yokohama|Hankook|Falken|Toyo|BF Goodrich|Nexen|Kumho)\s+[\w\s]+?' + w + r'/' + a, html)
            prices = re.findall(r'AED\s*([\d,]+(?:\.\d{2})?)', html)
            prices = [p for p in prices if 50 < float(p.replace(',','')) < 5000]
            
            seen = set()
            for i, brand in enumerate(brands[:5]):
                if brand not in seen:
                    seen.add(brand)
                    results.append({
                        'brand': brand, 'model': f'Available — visit site',
                        'size': f"{w}/{a}R{r}",
                        'price': f"AED {prices[i]}" if i < len(prices) else 'Call for price',
                        'stock': 'in', 'tags': ['Check site'],
                        'link': url, 'source': 'pitstoparabia.com'
                    })

    except Exception as e:
        logger.error(f"pitstop error: {e}")
    return results


# ════════════════════════════════════════
#  SCRAPER: yallatyre.com
# ════════════════════════════════════════
def scrape_yallatyre(w, a, r):
    url = f"https://www.yallatyre.com/tyres/{w}-{a}-r{r}.html"
    results = []
    try:
        soup, html = get_page(url)
        
        products = soup.select('.product-item-info, li.item.product')
        for p in products[:8]:
            try:
                name_el = p.select_one('.product-item-link, a.product-item-link')
                price_el = p.select_one('[data-price-type="finalPrice"] .price, .special-price .price, .price')
                old_el = p.select_one('[data-price-type="oldPrice"] .price, .old-price .price')
                stock_el = p.select_one('.stock')

                if not name_el: continue
                full_name = name_el.get_text(strip=True)
                price = extract_price(price_el.get_text()) if price_el else None
                orig_price = extract_price(old_el.get_text()) if old_el else None
                if not price: continue

                brand, model = extract_brand_model(full_name)
                stock = 'in'
                if stock_el:
                    st = stock_el.get_text(strip=True).lower()
                    if 'out' in st: stock = 'out'

                link = name_el.get('href', url)
                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'original_price': orig_price,
                    'stock': stock, 'tags': [],
                    'link': link, 'source': 'yallatyre.com'
                })
            except: continue

        # Fallback: extract from search result snippets in HTML
        if not results:
            # yallatyre uses JSON-LD or meta tags
            pattern = r'"name"\s*:\s*"([^"]*' + w + r'[^"]*)".*?"price"\s*:\s*"([\d.]+)"'
            matches = re.findall(pattern, html, re.DOTALL)
            for name, price in matches[:6]:
                brand, model = extract_brand_model(name)
                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': f"AED {float(price):.0f}",
                    'stock': 'in', 'tags': [],
                    'link': url, 'source': 'yallatyre.com'
                })

    except Exception as e:
        logger.error(f"yallatyre error: {e}")
    return results


# ════════════════════════════════════════
#  SCRAPER: tyresonline.ae
# ════════════════════════════════════════
def scrape_tyresonline(w, a, r):
    url = f"https://www.tyresonline.ae/en/all-tyres/tyre-size/{w}-{a}-r{r}.html"
    results = []
    try:
        soup, html = get_page(url)
        products = soup.select('.product-item-info, li.item.product')
        
        for p in products[:8]:
            try:
                name_el = p.select_one('.product-item-link, a.product-item-link')
                price_el = p.select_one('[data-price-type="finalPrice"] .price, .special-price .price, .price')
                old_el = p.select_one('[data-price-type="oldPrice"] .price, .old-price .price')
                
                if not name_el: continue
                full_name = name_el.get_text(strip=True)
                price = extract_price(price_el.get_text()) if price_el else None
                orig_price = extract_price(old_el.get_text()) if old_el else None
                if not price: continue

                brand, model = extract_brand_model(full_name)
                stock = 'in'
                stock_el = p.select_one('.stock')
                if stock_el and 'out' in stock_el.get_text().lower(): stock = 'out'

                link = name_el.get('href', url)
                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'original_price': orig_price,
                    'stock': stock, 'tags': [],
                    'link': link, 'source': 'tyresonline.ae'
                })
            except: continue

        # JSON-LD fallback
        if not results:
            json_matches = re.findall(r'"name"\s*:\s*"([^"]+)"[^}]*"price"\s*:\s*"?([\d.]+)"?', html)
            for name, price in json_matches[:6]:
                if w not in name and w not in str(price): continue
                brand, model = extract_brand_model(name)
                val = float(price)
                if 50 < val < 10000:
                    results.append({
                        'brand': brand, 'model': model,
                        'size': f"{w}/{a}R{r}",
                        'price': f"AED {val:.0f}",
                        'stock': 'in', 'tags': [],
                        'link': url, 'source': 'tyresonline.ae'
                    })

    except Exception as e:
        logger.error(f"tyresonline error: {e}")
    return results


# ════════════════════════════════════════
#  SCRAPER: myzdegree.com
# ════════════════════════════════════════
def scrape_myzdegree(w, a, r):
    url = f"https://www.myzdegree.com/shop/tyres/car-tyres?width={w}&height={a}&rim={r}"
    results = []
    try:
        soup, html = get_page(url)
        size_str = f"{w}/{a}"
        
        products = soup.select('.product-item, .tyre-item, .product-card, li.item')
        for p in products[:8]:
            try:
                text = p.get_text()
                if size_str not in text and f"{w}-{a}" not in text: continue
                
                name_el = p.select_one('a, h2, h3, .product-name, .name')
                price_els = p.select('.price, [class*="price"]')
                if not name_el: continue
                
                full_name = name_el.get_text(strip=True)
                price = None
                orig_price = None
                
                if len(price_els) >= 2:
                    orig_price = extract_price(price_els[0].get_text())
                    price = extract_price(price_els[1].get_text())
                elif price_els:
                    price = extract_price(price_els[0].get_text())
                
                if not price: continue
                brand, model = extract_brand_model(full_name, size_str)
                
                link = name_el.get('href', url)
                if link.startswith('/'): link = 'https://www.myzdegree.com' + link

                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'original_price': orig_price,
                    'stock': 'in', 'tags': [],
                    'link': link, 'source': 'myzdegree.com'
                })
            except: continue

    except Exception as e:
        logger.error(f"myzdegree error: {e}")
    return results


# ════════════════════════════════════════
#  GENERIC SCRAPER for remaining sites
# ════════════════════════════════════════
def scrape_generic(site_name, domain, url, w, a, r):
    results = []
    try:
        soup, html = get_page(url)
        size_str = f"{w}/{a}"
        size_alt = f"{w}-{a}"
        
        if size_str not in html and size_alt not in html:
            return []

        # Try structured product selectors
        selectors = ['.product-item-info', 'li.item.product', '.product-card',
                     '.product-item', 'article', '.tyre-item', '[class*="product"]']
        products = []
        for sel in selectors:
            products = soup.select(sel)
            if len(products) > 1: break

        for p in products[:6]:
            try:
                text = p.get_text()
                if size_str not in text and size_alt not in text: continue
                
                name_el = p.select_one('a, h2, h3, .name, [class*="title"], [class*="name"]')
                price_el = p.select_one('.price, [class*="price"], .amount')
                if not name_el or not price_el: continue
                
                full_name = name_el.get_text(strip=True)
                price = extract_price(price_el.get_text())
                if not price: continue
                
                brand, model = extract_brand_model(full_name, size_str)
                link = name_el.get('href', url)
                if link.startswith('/'): link = f'https://{domain}' + link
                
                results.append({
                    'brand': brand, 'model': model,
                    'size': f"{w}/{a}R{r}",
                    'price': price, 'stock': 'in', 'tags': [],
                    'link': link, 'source': site_name
                })
            except: continue

        # Last resort: find known brands near prices
        if not results:
            brand_pattern = r'(Michelin|Continental|Bridgestone|Pirelli|Goodyear|Dunlop|Yokohama|Hankook|Falken|Toyo|Nexen|Kumho|Maxxis|Nitto|Cooper|BFGoodrich|Roadstone|Accelera|Zeetex|Linglong)'
            brands_found = re.findall(brand_pattern, html, re.IGNORECASE)
            prices_found = re.findall(r'AED\s*([\d,]+(?:\.\d{2})?)', html)
            prices_found = [p for p in prices_found if 50 < float(p.replace(',','')) < 8000]
            
            seen = set()
            for i, brand in enumerate(brands_found[:4]):
                if brand.lower() not in seen:
                    seen.add(brand.lower())
                    results.append({
                        'brand': brand, 'model': 'Available — click to view',
                        'size': f"{w}/{a}R{r}",
                        'price': f"AED {prices_found[i]}" if i < len(prices_found) else 'Call for price',
                        'stock': 'in', 'tags': ['Visit site for details'],
                        'link': url, 'source': site_name
                    })

    except Exception as e:
        logger.error(f"{site_name} error: {e}")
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
    return jsonify({'status': 'TireFind Scraper v2 running'})

@app.route('/ping')
def ping():
    return jsonify({'ok': True})

@app.route('/search')
def search():
    w = request.args.get('width', '').strip()
    a = request.args.get('aspect', '').strip()
    r = request.args.get('rim', '').strip()

    if not w or not a or not r:
        return jsonify({'ok': False, 'error': 'Missing parameters'}), 400

    logger.info(f"Search: {w}/{a}R{r}")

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
                    logger.info(f"{name}: {len(tires)} results")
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


if __name__ == '__main__':
    app.run(debug=False, host='0.0.0.0', port=5000)
