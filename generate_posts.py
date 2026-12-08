#!/usr/bin/env python3
"""
Fetches the Substack RSS feed and builds the site from it.

- posts_registry.json is the persistent memory of all posts. Posts are never deleted.
- Posts are matched to the registry by their Substack URL, so retitling a post on
  Substack does not create a duplicate page.
- Every run rebuilds all article pages, the post lists on index.html and writing.html,
  sitemap.xml, robots.txt and llms.txt.

Optional per-post fields you can edit by hand in posts_registry.json:
  display_title     Title shown on this site, instead of the Substack title
                    (e.g. to fix ALL-CAPS titles).
  excerpt_override  Summary shown on this site, instead of the automatic one.
  old_slugs         Earlier web addresses of the post. A small redirect page is kept
                    at each one so old links keep working.

To add or edit a post by hand:
1. Edit posts_registry.json (title, slug, date, date_long, excerpt, url, substack_url)
2. Put/edit the HTML file in posts/
3. Commit and push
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
FEED_URL = "https://albertogonzalezsanchez.substack.com/feed"
SUBSTACK_HOME = "https://albertogonzalezsanchez.substack.com/"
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


TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title} | Alberto González Sánchez</title>
    <meta name="description" content="{description}">
    <meta name="author" content="Alberto González Sánchez">
    <meta name="keywords" content="Alberto González Sánchez, EIB, European Investment Bank, transport, {keywords}">
    <meta property="og:type" content="article">
    <meta property="og:site_name" content="Alberto González Sánchez">
    <meta property="og:locale" content="en_GB">
    <meta property="og:title" content="{title}">
    <meta property="og:description" content="{description}">
    <meta property="og:url" content="{page_url}">
    <meta property="og:image" content="{image}">
    <meta property="article:author" content="Alberto González Sánchez">
    <meta property="article:published_time" content="{date_iso}">
    <meta name="twitter:card" content="summary_large_image">
    <meta name="twitter:title" content="{title}">
    <meta name="twitter:description" content="{description}">
    <meta name="twitter:image" content="{image}">
    <link rel="canonical" href="{page_url}">
    <link rel="icon" type="image/jpeg" href="../picture_linkedin.jpg">
    <script type="application/ld+json">
{jsonld}
    </script>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Lora:ital,wght@0,400;0,500;0,600;0,700;1,400;1,500&family=Source+Sans+3:wght@400;500;600;700&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="../style.css">
    <style>
        .article-header {{ padding-top:20px; margin-bottom:32px; border-bottom:1px solid var(--border); padding-bottom:24px; }}
        .article-header h1 {{ font-size:1.8rem; font-weight:700; line-height:1.3; margin-bottom:8px; }}
        .article-date {{ font-family:'Source Sans 3',sans-serif; font-size:0.85rem; color:var(--text-light); }}
        .article-body {{ font-size:0.95rem; line-height:1.9; color:var(--text); }}
        .article-body p {{ margin-bottom:16px; }}
        .article-body h2,.article-body h3,.article-body h4 {{ font-family:'Lora',serif; margin-top:32px; margin-bottom:12px; }}
        .article-body h2 {{ font-size:1.3rem; }} .article-body h3 {{ font-size:1.15rem; }}
        .article-body img {{ max-width:100%; height:auto; border-radius:8px; margin:16px 0; }}
        .article-body blockquote {{ border-left:3px solid var(--accent); padding-left:16px; margin:16px 0; font-style:italic; color:var(--text-secondary); }}
        .article-body ul,.article-body ol {{ margin:12px 0; padding-left:24px; }}
        .article-body li {{ margin-bottom:6px; }}
        .article-body a {{ color:var(--accent); }}
        .article-footer {{ margin-top:48px; padding-top:24px; border-top:1px solid var(--border); font-family:'Source Sans 3',sans-serif; font-size:0.9rem; color:var(--text-secondary); }}
        .article-footer a {{ font-weight:600; }}
        .article-body .subscription-widget-wrap-editor,.article-body .subscription-widget,.article-body .button-wrapper,.article-body .captioned-button-wrap {{ display:none; }}
    </style>
    {analytics}
</head>
<body>
    <nav>
        <div class="nav-inner">
            <a href="../index.html" class="nav-name">Alberto González Sánchez</a>
            <ul class="nav-links">
                <li><a href="../index.html">Home</a></li>
                <li><a href="../about.html">About</a></li>
                <li><a href="../cv.html">CV</a></li>
                <li><a href="../speaking.html">Speaking</a></li>
                <li><a href="../writing.html" class="active">Writing</a></li>
                <li><a href="../contact.html">Contact</a></li>
            </ul>
        </div>
    </nav>
    <div class="container">
        <div class="page-content">
            <div class="article-header">
                <h1>{title}</h1>
                <p class="article-date">By <a href="../about.html">Alberto González Sánchez</a> · {date} · Originally published on <a href="{substack_url}" target="_blank" rel="noopener"><em>The mobility climate</em></a></p>
            </div>
            <div class="article-body">
                {content}
            </div>
            <div class="article-footer">
                <p>This article was originally published on <a href="{substack_url}" target="_blank" rel="noopener">The mobility climate</a> on Substack.</p>
                <p style="margin-top:12px;">
                    <a href="../writing.html">← All articles</a> ·
                    <a href="../index.html">Home</a>
                </p>
            </div>
        </div>
        <footer>
            All views expressed on this site and in my newsletter are personal and do not represent the positions of the European Investment Bank.
            <br>© {year} Alberto González Sánchez
        </footer>
    </div>
</body>
</html>"""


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
    <p>This article has moved to <a href="{target}">{target}</a>.</p>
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
    return (url or '').split('?')[0].rstrip('/').lower()


