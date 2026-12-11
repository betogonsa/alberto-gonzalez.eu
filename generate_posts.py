#!/usr/bin/env python3
"""
Builds the site's post lists from the newsletter feed.

The full articles live on Substack at https://writing.alberto-gonzalez.eu.
This site keeps:
- posts_registry.json: the persistent memory of all posts (never deleted).
  Posts are matched by their Substack address, so retitling on Substack never
  creates a duplicate.
- A small forwarding page at every address a post has had on this site
  (posts/<slug>.html and any old_slugs), sending readers and search engines to
  the full article on writing.alberto-gonzalez.eu.
- The post cards on index.html and writing.html, sitemap.xml, robots.txt and
  llms.txt, all rebuilt on every run, plus the Speaking page from speaking.json.

Optional per-post fields you can edit by hand in posts_registry.json:
  display_title     Title shown on this site, instead of the Substack title.
  excerpt_override  Summary shown on this site, instead of the automatic one.
  old_slugs         Earlier addresses of the post on this site.
"""

import feedparser
import html as htmllib
import os
import re
import json
import unicodedata
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime

SITE = "https://alberto-gonzalez.eu"
NEWSLETTER = "https://writing.alberto-gonzalez.eu"
FEED_URL = f"{NEWSLETTER}/feed"
SUBSTACK_HOME = f"{NEWSLETTER}/"
POSTS_DIR = "posts"
REGISTRY_FILE = "posts_registry.json"

# Visitor counter (https://www.goatcounter.com, free, no cookies, no consent banner).
# Set to "" to switch the counter off everywhere.
GOATCOUNTER_CODE = "albertogonzalez"


def analytics_snippet(path):
    """Counter tag. The <noscript> pixel also counts visitors whose browser blocks JavaScript."""
    if not GOATCOUNTER_CODE:
        return ""
    base = f"https://{GOATCOUNTER_CODE}.goatcounter.com/count"
    p = urllib.parse.quote(path)
    return (f'<script data-goatcounter="{base}" async src="https://gc.zgo.at/count.js"></script>\n'
            f'    <noscript><img src="{base}?p={p}" alt="" style="position:absolute;width:1px;height:1px;opacity:0"></noscript>')


REDIRECT_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>{title} | Alberto González Sánchez</title>
    <link rel="canonical" href="{target}">
    <meta name="robots" content="noindex, follow">
    <meta http-equiv="refresh" content="0; url={target}">
</head>
<body>
    <p>This article is on <a href="{target}">{target}</a>.</p>
