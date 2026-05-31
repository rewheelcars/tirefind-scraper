"""
TireFind UAE — Python Scraper Server
Scrapes all 9 UAE tire websites and returns results as JSON
Deploy this for FREE on Render.com
"""

from flask import Flask, jsonify, request
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import re
import concurrent.futures
import time
import logging

app = Flask(__name__)
CORS(app)  # Allow your website to call this server

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
    'Accept-Encoding': 'gzip, deflate, br',
    'Connection': 'keep-alive',
}

TIMEOUT = 12  # seconds per site


# ════════════════════════════════════════════════
#  SITE SCRAPERS
# ════════════════════════════════════════════════

def scrape_yallatyre(width, aspect, rim):
    """yallatyre.com — clean URL structure, data in page"""
    url = f"https://www.yallatyre.com/tyres/{width}-{aspect}-r{rim}.html"
    results = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        soup = BeautifulSoup(r.text, 'html.parser')

        products = soup.select('.product-item-info, .product-item, li.item.product')
        for p in products[:8]:
            try:
                # Name contains brand + model
                name_el = p.select_one('.product-item-link, .product-name a, a.product-item-link')
                price_el = p.select_one('.price, .special-price .price, [data-price-type="finalPrice"] .price')
                stock_el = p.select_one('.stock, .availability, .in-stock, .out-of-stock')

                if not name_el or not price_el:
                    continue

                full_name = name_el.get_text(strip=True)
                price_text = price_el.get_text(strip=True).replace('\xa0', ' ')
                price_num = re.search(r'[\d,]+\.?\d*', price_text.replace(',', ''))
                price = f"AED {price_num.group()}" if price_num else price_text

                # Parse brand from name (first word usually)
                parts = full_name.split()
                brand = parts[0] if parts else 'Unknown'
                model = ' '.join(parts[1:]) if len(parts) > 1 else full_name

                stock = 'in'
                if stock_el:
                    stock_text = stock_el.get_text(strip=True).lower()
                    if 'out' in stock_text: stock = 'out'
                    elif 'low' in stock_text or 'limited' in stock_text: stock = 'low'

                link_el = p.select_one('a.product-item-link, a[href*=".html"]')
                link = link_el['href'] if link_el else url

                results.append({
                    'brand': brand,
                    'model': model,
                    'size': f"{width}/{aspect}R{rim}",
                    'price': price,
                    'stock': stock,
                    'tags': [],
                    'link': link,
                    'source': 'yallatyre.com',
                })
            except Exception as e:
                logger.warning(f"yallatyre row error: {e}")
                continue
    except Exception as e:
        logger.error(f"yallatyre error: {e}")
    return results


def scrape_tyresonline(width, aspect, rim):
    """tyresonline.ae — clean URL, standard Magento structure"""
    url = f"https://www.tyresonline.ae/en/all-tyres/tyre-size/{width}-{aspect}-r{rim}.html"
    results = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        soup = BeautifulSoup(r.text, 'html.parser')

        products = soup.select('.product-item-info, li.item.product, .product-item')
        for p in products[:8]:
            try:
                name_el = p.select_one('.product-item-link, a.product-item-link')
                price_el = p.select_one('.price, [data-price-type="finalPrice"] .price, .special-price .price')
                orig_el  = p.select_one('.old-price .price, [data-price-type="oldPrice"] .price')
                stock_el = p.select_one('.stock, .availability')

                if not name_el or not price_el:
                    continue

                full_name = name_el.get_text(strip=True)
                price_text = price_el.get_text(strip=True).replace('\xa0', ' ')
                price_num = re.search(r'[\d,]+\.?\d*', price_text.replace(',', ''))
                price = f"AED {price_num.group()}" if price_num else price_text

                orig_price = None
                if orig_el:
                    orig_text = orig_el.get_text(strip=True)
                    orig_num = re.search(r'[\d,]+\.?\d*', orig_text.replace(',', ''))
                    if orig_num: orig_price = f"AED {orig_num.group()}"

                parts = full_name.split()
                brand = parts[0] if parts else 'Unknown'
                model = ' '.join(parts[1:]) if len(parts) > 1 else full_name

                stock = 'in'
                if stock_el:
                    st = stock_el.get_text(strip=True).lower()
                    if 'out' in st: stock = 'out'
                    elif 'low' in st or 'limited' in st: stock = 'low'

                link_el = p.select_one('a[href]')
                link = link_el['href'] if link_el else url

                results.append({
                    'brand': brand,
                    'model': model,
                    'size': f"{width}/{aspect}R{rim}",
                    'price': price,
                    'original_price': orig_price,
                    'stock': stock,
                    'tags': [],
                    'link': link,
                    'source': 'tyresonline.ae',
                })
            except Exception as e:
                logger.warning(f"tyresonline row error: {e}")
                continue
    except Exception as e:
        logger.error(f"tyresonline error: {e}")
    return results