def clean_content(html_content):
    if not html_content:
        return ""
    html_content = re.sub(r'<div class="subscription-widget-wrap-editor".*?</div>\s*</div>\s*</div>', '', html_content, flags=re.DOTALL)
    html_content = re.sub(r'<p class="button-wrapper".*?</p>', '', html_content, flags=re.DOTALL)
    html_content = re.sub(r'<div class="captioned-button-wrap".*?</div>\s*</div>', '', html_content, flags=re.DOTALL)
    return html_content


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


def stored_body(slug):
    """Article body from an already generated page (used for posts no longer in the RSS feed)."""
    path = os.path.join(POSTS_DIR, f"{slug}.html")
    if not os.path.exists(path):
        return None
    with open(path, 'r', encoding='utf-8') as f:
        page = f.read()
    m = re.search(r'<div class="article-body">\s*(.*?)\s*</div>\s*<div class="article-footer">', page, re.DOTALL)
    return m.group(1) if m else None


# ---------------------------------------------------------------- registry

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

def article_jsonld(entry, page_url, description, image):
    data = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": display_title(entry),
        "description": description,
        "datePublished": entry.get('date', ''),
        "url": page_url,
        "mainEntityOfPage": page_url,
        "inLanguage": "en",
        "author": {
            "@type": "Person",
            "@id": f"{SITE}/#person",
            "name": "Alberto González Sánchez",
            "url": f"{SITE}/about.html",
        },
        "isPartOf": {
            "@type": "Periodical",
            "name": "The mobility climate",
            "url": SUBSTACK_HOME,
        },
    }
    if entry.get('substack_url'):
        data["sameAs"] = entry['substack_url']
    if image:
        data["image"] = image
    text = json.dumps(data, ensure_ascii=False, indent=4)
    return '\n'.join('    ' + line for line in text.splitlines()).replace('</', '<\\/')


def write_article_page(entry, content):
    slug = entry['slug']
    page_url = f"{SITE}/posts/{slug}.html"
    title = display_title(entry)
    description = display_excerpt(entry) or extract_description(content)
    image = entry.get('thumbnail') or f"{SITE}/picture_linkedin.jpg"
    year = (entry.get('date') or str(datetime.now().year))[:4]
    date_str = ''
    if entry.get('date'):
        date_str = datetime.strptime(entry['date'], '%Y-%m-%d').strftime('%B %d, %Y')
    page_html = TEMPLATE.format(
        title=attr(title), description=attr(description), keywords=attr(extract_keywords(title)),
        page_url=page_url, image=attr(image), date_iso=entry.get('date', ''),
        jsonld=article_jsonld(entry, page_url, description, image),
        analytics=analytics_snippet(f"/posts/{slug}.html"),
        date=date_str, year=year,
        substack_url=attr(entry.get('substack_url') or SUBSTACK_HOME), content=content,
    )
    with open(os.path.join(POSTS_DIR, f"{slug}.html"), 'w', encoding='utf-8') as f:
        f.write(page_html)


def write_redirects(entry):
    target = f"{SITE}/posts/{entry['slug']}.html"
    for old in entry.get('old_slugs', []):
        if old == entry['slug']:
            continue
        with open(os.path.join(POSTS_DIR, f"{old}.html"), 'w', encoding='utf-8') as f:
            f.write(REDIRECT_TEMPLATE.format(title=attr(display_title(entry)), target=target))