</body>
</html>"""


# ---------------------------------------------------------------- helpers

def slugify(title, max_len=80):
    """ASCII-only, lowercase, cut at a word boundary."""
    s = re.sub(r'[‐-―/]', '-', title)
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode('ascii')
    s = s.lower().strip()
    s = re.sub(r'[^\w\s-]', '', s)
    s = re.sub(r'[\s_]+', '-', s)
    s = re.sub(r'-+', '-', s).strip('-')
    if len(s) > max_len:
        s = s[:max_len]
        if '-' in s:
            s = s.rsplit('-', 1)[0]
    return s.strip('-')


def norm_url(url):
    """Compare Substack addresses by their path (/p/slug), whatever the domain."""
    path = urllib.parse.urlparse(url or '').path
    return path.rstrip('/').lower()


def plain_text(html_content):
    text = re.sub(r'<[^>]+>', ' ', html_content or '')
    return htmllib.unescape(re.sub(r'\s+', ' ', text)).strip()


def extract_description(html_content, max_length=160):
    text = plain_text(html_content)
    if len(text) > max_length:
        text = text[:max_length].rsplit(' ', 1)[0] + '...'
    return text


def extract_keywords(title):
    stop_words = {'the','a','an','and','or','but','in','on','at','to','for','of','with','by','is','it','its','are','was','were','be','been','being','have','has','had','do','does','did','will','would','could','should','may','might','can','this','that','these','those','i','my','me','we','our','you','your','not','no','how','what','where','when','why','which','who'}
    words = re.findall(r'\b\w+\b', title.lower())
    return ', '.join([w for w in words if w not in stop_words and len(w) > 2][:8])


def extract_thumbnail(html_content):
    if not html_content:
        return ''
    match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', html_content)
    if match:
        url = match.group(1)
        if 'width=1' in url or 'height=1' in url or 'favicon' in url.lower():
            return ''
        return url
    return ''


def attr(s):
    return htmllib.escape(s or '', quote=True)


def display_title(entry):
    return entry.get('display_title') or entry['title']


def display_excerpt(entry):
    return entry.get('excerpt_override') or entry.get('excerpt', '')


def load_registry():
    if os.path.exists(REGISTRY_FILE):
        with open(REGISTRY_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return []


def save_registry(registry):
    with open(REGISTRY_FILE, 'w', encoding='utf-8') as f:
        json.dump(registry, f, ensure_ascii=False, indent=2)
        f.write('\n')


def find_entry(registry, item):
    link = norm_url(item.get('link'))
    for p in registry:
        if link and norm_url(p.get('substack_url')) == link:
            return p
    slug = slugify(item['title'])
    for p in registry:
        if p['slug'] == slug or slug in p.get('old_slugs', []):
            return p
    return None


# ---------------------------------------------------------------- feed

def fetch_feed_items():
    headers = {
        'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.5',
    }

    req = urllib.request.Request(FEED_URL, headers=headers)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                feed_content = response.read()
            print(f"Fetched {len(feed_content)} bytes from RSS feed.")
            feed = feedparser.parse(feed_content)
            if feed.entries:
                items = []
                for entry in feed.entries:
                    content = ''
                    if 'content' in entry and entry.content:
                        content = entry.content[0].get('value', '')
                    elif 'summary' in entry:
                        content = entry.summary
                    pub_date = entry.get('published_parsed') or entry.get('updated_parsed')
                    date_iso, date_long, date_str, year = '', '', '', datetime.now().year
                    if pub_date:
                        d = datetime(pub_date.tm_year, pub_date.tm_mon, pub_date.tm_mday)
                        date_iso = d.strftime('%Y-%m-%d')
                        date_long = d.strftime('%B %Y')
                        date_str = d.strftime('%B %d, %Y')
                        year = d.year
                    items.append({
                        'title': entry.get('title', 'Untitled'), 'content': content,
                        'description': entry.get('summary', ''), 'link': entry.get('link', ''),
                        'date_iso': date_iso, 'date_long': date_long, 'date_str': date_str, 'year': year,
                    })
                return items
        except urllib.error.HTTPError as e:
            print(f"Attempt {attempt+1}: HTTP Error {e.code}: {e.reason}")
            if attempt < 2:
                import time; time.sleep(5)
        except Exception as e:
            print(f"Attempt {attempt+1}: Error: {e}")
            if attempt < 2:
                import time; time.sleep(5)

    print("Trying rss2json fallback...")
    try:
        fallback_url = f"https://api.rss2json.com/v1/api.json?rss_url={urllib.parse.quote(FEED_URL, safe='')}"
        req2 = urllib.request.Request(fallback_url, headers=headers)
        with urllib.request.urlopen(req2, timeout=30) as response:
            data = json.loads(response.read())
        if data.get('status') == 'ok' and data.get('items'):
            print(f"Fallback succeeded. Got {len(data['items'])} items.")
            items = []
            for item in data['items']:
                pub_date = item.get('pubDate', '')
                date_iso, date_long, date_str, year = '', '', '', datetime.now().year
                if pub_date:
                    try:
                        d = datetime.strptime(pub_date[:10], '%Y-%m-%d')
                        date_iso, date_long, date_str, year = pub_date[:10], d.strftime('%B %Y'), d.strftime('%B %d, %Y'), d.year
                    except ValueError:
                        pass
                items.append({
                    'title': item.get('title', 'Untitled'),
                    'content': item.get('content', item.get('description', '')),
                    'description': item.get('description', ''),
                    'link': item.get('link', ''),
                    'date_iso': date_iso, 'date_long': date_long, 'date_str': date_str, 'year': year,
                })
            return items
    except Exception as e:
        print(f"rss2json fallback error: {e}")
    return []


# ---------------------------------------------------------------- pages

def article_url(entry):
    """Where the full article lives: on Substack at writing.alberto-gonzalez.eu."""
    return entry.get('substack_url') or f"{SITE}/{entry['url']}"


def write_forwarding_pages(entry):
    """Every address the post has had on this site forwards to the full article."""
    target = attr(article_url(entry))
    for slug in [entry['slug']] + entry.get('old_slugs', []):
        with open(os.path.join(POSTS_DIR, f"{slug}.html"), 'w', encoding='utf-8') as f:
            f.write(REDIRECT_TEMPLATE.format(title=attr(display_title(entry)), target=target))


def build_card_html(entry):
    title = attr(display_title(entry))
    thumbnail = entry.get('thumbnail', '')
    img_html = f'<img src="{attr(thumbnail)}" alt="{title}" loading="lazy">' if thumbnail else '<div class="no-image">✦</div>'
    date_html = f'<span class="post-date">{entry["date_long"]}</span>' if entry.get('date_long') else ''
    excerpt = display_excerpt(entry)
    excerpt_html = f'<span class="post-excerpt">{attr(excerpt)}</span>' if excerpt else ''
    return f'''                    <li class="post-card">
                        <a href="{attr(article_url(entry))}">
                            <div class="post-card-image">{img_html}</div>
                            <div class="post-card-body">
                                <span class="post-title">{title}</span>
                                {date_html}
                                {excerpt_html}
                            </div>
                        </a>
                    </li>'''


def inject_list(filename, ul_id, entries, closing_indent):
    if not os.path.exists(filename):
        return
    with open(filename, 'r', encoding='utf-8') as f:
        content = f.read()
    cards = '\n'.join(build_card_html(e) for e in entries)
    pattern = rf'(<ul id="{ul_id}" class=")(?:recent-list|post-cards)(">).*?(</ul>)'
    # Replace the whole list body, so whitespace never accumulates between runs.
    content = re.sub(pattern, lambda m: f'{m.group(1)}post-cards{m.group(2)}\n{cards}\n{closing_indent}{m.group(3)}',
                     content, flags=re.DOTALL)
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"Injected {len(entries)} post cards into {filename}")


def generate_sitemap(registry):
    today = datetime.now().strftime('%Y-%m-%d')
    latest = registry[0].get('date') if registry else today
    urls = [
        (f'{SITE}/', latest, 'weekly', '1.0'),
        (f'{SITE}/about.html', latest, 'monthly', '0.9'),
        (f'{SITE}/cv.html', latest, 'monthly', '0.9'),
        (f'{SITE}/speaking.html', latest, 'monthly', '0.8'),
        (f'{SITE}/writing.html', latest, 'weekly', '0.8'),
        (f'{SITE}/contact.html', latest, 'yearly', '0.5'),
    ]
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod, freq, prio in urls:
        xml.append(f'  <url>\n    <loc>{loc}</loc>\n    <lastmod>{lastmod}</lastmod>\n    <changefreq>{freq}</changefreq>\n    <priority>{prio}</priority>\n  </url>')
    xml.append('</urlset>')
    with open('sitemap.xml', 'w', encoding='utf-8') as f:
        f.write('\n'.join(xml) + '\n')
    with open('robots.txt', 'w', encoding='utf-8') as f:
        f.write('# Search engines and AI crawlers are welcome.\n'
                'User-agent: *\nAllow: /\n\n'
                f'Sitemap: {SITE}/sitemap.xml\n')
    print(f"Generated sitemap.xml with {len(urls)} URLs")


LLMS_HEADER = """# Alberto González Sánchez