def scrape_myzdegree(width, aspect, rim):
    """myzdegree.com — filter by width/height/rim params"""
    url = f"https://www.myzdegree.com/shop/tyres/car-tyres?width={width}&height={aspect}&rim={rim}"
    results = []
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        soup = BeautifulSoup(r.text, 'html.parser')

        products = soup.select('.product-item, .tyre-item, .product-card, article.product')
        if not products:
            # Try broader selectors
            products = soup.select('[class*="product"]')

        for p in products[:8]:
            try:
                name_el = p.select_one('h2, h3, .product-name, .product-title, a[href*="tyre"]')
                price_els = p.select('.price, .product-price, [class*="price"]')

                if not name_el:
                    continue

                full_name = name_el.get_text(strip=True)

                # Filter by size
                size_str = f"{width}/{aspect}"
                if size_str not in full_name and f"{width}-{aspect}" not in full_name:
                    continue

                price = 'Call for price'
                orig_price = None
                if len(price_els) >= 2:
                    p1 = re.search(r'[\d,]+\.?\d*', price_els[0].get_text().replace(',', ''))
                    p2 = re.search(r'[\d,]+\.?\d*', price_els[1].get_text().replace(',', ''))
                    if p1 and p2:
                        orig_price = f"AED {p1.group()}"
                        price = f"AED {p2.group()}"
                elif price_els:
                    pn = re.search(r'[\d,]+\.?\d*', price_els[0].get_text().replace(',', ''))
                    if pn: price = f"AED {pn.group()}"

                parts = full_name.split()
                brand = parts[0] if parts else 'Unknown'
                model = ' '.join(parts[1:]) if len(parts) > 1 else full_name

                stock_el = p.select_one('[class*="stock"], [class*="availability"]')
                stock = 'in'
                if stock_el:
                    st = stock_el.get_text(strip=True).lower()
                    if 'out' in st: stock = 'out'

                link_el = p.select_one('a[href]')
                link = link_el['href'] if link_el else url
                if link.startswith('/'): link = 'https://www.myzdegree.com' + link

                results.append({
                    'brand': brand,
                    'model': model,
                    'size': f"{width}/{aspect}R{rim}",
                    'price': price,
                    'original_price': orig_price,
                    'stock': stock,
                    'tags': [],
                    'link': link,
                    'source': 'myzdegree.com',
                })
            except Exception as e:
                logger.warning(f"myzdegree row error: {e}")
                continue
    except Exception as e:
        logger.error(f"myzdegree error: {e}")
    return results


def scrape_generic(site_name, base_url, width, aspect, rim):
    """Generic scraper for sites with standard e-commerce structure"""
    results = []
    try:
        r = requests.get(base_url, headers=HEADERS, timeout=TIMEOUT)
        soup = BeautifulSoup(r.text, 'html.parser')
        size_str = f"{width}/{aspect}"
        size_alt = f"{width}-{aspect}"
        rim_str  = str(rim)

        # Try multiple product container selectors
        selectors = [
            '.product-item-info', 'li.item.product', '.product-card',
            '.product-item', 'article.product', '.tyre-item',
            '[class*="product-item"]', '[class*="tyre"]'
        ]
        products = []
        for sel in selectors:
            products = soup.select(sel)
            if products: break

        # If no structured products found, try to extract from raw text
        if not products:
            text = soup.get_text()
            if size_str in text or size_alt in text:
                # Site has matching tires, extract prices
                prices = re.findall(r'AED\s*([\d,]+\.?\d*)', text)
                prices = [float(p.replace(',', '')) for p in prices if 50 < float(p.replace(',','')) < 5000]
                if prices:
                    results.append({
                        'brand': 'Various brands',
                        'model': f'Tires available — visit site',
                        'size': f"{width}/{aspect}R{rim}",
                        'price': f"AED {min(prices):.0f}",
                        'stock': 'in',
                        'tags': ['Check site for full list'],
                        'link': base_url,
                        'source': site_name,
                    })
            return results

        for p in products[:6]:
            try:
                text = p.get_text()
                if size_str not in text and size_alt not in text and rim_str not in text:
                    continue

                name_el = p.select_one('a, h2, h3, .product-name, .name, [class*="title"]')
                price_el = p.select_one('.price, [class*="price"], .amount')

                if not name_el: continue

                full_name = name_el.get_text(strip=True)
                price = 'Call for price'
                if price_el:
                    pn = re.search(r'[\d,]+\.?\d*', price_el.get_text().replace(',', ''))
                    if pn: price = f"AED {pn.group()}"

                parts = full_name.split()
                brand = parts[0] if parts else 'Unknown'
                model = ' '.join(parts[1:]) if len(parts) > 1 else full_name

                stock_el = p.select_one('[class*="stock"], [class*="availability"]')
                stock = 'in'
                if stock_el:
                    st = stock_el.get_text(strip=True).lower()
                    if 'out' in st: stock = 'out'
                    elif 'low' in st: stock = 'low'

                link_el = p.select_one('a[href]')
                link = link_el['href'] if link_el else base_url
                if link.startswith('/'): link = base_url.split('/')[0] + '//' + base_url.split('/')[2] + link

                results.append({
                    'brand': brand,
                    'model': model,
                    'size': f"{width}/{aspect}R{rim}",
                    'price': price,
                    'stock': stock,
                    'tags': [],
                    'link': link,
                    'source': site_name,
                })
            except Exception as e:
                logger.warning(f"{site_name} row error: {e}")
                continue
    except Exception as e:
        logger.error(f"{site_name} error: {e}")
    return results