def build_card_html(entry):
    title = attr(display_title(entry))
    thumbnail = entry.get('thumbnail', '')
    img_html = f'<img src="{attr(thumbnail)}" alt="{title}" loading="lazy">' if thumbnail else '<div class="no-image">✦</div>'
    date_html = f'<span class="post-date">{entry["date_long"]}</span>' if entry.get('date_long') else ''
    excerpt = display_excerpt(entry)
    excerpt_html = f'<span class="post-excerpt">{attr(excerpt)}</span>' if excerpt else ''
    return f'''                    <li class="post-card">
                        <a href="{entry['url']}">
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
    for p in registry:
        urls.append((f"{SITE}/{p['url']}", p.get('date') or latest, 'monthly', '0.7'))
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
- [Speaking]({site}/speaking.html): talks and presentations since 2023
- [Writing]({site}/writing.html): all articles, newest first
- [Contact]({site}/contact.html)
- [The mobility climate on Substack]({substack}): newsletter, subscribe for new posts
- [LinkedIn](https://www.linkedin.com/in/albertogonzalezsanchez/)

## Articles
"""


def generate_llms_txt(registry, talks=()):
    lines = [LLMS_HEADER.format(site=SITE, substack=SUBSTACK_HOME).rstrip('\n'), '']
    for p in registry:
        excerpt = plain_text(display_excerpt(p))
        date = p.get('date_long', '')
        line = f"- [{display_title(p)}]({SITE}/{p['url']})"
        if date:
            line += f" ({date})"
        if excerpt:
            line += f": {excerpt}"
        lines.append(line)
    if talks:
        lines += ['', '## Speaking', '']
        for t in talks:
            lines.append(f"- {t.get('date_label', '')}: \"{t['talk']}\". {talk_meta(t)}.")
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
        item = [
            '                <li class="speaking-item">',
            f'                    <span class="speaking-date">{attr(t.get("date_label", ""))}</span>',
            f'                    <span class="speaking-talk">{attr(t["talk"])}</span>',
            f'                    <span class="speaking-meta">{attr(talk_meta(t))}</span>',
        ]
        if t.get('post'):
            item.append(f'                    <span class="speaking-post"><a href="{attr(t["post"])}">Read the write-up of the event →</a></span>')
        item.append('                </li>')
        out.extend(item)
    if year is not None:
        out.append('            </ul>')
    return '\n'.join(out)


def speaking_jsonld(talks):
    events = []
    for t in talks:
        ev = {
            "@type": "Event",
            "name": t.get('event', ''),
            "startDate": t.get('date', ''),
            "description": t['talk'],
            "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
            "organizer": {"@type": "Organization", "name": t.get('organiser', '')},
            "performer": {"@type": "Person", "@id": f"{SITE}/#person", "name": "Alberto González Sánchez"},
        }
        if t.get('location'):
            ev["location"] = {"@type": "Place", "name": t['location'],
                              "address": {"@type": "PostalAddress", "addressLocality": t['location']}}
        events.append(ev)
    data = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "Talks and presentations by Alberto González Sánchez",
        "url": f"{SITE}/speaking.html",
        "itemListElement": [{"@type": "ListItem", "position": i + 1, "item": e} for i, e in enumerate(events)],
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

# ---------------------------------------------------------------- main

def main():
    print("=" * 60)
    print("Substack Article Page Generator (with Registry)")
    print("=" * 60)

    registry = load_registry()
    print(f"Registry: {len(registry)} existing posts.")

    items = fetch_feed_items()
    feed_content = {}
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
        feed_content[entry['slug']] = clean_content(item['content'])
    print(f"{new_count} new, {len(registry)} total.")

    # Rebuild every article page: from the feed when available, otherwise from the stored page.
    for entry in registry:
        entry['url'] = f"posts/{entry['slug']}.html"
        content = feed_content.get(entry['slug'])
        if content is None:
            content = stored_body(entry['slug'])
            if content is None:
                for old in entry.get('old_slugs', []):
                    content = stored_body(old)
                    if content is not None:
                        break
        if content is None:
            print(f"  WARNING: no content found for {entry['slug']}, page not rebuilt")
            continue
        if not entry.get('thumbnail'):
            entry['thumbnail'] = extract_thumbnail(content)
        write_article_page(entry, content)
        write_redirects(entry)

    registry.sort(key=lambda p: p.get('date', ''), reverse=True)
    save_registry(registry)

    posts_index = [{'title': display_title(p), 'slug': p['slug'], 'date': p.get('date', ''), 'url': p['url']} for p in registry]
    with open('posts_index.js', 'w', encoding='utf-8') as f:
        f.write(f"const POSTS_INDEX = {json.dumps(posts_index, ensure_ascii=False, indent=2)};")

    inject_list('index.html', 'recent-posts', registry[:5], '                ')
    inject_list('writing.html', 'all-posts', registry, '            ')
    talks = load_speaking()
    generate_speaking(talks)
    generate_sitemap(registry)
    generate_llms_txt(registry, talks)

    print(f"\nDone! {len(registry)} total articles on site.")


if __name__ == '__main__':
    main()