> Alberto González Sánchez is a Senior Transport Specialist at the European Investment Bank (EIB), based in Brussels. He works on transport financing at the intersection of EU policy and project advisory: he advises project promoters and public authorities on transport strategies and bankable projects that can draw on EU funds and EIB financing, and he coordinates the EIB's engagement with the EU institutions on transport policy. He writes the newsletter "The mobility climate" on transport, mobility and climate change from an EU perspective. His views are personal and do not represent the EIB.

## Areas of expertise

He is a multi-sector generalist rather than a specialist in a single transport mode. His strength is working across transport sectors and urban development: understanding how each one works, and turning EU policy and funding into well-prepared, bankable projects.

- Transport across modes, and urban development
- EU transport policy and financing (EIB, EU funds, Connecting Europe Facility, Cohesion Policy)
- Project preparation and advisory (EIB Advisory, JASPERS)
- Transport strategies and investment programmes
- Climate adaptation and climate proofing of infrastructure

## Background

Before joining the EIB he managed Connecting Europe Facility (CEF) transport grants at INEA, the European Commission's Innovation and Networks Executive Agency (now CINEA), and spent nearly a decade as a sustainable transport consultant in Spain, Peru, Mexico, Chile and Guatemala. He is a civil engineer from the Universidad Politécnica de Madrid, holds an executive certificate in sustainable urban mobility planning and attended an executive course on climate change at Harvard Kennedy School.