# ── Individual scrapers using generic function
def scrape_tire_ae(w, a, r):
    url = f"https://tire.ae/catalogsearch/result/?q={w}%2F{a}R{r}"
    return scrape_generic('tire.ae', url, w, a, r)

def scrape_pitstop(w, a, r):
    url = f"https://www.pitstoparabia.com/en/tyres?width={w}&profile={a}&rim={r}"
    return scrape_generic('pitstoparabia.com', url, w, a, r)

def scrape_dubaityreshop(w, a, r):
    url = f"https://www.dubaityreshop.com/tyres/{w}-{a}-r{r}"
    return scrape_generic('dubaityreshop.com', url, w, a, r)

def scrape_proshop(w, a, r):
    url = f"https://proshop.ae/tyres?width={w}&ratio={a}&diameter={r}"
    return scrape_generic('proshop.ae', url, w, a, r)

def scrape_formulauae(w, a, r):
    url = f"https://www.formulauae.com/tyres?width={w}&profile={a}&rim={r}"
    return scrape_generic('formulauae.com', url, w, a, r)

def scrape_dialatire(w, a, r):
    url = f"https://www.dialatire.com/tyre-search?w={w}&p={a}&r={r}"
    return scrape_generic('dialatire.com', url, w, a, r)


# ════════════════════════════════════════════════
#  API ROUTES
# ════════════════════════════════════════════════

@app.route('/')
def home():
    return jsonify({'status': 'TireFind Scraper is running', 'version': '1.0'})

@app.route('/ping')
def ping():
    return jsonify({'ok': True, 'message': 'Scraper server online'})

@app.route('/search')
def search():
    width  = request.args.get('width', '').strip()
    aspect = request.args.get('aspect', '').strip()
    rim    = request.args.get('rim', '').strip()

    if not width or not aspect or not rim:
        return jsonify({'ok': False, 'error': 'Missing width, aspect or rim parameters'}), 400

    logger.info(f"Searching for {width}/{aspect}R{rim}")

    # All scraper functions
    scrapers = [
        ('yallatyre.com',      lambda: scrape_yallatyre(width, aspect, rim)),
        ('tyresonline.ae',     lambda: scrape_tyresonline(width, aspect, rim)),
        ('myzdegree.com',      lambda: scrape_myzdegree(width, aspect, rim)),
        ('tire.ae',            lambda: scrape_tire_ae(width, aspect, rim)),
        ('pitstoparabia.com',  lambda: scrape_pitstop(width, aspect, rim)),
        ('dubaityreshop.com',  lambda: scrape_dubaityreshop(width, aspect, rim)),
        ('proshop.ae',         lambda: scrape_proshop(width, aspect, rim)),
        ('formulauae.com',     lambda: scrape_formulauae(width, aspect, rim)),
        ('dialatire.com',      lambda: scrape_dialatire(width, aspect, rim)),
    ]

    all_results = []
    total = 0

    # Run all scrapers in parallel (much faster than sequential)
    with concurrent.futures.ThreadPoolExecutor(max_workers=9) as executor:
        futures = {executor.submit(fn): name for name, fn in scrapers}
        for future in concurrent.futures.as_completed(futures):
            name = futures[future]
            try:
                tires = future.result()
                if tires:
                    all_results.append({
                        'source': name,
                        'badge': 'live',
                        'tires': tires,
                        'count': len(tires),
                    })
                    total += len(tires)
                    logger.info(f"{name}: {len(tires)} results")
                else:
                    logger.info(f"{name}: 0 results")
            except Exception as e:
                logger.error(f"{name} future error: {e}")

    # Sort: sites with most results first
    all_results.sort(key=lambda x: x['count'], reverse=True)

    return jsonify({
        'ok': True,
        'size': f"{width}/{aspect}R{rim}",
        'total': total,
        'sources': len(all_results),
        'results': all_results,
    })


if __name__ == '__main__':
    app.run(debug=False, host='0.0.0.0', port=5000)