## Key pages

- [About Alberto González Sánchez]({site}/about.html): biography and areas of work
- [CV]({site}/cv.html): short CV with experience and education ([PDF]({site}/Alberto-Gonzalez-Sanchez-CV.pdf))
- [Speaking]({site}/speaking.html): talks and presentations
- [Writing]({site}/writing.html): all articles, newest first
- [Contact]({site}/contact.html)
- [The mobility climate]({substack}): his newsletter, where the full articles are published (subscribe for new posts)
- [LinkedIn](https://www.linkedin.com/in/albertogonzalezsanchez/)

## Articles
"""


def generate_llms_txt(registry, talks=()):
    lines = [LLMS_HEADER.format(site=SITE, substack=SUBSTACK_HOME).rstrip('\n'), '']
    for p in registry:
        excerpt = plain_text(display_excerpt(p))
        date = p.get('date_long', '')
        line = f"- [{display_title(p)}]({article_url(p)})"
        if date:
            line += f" ({date})"
        if excerpt:
            line += f": {excerpt}"
        lines.append(line)
    if EXTERNAL_PUBLICATIONS:
        lines += ['', '## Also published', '']
        for p in EXTERNAL_PUBLICATIONS:
            co = f" (co-authored with {' and '.join(p['coauthors'])})" if p.get('coauthors') else ''
            lines.append(f"- [{p['title']}]({p['url']}), {p['publisher']}, {p['date_label']}{co}: {p['summary']}")
    if MENTIONS:
        lines += ['', '## Independent sources that name him', '']
        for m in MENTIONS:
            lines.append(f"- [{m['source']}]({m['url']}): {m['about']}")
    if talks:
        lines += ['', '## Speaking', '']
        for t in talks:
            src = f" Source: {t['url']}" if t.get('url') else ''
            lines.append(f"- {t.get('date_label', '')}: \"{t['talk']}\". {talk_meta(t)}.{src}")
    with open('llms.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print(f"Generated llms.txt with {len(registry)} articles")



# ---------------------------------------------------------------- speaking

SPEAKING_FILE = "speaking.json"


def load_speaking():
    if not os.path.exists(SPEAKING_FILE):
        return []
    with open(SPEAKING_FILE, 'r', encoding='utf-8') as f:
        talks = json.load(f)
    return sorted(talks, key=lambda t: t.get('date', ''), reverse=True)


def talk_meta(t):
    parts = [t.get('event', ''), t.get('organiser', ''), t.get('location', '')]
    return ' · '.join(p for p in parts if p)


def speaking_list_html(talks):
    out, year = [], None
    for t in talks:
        y = (t.get('date') or '')[:4]
        if y != year:
            if year is not None:
                out.append('            </ul>')
            out.append(f'            <h2 class="speaking-year">{y}</h2>')
            out.append('            <ul class="speaking-list">')
            year = y
        event = attr(t.get('event', ''))
        if t.get('url'):
            event = f'<a href="{attr(t["url"])}" target="_blank" rel="noopener">{event}</a>'
        rest = ' · '.join(attr(p) for p in (t.get('organiser', ''), t.get('location', '')) if p)
        meta = event + (' · ' + rest if rest else '')
        item = [
            '                <li class="speaking-item">',
            f'                    <span class="speaking-date">{attr(t.get("date_label", ""))}</span>',
            f'                    <span class="speaking-talk">{attr(t["talk"])}</span>',
            f'                    <span class="speaking-meta">{meta}</span>',
        ]
        if t.get('post'):
            item.append(f'                    <span class="speaking-post"><a href="{attr(t["post"])}">Read the write-up of the event →</a></span>')
        item.append('                </li>')
        out.extend(item)
    if year is not None:
        out.append('            </ul>')
    return '\n'.join(out)


def speaking_jsonld(talks):
    """Talks with a known place (or online) are marked up as Events, which Google
    validates strictly (location is required). Talks without a known place are
    marked up as presentations (CreativeWork), so nothing invalid is published."""
    person = {"@type": "Person", "@id": f"{SITE}/#person", "name": "Alberto González Sánchez"}
    items = []
    for t in talks:
        organiser = {"@type": "Organization", "name": t['organiser']} if t.get('organiser') else None
        if t.get('location') or t.get('online'):
            ev = {
                "@type": "Event",
                "name": t.get('event', ''),
                "description": t['talk'],
                "startDate": t.get('date', ''),
                "eventStatus": "https://schema.org/EventScheduled",
                "image": f"{SITE}/picture_linkedin.jpg",
                "performer": person,
            }
            if len(t.get('date', '')) == 10:
                ev["endDate"] = t.get('end_date', t['date'])
            if t.get('online'):
                ev["eventAttendanceMode"] = "https://schema.org/OnlineEventAttendanceMode"
                ev["location"] = {"@type": "VirtualLocation", "url": t.get('url') or f"{SITE}/speaking.html"}
            else:
                ev["eventAttendanceMode"] = "https://schema.org/OfflineEventAttendanceMode"
                ev["location"] = {"@type": "Place", "name": t['location'],
                                  "address": {"@type": "PostalAddress", "addressLocality": t['location']}}
            if organiser:
                ev["organizer"] = organiser
            if t.get('url'):
                ev["url"] = t['url']
            items.append(ev)
        else:
            cw = {
                "@type": "CreativeWork",
                "name": t['talk'],
                "description": t.get('event', ''),
                "dateCreated": t.get('date', ''),
                "author": person,
            }
            if organiser:
                cw["sourceOrganization"] = organiser
            if t.get('url'):
                cw["url"] = t['url']
            items.append(cw)
    data = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Talks and presentations by Alberto González Sánchez",
        "url": f"{SITE}/speaking.html",
        "itemListElement": [{"@type": "ListItem", "position": i + 1, "item": e} for i, e in enumerate(items)],
    }
    text = json.dumps(data, ensure_ascii=False, indent=4).replace('</', '<\\/')
    body = '\n'.join('    ' + line for line in text.splitlines())
    return f'    <script type="application/ld+json">\n{body}\n    </script>'


def inject_between(filename, name, inner):
    """Replace whatever sits between <!-- name:start --> and <!-- name:end -->."""
    if not os.path.exists(filename):
        return
    with open(filename, 'r', encoding='utf-8') as f:
        content = f.read()
    pattern = rf'(<!-- {name}:start -->).*?(\s*<!-- {name}:end -->)'
    content = re.sub(pattern, lambda m: f'{m.group(1)}\n{inner}{m.group(2)}', content, flags=re.DOTALL)
    with open(filename, 'w', encoding='utf-8') as f:
        f.write(content)


def generate_speaking(talks):
    inject_between('speaking.html', 'speaking', speaking_list_html(talks))
    inject_between('speaking.html', 'speaking-jsonld', speaking_jsonld(talks))
    print(f"Injected {len(talks)} talks into speaking.html")


# ---------------------------------------------------------------- published elsewhere

# Pieces published outside the newsletter. Shown on writing.html ("Also published"),
# in llms.txt and in the structured data. Add new ones here.
EXTERNAL_PUBLICATIONS = [
    {
        "title": "Boosting transport solutions for women in Spain",
        "url": "https://www.eib.org/en/stories/transport-solutions-women",
        "publisher": "European Investment Bank",
        "date": "2022-03-08",
        "date_label": "March 2022",
        "coauthors": ["Maja Roginska", "Carmen Niethammer"],
        "summary": "Women are the main users of sustainable transport, yet their needs are often missing from transport plans. "
                   "The article sets out what planners can do about it, and how JASPERS supports Andalusia with a "
                   "gender-inclusive methodology for its metropolitan transport plans.",
    },
]


def elsewhere_html(pubs):
    if not pubs:
        return ''
    out = ['            <h2 class="elsewhere-title">Also published</h2>',
           '            <ul class="elsewhere-list">']
    for p in pubs:
        co = ''
        if p.get('coauthors'):
            co = ', with ' + ' and '.join(p['coauthors'])
        out += [
            '                <li class="elsewhere-item">',
            f'                    <a href="{attr(p["url"])}" target="_blank" rel="noopener" class="elsewhere-link">{attr(p["title"])}</a>',
            f'                    <span class="elsewhere-meta">{attr(p["publisher"])} · {attr(p["date_label"])}{attr(co)}</span>',
            f'                    <span class="elsewhere-summary">{attr(p["summary"])}</span>',
            '                </li>',
        ]
    out.append('            </ul>')
    return '\n'.join(out)


def elsewhere_jsonld(pubs):
    if not pubs:
        return ''
    items = []
    for p in pubs:
        authors = [{"@type": "Person", "@id": f"{SITE}/#person", "name": "Alberto González Sánchez", "url": SITE}]
        authors += [{"@type": "Person", "name": n} for n in p.get('coauthors', [])]
        items.append({
            "@type": "Article",
            "headline": p['title'],
            "url": p['url'],
            "datePublished": p['date'],
            "description": p['summary'],
            "inLanguage": "en",
            "author": authors,
            "publisher": {"@type": "Organization", "name": p['publisher']},
        })
    data = {"@context": "https://schema.org", "@graph": items}
    text = json.dumps(data, ensure_ascii=False, indent=4).replace('</', '<\\/')
    body = '\n'.join('    ' + line for line in text.splitlines())
    return f'    <script type="application/ld+json">\n{body}\n    </script>'


def generate_elsewhere():
    inject_between('writing.html', 'elsewhere', elsewhere_html(EXTERNAL_PUBLICATIONS))
    inject_between('writing.html', 'elsewhere-jsonld', elsewhere_jsonld(EXTERNAL_PUBLICATIONS))


# ---------------------------------------------------------------- independent mentions

# Pages on other organisations' websites that name Alberto González Sánchez.
# They go into llms.txt and into the structured data ("subjectOf") on the home
# and About pages, so search engines and AI tools can connect them to this site.
MENTIONS = [
    {"url": "https://transport.ec.europa.eu/news-events/main-events/connecting-europe-days-2026/programme/1-october-2026_en",
     "source": "European Commission", "date": "2026-10-01",
     "about": "Connecting Europe Days 2026 programme: speaker at the European Maritime Space corridor meeting"},
    {"url": "https://www.egtc-rhine-alpine.eu/rhine-alpine-news/rhine-alpine-news-21-10-2026/",
     "source": "EGTC Rhine-Alpine Corridor", "date": "2026-10-21",
     "about": "Report on 'From the Node Across Europe': invited respondent for the European Investment Bank"},
    {"url": "https://eurocities.idloom.events/UrbanNodesPlatform2/pages/speakers",
     "source": "Eurocities", "date": "2024-11-13",
     "about": "Urban Nodes Platform, Antwerp: speaker profile on EIB-JASPERS support to Spain's TEN-T urban nodes"},
    {"url": "https://www.interempresas.net/Mineria/556956-Tecniberia-aboga-incorporar-resiliencia-climatica-diseno-financiacion-proyectos.html",
     "source": "Interempresas", "date": "2024-03-21",
     "about": "Coverage of the TECNIBERIA conference on climate resilience of infrastructure, quoting him as EIB senior transport specialist"},
    {"url": "https://www.esade.edu/ecpol/wp-content/uploads/2023/11/AAFF_EcPol_Case_Study_BEI_ENG_v6.pdf",
     "source": "EsadeEcPol", "date": "2023-11-23",
     "about": "Report on social impacts in transport planning (Granada metropolitan plan): led the JASPERS-EIB contribution"},
    {"url": "https://www.eib.org/en/stories/transport-solutions-women",
     "source": "European Investment Bank", "date": "2022-03-08",
     "about": "Co-author of 'Boosting transport solutions for women in Spain'"},
    {"url": "https://www.transportes.gob.es/recursos_mfom/comodin/recursos/jasper.pdf",
     "source": "Spanish Ministry of Transport", "date": "2019-06",
     "about": "Presentation 'How JASPERS can help prepare projects and proposals'"},
]


def mentions_jsonld():
    data = {
        "@context": "https://schema.org",
        "@type": "Person",
        "@id": f"{SITE}/#person",
        "name": "Alberto González Sánchez",
        "subjectOf": [
            {"@type": "WebPage", "url": m["url"], "name": m["about"],
             "publisher": {"@type": "Organization", "name": m["source"]},
             "datePublished": m["date"]}
            for m in MENTIONS
        ],
    }
    text = json.dumps(data, ensure_ascii=False, indent=4).replace('</', '<\\/')
    body = '\n'.join('    ' + line for line in text.splitlines())
    return f'    <script type="application/ld+json">\n{body}\n    </script>'


def generate_mentions():
    for page in ('index.html', 'about.html'):
        inject_between(page, 'mentions-jsonld', mentions_jsonld())

# ---------------------------------------------------------------- main

def main():
    print("=" * 60)
    print("Site builder: post lists, forwarding pages, llms.txt, speaking")
    print("=" * 60)

    registry = load_registry()
    print(f"Registry: {len(registry)} existing posts.")

    items = fetch_feed_items()
    if not items:
        print("No items fetched. Using existing registry only.")
    os.makedirs(POSTS_DIR, exist_ok=True)

    new_count = 0
    for item in items:
        entry = find_entry(registry, item)
        if entry is None:
            slug = slugify(item['title'])
            entry = {
                'title': item['title'], 'slug': slug,
                'date': item.get('date_iso', ''), 'date_long': item.get('date_long', ''),
                'excerpt': extract_description(item.get('description', ''), max_length=150),
                'url': f"posts/{slug}.html", 'substack_url': item.get('link', ''),
                'thumbnail': extract_thumbnail(item.get('content', '')),
            }
            registry.append(entry)
            new_count += 1
            print(f"  NEW: {slug}")
        else:
            # Keep the registry in step with Substack (title, link), but never touch the slug.
            entry['title'] = item['title']
            if item.get('link'):
                entry['substack_url'] = item['link']
            if item.get('description'):
                entry['excerpt'] = extract_description(item['description'], max_length=150)
            if not entry.get('thumbnail'):
                entry['thumbnail'] = extract_thumbnail(item.get('content', ''))
    print(f"{new_count} new, {len(registry)} total.")

    for entry in registry:
        entry['url'] = f"posts/{entry['slug']}.html"
        write_forwarding_pages(entry)

    registry.sort(key=lambda p: p.get('date', ''), reverse=True)
    save_registry(registry)

    posts_index = [{'title': display_title(p), 'slug': p['slug'], 'date': p.get('date', ''), 'url': article_url(p)} for p in registry]
    with open('posts_index.js', 'w', encoding='utf-8') as f:
        f.write(f"const POSTS_INDEX = {json.dumps(posts_index, ensure_ascii=False, indent=2)};")

    inject_list('index.html', 'recent-posts', registry[:5], '                ')
    inject_list('writing.html', 'all-posts', registry, '            ')
    talks = load_speaking()
    generate_speaking(talks)
    generate_elsewhere()
    generate_mentions()
    generate_sitemap(registry)
    generate_llms_txt(registry, talks)

    print(f"\nDone! {len(registry)} total articles on site.")


if __name__ == '__main__':
    main()
