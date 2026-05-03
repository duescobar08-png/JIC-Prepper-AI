#!/usr/bin/env python3
"""
Kiwix + Ollama + Qdrant — Full Offline AI Assistant
====================================================
Features: Semantic search, file upload, color-coded compact video library with tags
100% free. 100% offline. Runs on your Mac.

HOW TO RUN:
  /opt/homebrew/bin/python3 ~/Downloads/kiwix_upload_app.py
  Then open: http://localhost:9090
"""

import re, json, io, os, hashlib, threading, webbrowser, requests
from http.server import HTTPServer, BaseHTTPRequestHandler
from bs4 import BeautifulSoup
from urllib.parse import parse_qs, urlparse, unquote

# ── Config ────────────────────────────────────────────────────────────────────
KIWIX_URL       = "http://localhost:8080"
OLLAMA_URL      = "http://localhost:11434"
QDRANT_URL      = "http://localhost:6333"
LLM_MODEL       = "llama3"
EMBED_MODEL     = "nomic-embed-text"
COLLECTION      = "kiwix_articles"
DOCS_COLLECTION = "my_documents"
CONTEXT_CHARS   = 6000
PORT            = 9090
UPLOAD_DIR      = os.path.expanduser("~/KiwixUploads")
VIDEO_DIR       = os.path.expanduser("~/Kiwix/prepper vids")

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(VIDEO_DIR, exist_ok=True)

# ── Folder color mapping (dark theme accents) ─────────────────────────────────
FOLDER_COLORS = {
    "first aid": {"accent": "#f85149", "dim": "rgba(248,81,73,0.12)", "border": "rgba(248,81,73,0.25)"},
    "remedies":  {"accent": "#f85149", "dim": "rgba(248,81,73,0.12)", "border": "rgba(248,81,73,0.25)"},
    "fema":      {"accent": "#58a6ff", "dim": "rgba(88,166,255,0.12)", "border": "rgba(88,166,255,0.25)"},
    "fire":      {"accent": "#f0883e", "dim": "rgba(240,136,62,0.12)", "border": "rgba(240,136,62,0.25)"},
    "food":      {"accent": "#e3b341", "dim": "rgba(227,179,65,0.12)", "border": "rgba(227,179,65,0.25)"},
    "gardening": {"accent": "#3fb950", "dim": "rgba(63,185,80,0.12)",  "border": "rgba(63,185,80,0.25)"},
    "home":      {"accent": "#3fb950", "dim": "rgba(63,185,80,0.12)",  "border": "rgba(63,185,80,0.25)"},
    "hacks":     {"accent": "#bc8cff", "dim": "rgba(188,140,255,0.12)","border": "rgba(188,140,255,0.25)"},
    "knots":     {"accent": "#39d353", "dim": "rgba(57,211,83,0.12)",  "border": "rgba(57,211,83,0.25)"},
    "skills":    {"accent": "#39d353", "dim": "rgba(57,211,83,0.12)",  "border": "rgba(57,211,83,0.25)"},
    "kitty":     {"accent": "#d4537e", "dim": "rgba(212,83,126,0.12)", "border": "rgba(212,83,126,0.25)"},
    "artsy":     {"accent": "#d4537e", "dim": "rgba(212,83,126,0.12)", "border": "rgba(212,83,126,0.25)"},
    "art":       {"accent": "#d4537e", "dim": "rgba(212,83,126,0.12)", "border": "rgba(212,83,126,0.25)"},
}
DEFAULT_COLOR = {"accent": "#7d8590", "dim": "rgba(125,133,144,0.1)", "border": "rgba(125,133,144,0.2)"}

def get_folder_color(folder_name):
    name_lower = folder_name.lower()
    for key, colors in FOLDER_COLORS.items():
        if key in name_lower:
            return colors
    return DEFAULT_COLOR

def get_folder_icon(name):
    n = name.lower()
    if "first aid" in n or "remedies" in n: return "🏥"
    if "fema" in n: return "🚨"
    if "fire" in n: return "🔥"
    if "recipe" in n or "cook" in n: return "👨‍🍳"
    if "food" in n: return "📥"
    if "bug" in n or "repel" in n or "insect" in n or "pest" in n: return "🪲"
    if "garden" in n: return "🥕"
    if "home" in n: return "🛠️"
    if "hack" in n: return "💡"
    if "knot" in n or "skill" in n: return "🪢"
    if "kitty" in n or "cat" in n or "pet" in n: return "😻"
    if "kitchen" in n: return "🥄"
    if "art" in n: return "🎨"
    return "📁"

def extract_tags_from_filename(filename):
    """Extract meaningful tags from filename."""
    name = os.path.splitext(filename)[0]
    # Remove common suffixes like -01, _01, -01nt etc
    name = re.sub(r'[-_]\d+[a-z]*$', '', name, flags=re.IGNORECASE)
    # Split on common separators
    parts = re.split(r'[-_\s]+', name)
    # Filter out very short parts and numbers
    tags = [p.strip() for p in parts if len(p.strip()) > 2 and not p.strip().isdigit()]
    return tags[:4]  # Max 4 tags per video

# ── File reading ──────────────────────────────────────────────────────────────

def read_pdf(b):
    try:
        import fitz
        doc = fitz.open(stream=b, filetype="pdf")
        return "".join(p.get_text() for p in doc).strip()
    except Exception as e:
        return f"[PDF error: {e}]"

def read_docx(b):
    try:
        from docx import Document
        doc = Document(io.BytesIO(b))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    except Exception as e:
        return f"[Word error: {e}]"

def read_text(b):
    return b.decode("utf-8", errors="ignore").strip()

def extract_text(filename, b):
    ext = filename.lower().split(".")[-1]
    if ext == "pdf": return read_pdf(b)
    if ext in ("docx", "doc"): return read_docx(b)
    return read_text(b)

# ── Qdrant ────────────────────────────────────────────────────────────────────

def get_embedding(text):
    try:
        r = requests.post(f"{OLLAMA_URL}/api/embeddings",
            json={"model": EMBED_MODEL, "prompt": text[:2000]}, timeout=30)
        return r.json().get("embedding", [])
    except:
        return []

def ensure_collection(name):
    try:
        r = requests.get(f"{QDRANT_URL}/collections/{name}", timeout=5)
        if r.status_code == 200: return True
        test = get_embedding("test")
        if not test: return False
        requests.put(f"{QDRANT_URL}/collections/{name}",
            json={"vectors": {"size": len(test), "distance": "Cosine"}}, timeout=10)
        return True
    except:
        return False

def store_in_qdrant(url, title, text, collection=None, source_type="kiwix"):
    if not collection: collection = COLLECTION
    try:
        emb = get_embedding(text[:2000])
        if not emb: return False
        pid = abs(int(hashlib.md5(url.encode()).hexdigest()[:8], 16))
        requests.put(f"{QDRANT_URL}/collections/{collection}/points",
            json={"points": [{"id": pid, "vector": emb,
                "payload": {"url": url, "title": title,
                    "text": text[:1000], "source_type": source_type}}]}, timeout=15)
        return True
    except:
        return False

def semantic_search(query, limit=5):
    try:
        emb = get_embedding(query)
        if not emb: return []
        results, seen = [], set()
        for col in [COLLECTION, DOCS_COLLECTION]:
            try:
                r = requests.post(f"{QDRANT_URL}/collections/{col}/points/search",
                    json={"vector": emb, "limit": limit, "with_payload": True}, timeout=15)
                if r.status_code != 200: continue
                for hit in r.json().get("result", []):
                    p = hit.get("payload", {})
                    score = hit.get("score", 0)
                    url = p.get("url", "")
                    if score > 0.3 and url not in seen:
                        seen.add(url)
                        results.append({"title": p.get("title","Unknown"), "url": url,
                            "score": round(score,3), "snippet": p.get("text","")[:200],
                            "source_type": p.get("source_type","kiwix")})
            except:
                continue
        return sorted(results, key=lambda x: x["score"], reverse=True)[:limit]
    except:
        return []

def get_indexed_counts():
    counts = {"kiwix": 0, "docs": 0}
    for col, key in [(COLLECTION,"kiwix"), (DOCS_COLLECTION,"docs")]:
        try:
            r = requests.get(f"{QDRANT_URL}/collections/{col}", timeout=5)
            if r.status_code == 200:
                counts[key] = r.json().get("result",{}).get("points_count",0)
        except:
            pass
    return counts

# ── Files & Videos ────────────────────────────────────────────────────────────

DOC_EXTS = ('.pdf', '.docx', '.doc', '.txt', '.md', '.rtf', '.odt', '.csv')

def get_doc_icon(filename):
    ext = filename.lower().split(".")[-1]
    icons = {"pdf":"📕","docx":"📘","doc":"📘","txt":"📄",
             "md":"📝","rtf":"📄","odt":"📄","csv":"📊"}
    return icons.get(ext, "📄")

def get_doc_library():
    """Get organized document library with subfolders."""
    library = []
    try:
        # Root level docs
        root_docs = []
        for f in sorted(os.listdir(UPLOAD_DIR)):
            full_path = os.path.join(UPLOAD_DIR, f)
            if os.path.isfile(full_path) and not f.startswith(".") and f.lower().endswith(DOC_EXTS):
                size = os.path.getsize(full_path)
                size_str = f"{size//1024}KB" if size > 1024 else f"{size}B"
                root_docs.append({"name": f, "size": size_str, "folder": "",
                    "icon": get_doc_icon(f), "tags": extract_tags_from_filename(f)})
        if root_docs:
            library.append({"folder": "General", "path": "",
                "icon": "📁", "colors": DEFAULT_COLOR,
                "docs": root_docs, "count": len(root_docs)})

        # Subfolders
        for item in sorted(os.listdir(UPLOAD_DIR)):
            full_path = os.path.join(UPLOAD_DIR, item)
            if os.path.isdir(full_path) and not item.startswith("."):
                docs = []
                for f in sorted(os.listdir(full_path)):
                    fp = os.path.join(full_path, f)
                    if os.path.isfile(fp) and not f.startswith(".") and f.lower().endswith(DOC_EXTS):
                        size = os.path.getsize(fp)
                        size_str = f"{size//1024}KB" if size > 1024 else f"{size}B"
                        docs.append({"name": f, "size": size_str, "folder": item,
                            "icon": get_doc_icon(f), "tags": extract_tags_from_filename(f)})
                library.append({"folder": item, "path": item,
                    "icon": get_folder_icon(item),
                    "colors": get_folder_color(item),
                    "docs": docs, "count": len(docs)})
    except:
        pass
    return library

def get_uploaded_docs():
    """Flat list of all docs for backward compatibility."""
    try:
        docs = []
        for f in os.listdir(UPLOAD_DIR):
            if f.startswith("."): continue
            full_path = os.path.join(UPLOAD_DIR, f)
            if os.path.isfile(full_path):
                size = os.path.getsize(full_path)
                docs.append({"name": f, "size": f"{size//1024}KB" if size>1024 else f"{size}B"})
        return sorted(docs, key=lambda x: x["name"])
    except:
        return []

IMG_EXTS = ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.heic')
VID_EXTS = ('.mov', '.mp4', '.m4v', '.avi', '.mkv')

def get_folder_images(folder_path):
    """Get images from a folder."""
    images = []
    try:
        for f in sorted(os.listdir(folder_path)):
            if f.lower().endswith(IMG_EXTS) and not f.startswith("."):
                images.append({"name": f, "tags": extract_tags_from_filename(f)})
    except:
        pass
    return images

def get_video_library():
    library = []
    try:
        # Root-level videos
        root_videos = []
        root_images = []
        for f in sorted(os.listdir(VIDEO_DIR)):
            full_path = os.path.join(VIDEO_DIR, f)
            if os.path.isfile(full_path) and not f.startswith("."):
                if f.lower().endswith(VID_EXTS):
                    size = os.path.getsize(full_path)
                    size_str = f"{size//(1024*1024)}MB" if size > 1024*1024 else f"{size//1024}KB"
                    root_videos.append({"name": f, "size": size_str, "folder": "", "tags": extract_tags_from_filename(f)})
                elif f.lower().endswith(IMG_EXTS):
                    root_images.append({"name": f, "tags": extract_tags_from_filename(f)})
        if root_videos or root_images:
            library.append({
                "folder": "General", "path": "", "icon": "📹",
                "colors": DEFAULT_COLOR, "videos": root_videos,
                "images": root_images, "count": len(root_videos)
            })

        # Subfolders
        for item in sorted(os.listdir(VIDEO_DIR)):
            full_path = os.path.join(VIDEO_DIR, item)
            if os.path.isdir(full_path) and not item.startswith("."):
                videos = []
                for f in sorted(os.listdir(full_path)):
                    if f.lower().endswith(VID_EXTS) and not f.startswith("."):
                        fp = os.path.join(full_path, f)
                        size = os.path.getsize(fp)
                        size_str = f"{size//(1024*1024)}MB" if size > 1024*1024 else f"{size//1024}KB"
                        videos.append({"name": f, "size": size_str, "folder": item, "tags": extract_tags_from_filename(f)})
                images = get_folder_images(full_path)
                library.append({
                    "folder": item, "path": item,
                    "icon": get_folder_icon(item),
                    "colors": get_folder_color(item),
                    "videos": videos, "images": images,
                    "count": len(videos)
                })
    except:
        pass
    return library

# ── Kiwix ─────────────────────────────────────────────────────────────────────

def extract_keywords(query):
    """Extract short keywords from a longer question."""
    # Remove common question words
    stopwords = {'how', 'do', 'i', 'what', 'is', 'are', 'the', 'a', 'an', 'to', 'can', 
                 'should', 'would', 'could', 'will', 'does', 'did', 'was', 'were', 'be',
                 'for', 'in', 'on', 'at', 'by', 'of', 'and', 'or', 'my', 'me', 'you',
                 'it', 'this', 'that', 'with', 'without', 'about', 'make', 'get', 'have'}
    words = re.findall(r'[a-zA-Z]+', query.lower())
    keywords = [w for w in words if w not in stopwords and len(w) > 2]
    # Return top 3 keywords joined
    return ' '.join(keywords[:3]) if keywords else query

def get_kiwix_books():
    """Get list of available book names from kiwix-serve using grep-style parsing."""
    try:
        r = requests.get(f"{KIWIX_URL}/catalog/v2/entries", timeout=5)
        if r.status_code != 200:
            return []
        
        # Use regex to find name tags - simpler than XML parsing
        names = re.findall(r'<name>([^<]+)</name>', r.text)
        
        # Filter to only book identifiers (contain underscore, not publisher names)
        # Publishers are: Stack Exchange, TED, openZIM, gutenberg.org etc
        book_names = []
        skip_words = {'stack exchange', 'ted', 'openzim', 'gutenberg.org', 
                      'energypedia', 'wikipedia', 'kiwix', 'wikimedia'}
        
        for name in names:
            name = name.strip()
            # Book names have underscores and look like: wikipedia_en_all
            if '_' in name and name.lower() not in skip_words:
                book_names.append(name)
        
        print(f"  Found {len(book_names)} books in Kiwix library")
        return book_names
    except Exception as e:
        print(f"  Book list error: {e}")
        return []

_kiwix_books_cache = None

def get_kiwix_books_cached():
    global _kiwix_books_cache
    if _kiwix_books_cache is None:
        _kiwix_books_cache = get_kiwix_books()
    return _kiwix_books_cache

def search_kiwix(query):
    # Extract keywords for better matching
    search_term = extract_keywords(query) if len(query.split()) > 3 else query
    results = []
    seen = set()

    # Get available books to search across
    books = get_kiwix_books()

    for term in [search_term, query.split()[0] if query.split() else query]:
        if not term.strip(): continue
        
        # Search each book individually to avoid multi-language error
        books = get_kiwix_books_cached()
        searched = False
        
        if books:
            for book in books[:8]:  # Search up to 8 books
                try:
                    r = requests.get(f"{KIWIX_URL}/search",
                        params={"pattern": term, "books": book}, timeout=8)
                    if r.status_code != 200 or "Invalid request" in r.text:
                        continue
                    soup = BeautifulSoup(r.text, "html.parser")
                    for sel in ["li a","article a","h3 a","h2 a","a[href]"]:
                        for a in soup.select(sel):
                            href = a.get("href","")
                            title = a.get_text(strip=True)
                            if href and title and len(title)>2 and not href.startswith("#") and "search" not in href:
                                url = href if href.startswith("http") else f"{KIWIX_URL}{href}"
                                if url not in seen:
                                    seen.add(url)
                                    results.append({"title":title,"url":url,"score":None,"source_type":"kiwix"})
                        if len(results) >= 6: break
                    searched = True
                    if len(results) >= 6: break
                except:
                    continue
        
        # Fallback if book search didn't work
        if not results:
            try:
                r = requests.get(f"{KIWIX_URL}/search",
                    params={"pattern": term, "lang": "eng"}, timeout=10)
                if r.status_code == 200 and "Invalid request" not in r.text:
                    soup = BeautifulSoup(r.text, "html.parser")
                    for sel in ["li a","article a","h3 a","h2 a","a[href]"]:
                        for a in soup.select(sel):
                            href = a.get("href","")
                            title = a.get_text(strip=True)
                            if href and title and len(title)>2 and not href.startswith("#") and "search" not in href:
                                url = href if href.startswith("http") else f"{KIWIX_URL}{href}"
                                if url not in seen:
                                    seen.add(url)
                                    results.append({"title":title,"url":url,"score":None,"source_type":"kiwix"})
                        if results: break
            except:
                pass
        
        if results: break

    # Remove duplicates by both URL and title
    seen_urls = set()
    seen_titles = set()
    unique = []
    for r in results:
        title_key = r["title"].lower().strip()
        if r["url"] not in seen_urls and title_key not in seen_titles:
            seen_urls.add(r["url"])
            seen_titles.add(title_key)
            unique.append(r)
    return unique[:6]

def fetch_article(url):
    if url.startswith("local://"):
        # Handle both local://filename and local://folder/filename
        filepath = url.replace("local://","")
        path = os.path.join(UPLOAD_DIR, filepath)
        filename = os.path.basename(filepath)
        try:
            with open(path,"rb") as f:
                return extract_text(filename, f.read())[:CONTEXT_CHARS]
        except:
            return ""
    try:
        r = requests.get(url, timeout=10)
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script","style","nav","footer","header","aside",".toc","#toc"]):
            tag.decompose()
        content = (soup.find("main") or soup.find(id="content") or
                   soup.find(id="mw-content-text") or soup.find("article") or soup.find("body"))
        text = content.get_text(separator="\n", strip=True) if content else ""
        return re.sub(r"\n{3,}","\n\n",text)[:CONTEXT_CHARS]
    except:
        return ""

def index_and_search(query):
    # Always search Kiwix directly first - this is the primary source
    keyword = search_kiwix(query)
    
    # Also search semantic index for additional results
    semantic = semantic_search(query)
    
    # Index new Kiwix results in background for future semantic searches
    if keyword:
        def bg():
            ensure_collection(COLLECTION)
            for r in keyword[:3]:
                t = fetch_article(r["url"])
                if t: store_in_qdrant(r["url"],r["title"],t,COLLECTION,"kiwix")
        threading.Thread(target=bg, daemon=True).start()
    
    # Merge with dedup by title AND url
    seen_urls, seen_titles, merged = set(), set(), []
    
    for r in keyword:
        t = r["title"].lower().strip()
        if r["url"] not in seen_urls and t not in seen_titles:
            seen_urls.add(r["url"]); seen_titles.add(t)
            r["source"] = "keyword"; merged.append(r)
    
    for r in semantic:
        t = r["title"].lower().strip()
        if r["url"] not in seen_urls and t not in seen_titles:
            seen_urls.add(r["url"]); seen_titles.add(t)
            r["source"] = "semantic"; merged.append(r)
    
    counts = get_indexed_counts()
    return {"results": merged[:6], "semantic_count": len(semantic),
            "keyword_count": len(keyword), "indexed_kiwix": counts["kiwix"],
            "indexed_docs": counts["docs"]}

def ask_ollama_stream(question, context, source_title):
    prompt = f"""You are a helpful assistant. Answer using the provided reference. Be accurate and concise.

Reference: "{source_title}"
--- CONTENT ---
{context}
--- END ---

Question: {question}
Answer:"""
    try:
        r = requests.post(f"{OLLAMA_URL}/api/generate",
            json={"model":LLM_MODEL,"prompt":prompt,"stream":True},
            stream=True, timeout=120)
        for line in r.iter_lines():
            if line:
                chunk = json.loads(line)
                if chunk.get("response"): yield chunk["response"]
                if chunk.get("done"): break
    except Exception as e:
        yield f"\n[Error: {e}]"


def ask_ollama_free(question):
    """Ask Ollama directly from its own knowledge, no Kiwix context."""
    prompt = f"""You are a knowledgeable assistant. Answer the following question as thoroughly and accurately as possible using your own knowledge. Be clear, well-organized, and helpful.

Question: {question}

Answer:"""
    try:
        r = requests.post(f"{OLLAMA_URL}/api/generate",
            json={"model":LLM_MODEL,"prompt":prompt,"stream":True},
            stream=True, timeout=120)
        for line in r.iter_lines():
            if line:
                chunk = json.loads(line)
                if chunk.get("response"): yield chunk["response"]
                if chunk.get("done"): break
    except Exception as e:
        yield f"\n[Error: {e}]"

# ── HTML ──────────────────────────────────────────────────────────────────────

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Kiwix AI</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600&family=JetBrains+Mono:wght@300;400;500&display=swap');
:root{
  --bg:#0d1117;--surface:#161b22;--card:#1c2128;--border:#30363d;
  --text:#e6edf3;--muted:#7d8590;--muted2:#4d5566;
  --green:#3fb950;--blue:#58a6ff;--purple:#bc8cff;
  --orange:#f0883e;--red:#f85149;--yellow:#e3b341;
}
*{box-sizing:border-box;margin:0;padding:0;}
body{background:var(--bg);color:var(--text);font-family:'Outfit',sans-serif;min-height:100vh;display:flex;flex-direction:column;}
.topbar{background:var(--surface);border-bottom:1px solid var(--border);padding:10px 20px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;position:sticky;top:0;z-index:100;}
.logo{font-size:15px;font-weight:600;letter-spacing:-0.3px;}
.logo .k{color:var(--green);}.logo .o{color:var(--purple);}.logo .q{color:var(--blue);}
.pills{display:flex;gap:5px;}
.pill{display:flex;align-items:center;gap:4px;background:var(--card);border:1px solid var(--border);border-radius:100px;padding:3px 9px;font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);}
.dot{width:5px;height:5px;border-radius:50%;}
.dot-g{background:var(--green);box-shadow:0 0 3px var(--green);}
.dot-p{background:var(--purple);box-shadow:0 0 3px var(--purple);}
.dot-b{background:var(--blue);box-shadow:0 0 3px var(--blue);}
.counts{margin-left:auto;display:flex;gap:8px;font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);}
.tabs{display:flex;border-bottom:1px solid var(--border);background:var(--surface);padding:0 20px;}
.tab{padding:10px 16px;font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--muted);cursor:pointer;border-bottom:2px solid transparent;transition:all 0.2s;background:none;border-top:none;border-left:none;border-right:none;}
.tab:hover{color:var(--text);}.tab.active{color:var(--purple);border-bottom-color:var(--purple);}
.container{max-width:900px;margin:0 auto;padding:20px;flex:1;width:100%;}.container-wide{max-width:100%;margin:0;padding:20px;flex:1;width:100%;}
.panel{display:none;}.panel.active{display:block;}

/* Search */
.search-box{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:18px;margin-bottom:18px;}
.mode-row{display:flex;gap:6px;margin-bottom:12px;}
.mode-btn{background:var(--card);border:1px solid var(--border);border-radius:6px;padding:4px 11px;font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);cursor:pointer;transition:all 0.2s;}
.mode-btn.active{border-color:var(--purple);color:var(--purple);background:rgba(188,140,255,0.08);}
.search-input{width:100%;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:11px 14px;color:var(--text);font-family:'Outfit',sans-serif;font-size:14px;outline:none;transition:border-color 0.2s;margin-bottom:10px;}
.search-input:focus{border-color:var(--purple);}
.search-input::placeholder{color:var(--muted);}
.row{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;}
.hint{font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);}
.btn{background:linear-gradient(135deg,var(--purple),var(--blue));border:none;border-radius:7px;padding:9px 20px;color:#fff;font-family:'Outfit',sans-serif;font-weight:600;font-size:13px;cursor:pointer;transition:opacity 0.2s,transform 0.1s;}
.btn:hover{opacity:0.9;transform:translateY(-1px);}.btn:disabled{opacity:0.4;cursor:not-allowed;transform:none;}
.btn-green{background:linear-gradient(135deg,var(--green),#2ea043);}.btn-sm{padding:5px 12px;font-size:11px;border-radius:5px;}

/* Results */
.results{display:flex;flex-direction:column;gap:12px;}
.card{background:var(--surface);border:1px solid var(--border);border-radius:10px;overflow:hidden;animation:fadeUp 0.3s ease;}
@keyframes fadeUp{from{opacity:0;transform:translateY(6px);}to{opacity:1;transform:translateY(0);}}
.card-head{padding:8px 13px;background:var(--card);border-bottom:1px solid var(--border);display:flex;align-items:center;gap:7px;flex-wrap:wrap;}
.badge{font-family:'JetBrains Mono',monospace;font-size:9px;letter-spacing:0.06em;text-transform:uppercase;padding:2px 6px;border-radius:3px;font-weight:500;}
.badge-s{background:rgba(188,140,255,0.15);color:var(--purple);}
.badge-k{background:rgba(88,166,255,0.15);color:var(--blue);}
.badge-o{background:rgba(63,185,80,0.15);color:var(--green);}
.badge-sc{background:rgba(227,179,65,0.15);color:var(--yellow);}
.badge-d{background:rgba(240,136,62,0.15);color:var(--orange);}
.card-title{font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);flex:1;}
.article-list{padding:8px 12px;display:flex;flex-direction:column;gap:5px;}
.article-btn{background:var(--card);border:1px solid var(--border);border-radius:7px;padding:9px 12px;color:var(--text);font-family:'Outfit',sans-serif;font-size:13px;cursor:pointer;text-align:left;transition:border-color 0.2s;display:flex;flex-direction:column;gap:3px;}
.article-btn:hover{border-color:var(--purple);background:rgba(188,140,255,0.04);}
.article-btn-head{display:flex;align-items:center;gap:6px;}
.article-num{font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);min-width:14px;}
.article-snippet{font-size:11px;color:var(--muted);line-height:1.5;font-family:'JetBrains Mono',monospace;}
.card-body{padding:16px;font-size:14px;line-height:1.8;color:var(--text);white-space:pre-wrap;}
.cursor{display:inline-block;width:2px;height:13px;background:var(--green);animation:blink 0.8s step-end infinite;vertical-align:middle;margin-left:1px;}
@keyframes blink{0%,100%{opacity:1}50%{opacity:0}}
.info-bar{background:rgba(188,140,255,0.05);border:1px solid rgba(188,140,255,0.18);border-radius:7px;padding:8px 13px;font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--purple);margin-bottom:12px;}
.warn-bar{background:rgba(240,136,62,0.08);border:1px solid rgba(240,136,62,0.25);border-radius:7px;padding:8px 13px;font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--orange);margin-bottom:12px;}
.err{background:rgba(248,81,73,0.07);border:1px solid rgba(248,81,73,0.2);border-radius:8px;padding:12px 14px;font-family:'JetBrains Mono',monospace;font-size:12px;color:var(--red);}

/* Upload */
.upload-zone{border:2px dashed var(--border);border-radius:12px;padding:36px 20px;text-align:center;cursor:pointer;transition:all 0.2s;background:var(--surface);margin-bottom:14px;}
.upload-zone:hover,.upload-zone.dragover{border-color:var(--green);background:rgba(63,185,80,0.04);}
.list-box{background:var(--surface);border:1px solid var(--border);border-radius:12px;overflow:hidden;margin-bottom:14px;}
.list-hdr{padding:9px 14px;background:var(--card);border-bottom:1px solid var(--border);font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);text-transform:uppercase;letter-spacing:0.1em;}
.list-item{padding:10px 14px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:9px;transition:background 0.15s;}
.list-item:hover{background:rgba(188,140,255,0.04);}
.list-item:last-child{border-bottom:none;}
.progress{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:12px 14px;margin-bottom:12px;font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--green);display:none;}

/* Video library — compact card grid */
.vid-search{width:100%;background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:9px 14px;color:var(--text);font-family:'Outfit',sans-serif;font-size:13px;outline:none;margin-bottom:14px;transition:border-color 0.2s;}
.vid-search:focus{border-color:var(--purple);}
.vid-search::placeholder{color:var(--muted);}

/* Player */
.player-card{background:var(--surface);border:1px solid var(--border);border-radius:10px;overflow:hidden;margin-bottom:14px;display:none;animation:fadeUp 0.3s ease;}
.player-head{padding:9px 14px;background:var(--card);border-bottom:1px solid var(--border);display:flex;align-items:center;gap:8px;}
.player-title{font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.close-btn{background:none;border:none;color:var(--muted);cursor:pointer;font-size:14px;padding:0 2px;line-height:1;}
.close-btn:hover{color:var(--red);}

/* Folder sections — compact */
.folder-section{border-radius:10px;overflow:hidden;margin-bottom:0;border:1px solid var(--border);}
.folder-hdr{padding:8px 20px;display:flex;align-items:center;gap:8px;cursor:pointer;user-select:none;background:var(--card);transition:background 0.15s;}
.folder-hdr:hover{background:rgba(255,255,255,0.03);}
.folder-icon{font-size:20px;flex-shrink:0;}
.folder-name{font-size:15px;font-weight:500;flex:1;color:var(--text);}
.folder-badge{font-family:'JetBrains Mono',monospace;font-size:10px;padding:2px 7px;border-radius:100px;border:1px solid;}
.folder-arrow{font-size:10px;color:var(--muted);transition:transform 0.2s;flex-shrink:0;}
.folder-arrow.open{transform:rotate(90deg);}

/* Video rows inside folder */
.folder-videos{display:none;background:var(--surface);}
.folder-videos.open{display:block;}
.video-row{padding:7px 20px;border-top:1px solid var(--border);display:flex;align-items:center;gap:8px;cursor:pointer;transition:background 0.15s;}
.video-row:hover{background:rgba(255,255,255,0.03);}
.video-row-name{flex:1;font-size:13px;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.video-row-size{font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);flex-shrink:0;}
.tags{display:flex;gap:4px;flex-wrap:wrap;flex-shrink:0;}
.tag{font-family:'JetBrains Mono',monospace;font-size:9px;padding:1px 6px;border-radius:3px;border:1px solid;white-space:nowrap;}
.play-icon{font-size:12px;flex-shrink:0;color:var(--muted);transition:color 0.15s;}
.video-row:hover .play-icon{color:var(--green);}

footer{text-align:center;padding:12px;font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted2);border-top:1px solid var(--border);}
.img-section{padding:8px 20px 12px;border-top:1px solid var(--border);background:rgba(255,255,255,0.02);}
.img-section-title{font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);text-transform:uppercase;letter-spacing:0.08em;margin-bottom:8px;display:flex;align-items:center;gap:8px;}
.img-grid{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;}
.img-thumb{width:72px;height:72px;border-radius:6px;object-fit:cover;cursor:pointer;border:1px solid var(--border);transition:transform 0.15s,border-color 0.15s;}
.img-thumb:hover{transform:scale(1.05);border-color:var(--purple);}
.img-drop{border:1px dashed var(--border);border-radius:8px;padding:8px 14px;font-family:'JetBrains Mono',monospace;font-size:10px;color:var(--muted);cursor:pointer;text-align:center;transition:all 0.2s;display:inline-block;}
.img-drop:hover,.img-drop.dragover{border-color:var(--green);color:var(--green);}
.img-lightbox{position:fixed;inset:0;background:rgba(0,0,0,0.9);z-index:1000;display:none;align-items:center;justify-content:center;flex-direction:column;gap:12px;}
.img-lightbox.open{display:flex;}
.img-lightbox img{max-width:90vw;max-height:80vh;border-radius:10px;object-fit:contain;}
.img-lightbox-title{font-family:'JetBrains Mono',monospace;font-size:12px;color:var(--muted);}
.img-lightbox-close{position:absolute;top:20px;right:20px;background:none;border:none;color:var(--muted);font-size:24px;cursor:pointer;}
.img-lightbox-close:hover{color:var(--red);}
</style>
</head>
<body>

<div class="topbar">
  <div class="logo"><span class="k">Kiwix</span> x <span class="o">Ollama</span> x <span class="q">Qdrant</span> <span style="font-size:10px;color:var(--muted);font-family:monospace;margin-left:4px;">v29</span></div>
  <div class="pills">
    <div class="pill"><div class="dot dot-g"></div>kiwix</div>
    <div class="pill"><div class="dot dot-p"></div>ollama</div>
    <div class="pill"><div class="dot dot-b"></div>qdrant</div>
  </div>
  <div class="counts">
    <span id="kiwix-count">0 kiwix</span>
    <span id="docs-count">0 docs</span>
    <span id="video-count">0 videos</span>
    <span onclick="clearIndex()" style="cursor:pointer;color:var(--muted2);font-size:10px;font-family:monospace;" title="Clear semantic index to reset search">⟳ reset index</span>
  </div>
</div>

<div class="tabs">
  <button class="tab active" onclick="showTab('search',this)">Search and Ask</button>
  <button class="tab" onclick="showTab('upload',this)">My Documents</button>
  <button class="tab" onclick="showTab('videos',this)">Prepper Videos</button>
  <button class="tab" onclick="showTab('library',this)">My Library</button>
</div>

<div class="container">

  <!-- SEARCH -->
  <div class="panel active" id="panel-search">
    <div class="search-box" style="margin-bottom:20px;">
      <div class="mode-row">
        <button class="mode-btn active" id="mode-smart" onclick="setMode('smart')">Smart Search</button>
        <button class="mode-btn" id="mode-combined" onclick="setMode('combined')">Combined</button>
        <button class="mode-btn" id="mode-free" onclick="setMode('free')">Free Answer</button>
      </div>
      <textarea class="search-input" id="q" placeholder="Ask anything... e.g. How do I preserve food without electricity?" rows="3" style="resize:vertical;min-height:80px;font-family:Outfit,sans-serif;"></textarea>
      <div class="row">
        <span class="hint">Searches Kiwix library + your uploaded documents · Enter to search</span>
        <button class="btn" id="ask-btn" onclick="search()">Search</button>
      </div>
    </div>
    <div class="results" id="results"></div>
  </div>

  <!-- DOCUMENTS -->
  <div class="panel" id="panel-upload">
    <!-- Search bar -->
    <input class="vid-search" type="text" id="doc-search" placeholder="Search documents by name, folder, or tag..." oninput="filterDocs(this.value)" style="margin-bottom:14px;" />

    <!-- Upload area with folder selector -->
    <div style="background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:16px;margin-bottom:14px;">
      <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px;flex-wrap:wrap;">
        <span style="font-family:monospace;font-size:11px;color:var(--muted);">Upload to folder:</span>
        <select id="upload-folder-select" style="background:var(--card);border:1px solid var(--border);border-radius:6px;padding:5px 10px;color:var(--text);font-family:monospace;font-size:11px;outline:none;flex:1;">
          <option value="">General (no folder)</option>
        </select>
        <button class="btn btn-sm" onclick="document.getElementById('file-input').click()">+ Upload Files</button>
      </div>
      <div class="upload-zone" id="drop-zone" style="padding:20px;margin-bottom:0;"
           ondrop="handleDrop(event)" ondragover="handleDragOver(event)" ondragleave="handleDragLeave(event)">
        <div style="font-size:28px;margin-bottom:6px;">📂</div>
        <div style="font-size:13px;font-weight:500;margin-bottom:4px;">Drop files here</div>
        <div style="font-family:monospace;font-size:10px;color:var(--muted);">PDF · Word · Text · Markdown · CSV</div>
      </div>
    </div>

    <input type="file" id="file-input" multiple accept=".pdf,.docx,.doc,.txt,.md,.rtf,.odt,.csv" onchange="handleFiles(this.files)" style="display:none"/>
    <div class="progress" id="progress">Processing file...</div>

    <!-- Organized doc library -->
    <div id="doc-library" style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
      <div style="padding:24px;text-align:center;font-family:monospace;font-size:11px;color:var(--muted);grid-column:1/-1;">Loading your documents...</div>
    </div>
  </div>
  <!-- VIDEOS -->
  <div class="panel" id="panel-videos">
    <input class="vid-search" type="text" id="vid-search" placeholder="Search videos by name, folder, or tag..." oninput="filterVideos(this.value)" />
    <div class="player-card" id="player-card">
      <div class="player-head">
        <span style="font-size:12px;">&#9654;</span>
        <span class="player-title" id="player-title">No video selected</span>
        <button class="close-btn" onclick="closePlayer()">&#10005;</button>
      </div>
      <video id="video-player" controls style="width:100%;display:block;background:#000;max-height:400px;"></video>
    </div>
    <div id="video-library" style="background:var(--surface);border:1px solid var(--border);border-radius:10px;overflow:hidden;">
      <div style="padding:24px;text-align:center;font-family:monospace;font-size:11px;color:var(--muted);">Click this tab to load your video library...</div>
    </div>
  </div>
  <!-- LIBRARY -->
  <div class="panel" id="panel-library">
    <div style="max-width:860px;margin:0 auto;">

    <!-- Stats bar -->
    <div style="background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px 20px;margin-bottom:14px;display:flex;gap:24px;flex-wrap:wrap;align-items:center;">
      <div style="font-family:monospace;font-size:11px;color:var(--muted);">
        <span style="color:var(--green);font-size:16px;font-weight:600;" id="lib-zim-count">...</span>
        <span style="margin-left:4px;">ZIM files loaded</span>
      </div>
      <div style="font-family:monospace;font-size:11px;color:var(--muted);">
        <span style="color:var(--blue);font-size:16px;font-weight:600;" id="lib-zim-size">...</span>
        <span style="margin-left:4px;">total size</span>
      </div>
      <button class="btn btn-sm" onclick="refreshLibrary()" style="margin-left:auto;">⟳ Refresh Library</button>
    </div>

    <!-- Upload ZIM -->
    <div style="background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:16px 20px;margin-bottom:16px;">
      <div style="font-family:monospace;font-size:11px;color:var(--muted);text-transform:uppercase;letter-spacing:0.08em;margin-bottom:12px;">Add ZIM File</div>
      <div class="upload-zone" id="zim-drop-zone" style="padding:16px;display:flex;align-items:center;gap:16px;"
           ondrop="handleZimDrop(event)" ondragover="handleDragOver(event)" ondragleave="handleDragLeave(event)"
           onclick="document.getElementById('zim-file-input').click()">
        <div style="font-size:28px;">📚</div>
        <div>
          <div style="font-size:13px;font-weight:500;margin-bottom:2px;">Drop a .zim file here or click to browse</div>
          <div style="font-family:monospace;font-size:10px;color:var(--muted);">Works best for files under 500MB · Larger files: drop into ~/Kiwix/ then click Refresh</div>
        </div>
      </div>
      <input type="file" id="zim-file-input" accept=".zim" onchange="handleZimUpload(this.files)" style="display:none"/>
      <div id="zim-progress" style="display:none;margin-top:12px;background:var(--card);border:1px solid var(--border);border-radius:8px;padding:12px 16px;font-family:monospace;font-size:12px;color:var(--green);"></div>
    </div>

    <!-- ZIM file list -->
    <div style="font-family:monospace;font-size:10px;color:var(--muted);text-transform:uppercase;letter-spacing:0.1em;margin-bottom:8px;padding:0 4px;max-width:860px;margin-left:auto;margin-right:auto;">Your ZIM Library — ~/Kiwix/</div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;max-width:860px;margin:0 auto;" id="zim-grid">
      <div style="padding:24px;text-align:center;font-family:monospace;font-size:11px;color:var(--muted);grid-column:1/-1;" id="zim-loading">Click this tab to load your library...</div>
    </div>

  </div>

</div>

<!-- Lightbox -->
<div class="img-lightbox" id="lightbox" onclick="closeLightbox()">
  <button class="img-lightbox-close" onclick="closeLightbox()">&#10005;</button>
  <img id="lightbox-img" src="" alt="" />
  <div class="img-lightbox-title" id="lightbox-title"></div>
</div>


<footer>Kiwix x Ollama x Qdrant — Everything local, everything offline, everything yours</footer>

<script>
var $ = function(id){ return document.getElementById(id); };
var esc = function(s){ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); };
var currentMode = 'smart';
var videoLibraryData = [];
var videoLoaded = false;

function showTab(name, btn) {
  document.querySelectorAll('.panel').forEach(function(p){ p.classList.remove('active'); });
  document.querySelectorAll('.tab').forEach(function(t){ t.classList.remove('active'); });
  $('panel-'+name).classList.add('active');
  if (btn) btn.classList.add('active');
  window.scrollTo({top: 0, behavior: 'smooth'});
  if (name === 'upload') loadDocs();
  if (name === 'videos' && !videoLoaded) { loadVideos(); videoLoaded = true; }
  if (name === 'library') loadZimLibrary();
}

function setMode(mode) {
  currentMode = mode;
  $('mode-smart').classList.toggle('active', mode==='smart');
  $('mode-combined').classList.toggle('active', mode==='combined');
  $('mode-free').classList.toggle('active', mode==='free');
}

$('q').addEventListener('keydown', function(e){
  if (e.key==='Enter' && !e.shiftKey) { e.preventDefault(); search(); }
});


function clearIndex() {
  if (!confirm('Clear the semantic index? This resets search memory but keeps all your files.')) return;
  fetch('/clear-index').then(function(r){ return r.json(); }).then(function(d){
    if (d.ok) { alert('Index cleared! Search will rebuild as you use it.'); updateCounts(); }
  }).catch(function(){});
}
function updateCounts() {
  fetch('/index-counts').then(function(r){ return r.json(); }).then(function(d){
    $('kiwix-count').textContent = d.kiwix + ' kiwix';
    $('docs-count').textContent = d.docs + ' docs';
  }).catch(function(){});
}
updateCounts();
setInterval(updateCounts, 8000);

// ── Search ────────────────────────────────────────────────────────────────────
function search() {
  var query = $('q').value.trim();
  if (!query) return;
  var btn = $('ask-btn');
  var resultsEl = $('results');
  btn.disabled = true; btn.textContent = 'Searching...';
  resultsEl.innerHTML = '';
  if (currentMode === 'free') { askFree(query); return; }
  if (currentMode === 'combined') { askCombined(query); return; }
  // Check if Kiwix is reachable
  fetch('/kiwix-status').then(function(r){ return r.json(); }).then(function(status){
    if (!status.ok) {
      var warn = document.createElement('div');
      warn.className = 'warn-bar';
      warn.textContent = 'Kiwix not running! Start kiwix-serve first: run ~/StartKiwixAI.command in Terminal.';
      resultsEl.appendChild(warn);
      btn.disabled = false; btn.textContent = 'Search';
      return;
    }
    doSearch(query, btn, resultsEl);
  }).catch(function(){
    doSearch(query, btn, resultsEl);
  });
}

function doSearch(query, btn, resultsEl) {
  var endpoint = currentMode==='smart' ? '/search-smart' : '/search';
  fetch(endpoint + '?q=' + encodeURIComponent(query))
    .then(function(r){ return r.json(); })
    .then(function(data){
      if (!data.results || !data.results.length) {
        resultsEl.innerHTML = '<div class="err">No results found. Try different keywords.</div>';
        return;
      }
      if (currentMode==='smart') {
        var info = document.createElement('div');
        info.className = 'info-bar';
        info.textContent = data.semantic_count + ' semantic + ' + data.keyword_count + ' keyword. ' + data.indexed_kiwix + ' kiwix + ' + data.indexed_docs + ' docs indexed.';
        resultsEl.appendChild(info);
      }
      var card = document.createElement('div');
      card.className = 'card';
      var items = data.results.map(function(r, i){
        var scoreTag = r.score ? '<span class="badge badge-sc">' + Math.round(r.score*100) + '%</span>' : '';
        var srcTag = r.source_type==='document' ? '<span class="badge badge-d">doc</span>' :
                     r.source==='semantic' ? '<span class="badge badge-s">semantic</span>' :
                     '<span class="badge badge-k">keyword</span>';
        var snippet = r.snippet ? '<div class="article-snippet">' + esc(r.snippet.substring(0,130)) + '...</div>' : '';
        return '<button class="article-btn" onclick="ask(\'' + encodeURIComponent(query) + '\',\'' + encodeURIComponent(r.url) + '\',\'' + encodeURIComponent(r.title) + '\')">' +
          '<div class="article-btn-head"><span class="article-num">' + (i+1) + '.</span><span style="flex:1;">' + esc(r.title) + '</span><span style="display:flex;gap:3px;">' + scoreTag + srcTag + '</span></div>' +
          snippet + '</button>';
      }).join('');
      card.innerHTML = '<div class="card-head"><span class="badge ' + (currentMode==='smart'?'badge-s':'badge-k') + '">' + (currentMode==='smart'?'Smart':'Keyword') + '</span><span class="card-title">Choose the most relevant source</span></div><div class="article-list">' + items + '</div>';
      resultsEl.appendChild(card);
    })
    .catch(function(e){ resultsEl.innerHTML = '<div class="err">Error: ' + esc(e.message) + '</div>'; })
    .finally(function(){ btn.disabled=false; btn.textContent='Search'; });
}
// end doSearch

function ask(query, encodedUrl, encodedTitle) {
  var url = decodeURIComponent(encodedUrl);
  var title = decodeURIComponent(encodedTitle);
  var question = decodeURIComponent(query);
  var resultsEl = $('results');
  var isDoc = url.startsWith('local://');
  var ansCard = document.createElement('div');
  ansCard.className = 'card';
  var openLink = !isDoc ? '<a href="' + esc(url) + '" target="_blank" style="margin-left:auto;color:var(--blue);font-size:10px;font-family:monospace;text-decoration:none;">Open in Kiwix</a>' : '';
  ansCard.innerHTML = '<div class="card-head"><span class="badge ' + (isDoc?'badge-d':'badge-k') + '">' + (isDoc?'Your Doc':'Kiwix') + '</span><span class="card-title">' + esc(title) + '</span>' + openLink + '</div><div class="card-head" style="background:transparent"><span class="badge badge-o">llama3</span><span class="card-title" id="ans-status">generating...</span></div><div class="card-body" id="answer-body"></div>';
  resultsEl.appendChild(ansCard);
  var bodyEl = ansCard.querySelector('#answer-body');
  var cursorEl = document.createElement('span');
  cursorEl.className = 'cursor';
  bodyEl.appendChild(cursorEl);
  fetch('/ask?q=' + encodeURIComponent(question) + '&url=' + encodeURIComponent(url) + '&title=' + encodeURIComponent(title))
    .then(function(res){
      var reader = res.body.getReader();
      var decoder = new TextDecoder();
      function read() {
        reader.read().then(function(result){
          if (result.done) { cursorEl.remove(); ansCard.querySelector('#ans-status').textContent='complete'; updateCounts(); return; }
          bodyEl.insertBefore(document.createTextNode(decoder.decode(result.value,{stream:true})), cursorEl);
          bodyEl.scrollIntoView({behavior:'smooth',block:'end'});
          read();
        });
      }
      read();
    })
    .catch(function(e){ cursorEl.remove(); bodyEl.textContent='Error: '+e.message; });
}

// ── Upload ────────────────────────────────────────────────────────────────────
function handleDragOver(e){ e.preventDefault(); $('drop-zone').classList.add('dragover'); }
function handleDragLeave(){ $('drop-zone').classList.remove('dragover'); }
function handleDrop(e){ e.preventDefault(); $('drop-zone').classList.remove('dragover'); handleFiles(e.dataTransfer.files); }

function handleFiles(files) {
  var folder = $('upload-folder-select') ? $('upload-folder-select').value : '';
  var arr = Array.from(files);
  function next(i){ if(i>=arr.length){loadDocs();updateCounts();return;} uploadFile(arr[i], folder, function(){next(i+1);}); }
  next(0);
}

function uploadFile(file, cb) {
  var prog = $('progress');
  prog.style.display = 'block';
  prog.textContent = 'Processing ' + file.name + '...';
  var fd = new FormData(); fd.append('file', file);
  fetch('/upload', {method:'POST',body:fd})
    .then(function(r){ return r.json(); })
    .then(function(d){ prog.textContent = d.success ? file.name+' indexed!' : 'Error: '+d.error; })
    .catch(function(e){ prog.textContent = 'Error: '+e.message; })
    .finally(function(){ setTimeout(function(){ prog.style.display='none'; if(cb) cb(); }, 2500); });
}

function loadDocs() {
  var libEl = $('doc-library');
  if (!libEl) return;
  fetch('/list-docs-library')
    .then(function(r){ return r.json(); })
    .then(function(data){
      var library = data.library || [];
      var sel = $('upload-folder-select');
      if (sel) {
        sel.innerHTML = '<option value="">General (no folder)</option>';
        library.forEach(function(f){
          if (f.path) {
            var opt = document.createElement('option');
            opt.value = f.path;
            opt.textContent = f.icon + ' ' + f.folder;
            sel.appendChild(opt);
          }
        });
      }
      if (!library.length) {
        libEl.innerHTML = '<div style="padding:24px;text-align:center;font-family:monospace;font-size:11px;color:var(--muted);grid-column:1/-1;">No documents yet. Upload files above!</div>';
        return;
      }
      libEl.innerHTML = '';
      libEl.style.display = 'grid';
      libEl.style.gridTemplateColumns = '1fr 1fr';
      libEl.style.gap = '10px';
      library.forEach(function(folder){
        if (!folder.docs || !folder.docs.length) return;
        var c = folder.colors;
        var section = document.createElement('div');
        section.className = 'folder-section';
        var hdr = document.createElement('div');
        hdr.className = 'folder-hdr';
        hdr.innerHTML = '<span class="folder-icon">'+folder.icon+'</span><span class="folder-name">'+esc(folder.folder)+'</span><span class="folder-badge" style="color:'+c.accent+';border-color:'+c.border+';background:'+c.dim+';">'+folder.count+' file'+(folder.count!==1?'s':'')+'</span><span class="folder-arrow">&#9658;</span>';
        var docsDiv = document.createElement('div');
        docsDiv.className = 'folder-videos';
        folder.docs.forEach(function(doc){
          var row = document.createElement('div');
          row.className = 'video-row';
          row.dataset.search = (doc.name+' '+folder.folder+' '+(doc.tags||[]).join(' ')).toLowerCase();
          var tagsHtml = (doc.tags||[]).slice(0,3).map(function(t){ return '<span class="tag" style="color:'+c.accent+';border-color:'+c.border+';background:'+c.dim+';">'+esc(t)+'</span>'; }).join('');
          row.innerHTML = '<span style="font-size:16px;">'+doc.icon+'</span><span class="video-row-name">'+esc(doc.name)+'</span><span class="tags">'+tagsHtml+'</span><span class="video-row-size">'+doc.size+'</span><button class="btn btn-sm btn-green" style="flex-shrink:0;font-size:10px;padding:4px 8px;">Ask AI</button>';
          (function(d,fp){ row.querySelector('button').onclick = function(e){ e.stopPropagation(); askAboutDoc(encodeURIComponent(d.name), fp); }; })(doc, folder.path);
          docsDiv.appendChild(row);
        });
        hdr.onclick = function(){
          var arrow = hdr.querySelector('.folder-arrow');
          var isOpen = docsDiv.classList.contains('open');
          docsDiv.classList.toggle('open', !isOpen);
          arrow.classList.toggle('open', !isOpen);
        };
        section.appendChild(hdr);
        section.appendChild(docsDiv);
        libEl.appendChild(section);
      });
    })
    .catch(function(e){ libEl.innerHTML = '<div class="err">Error: '+esc(e.message)+'</div>'; });
}


function askAboutDoc(encodedName, folder) {
  var name = decodeURIComponent(encodedName);
  showTab('search', document.querySelectorAll('.tab')[0]);
  $('q').value = 'Tell me about ' + name;
  $('results').innerHTML = '';
  var docPath = folder ? folder+'/'+name : name;
  ask(encodeURIComponent('Tell me about '+name), encodeURIComponent('local://'+docPath), encodeURIComponent(name));
}

// ── Videos ────────────────────────────────────────────────────────────────────
function loadVideos() {
  var libEl = $('video-library');
  libEl.innerHTML = '<div style="padding:20px;text-align:center;font-family:monospace;font-size:11px;color:var(--muted);">Loading video library...</div>';
  fetch('/list-videos')
    .then(function(r){ return r.json(); })
    .then(function(data){
      videoLibraryData = data.library || [];
      var total = 0;
      videoLibraryData.forEach(function(f){ total += f.count; });
      $('video-count').textContent = total + ' videos';
      renderLibrary(videoLibraryData);
    })
    .catch(function(e){
      $('video-library').innerHTML = '<div class="err">Error: '+esc(e.message)+'</div>';
    });
}

function renderLibrary(library) {
  var libEl = $('video-library');
  if (!library||!library.length) {
    libEl.innerHTML = '<div style="padding:24px;text-align:center;font-family:monospace;font-size:11px;color:var(--muted);">No videos found in ~/Kiwix/prepper vids/</div>';
    return;
  }
  libEl.innerHTML = '';
  libEl.style.display = 'grid';
  libEl.style.gridTemplateColumns = '1fr 1fr';
  libEl.style.gap = '10px';
  library.forEach(function(folder){
    if (!folder.videos||!folder.videos.length) return;
    var c = folder.colors;
    var section = document.createElement('div');
    section.className = 'folder-section';

    var hdr = document.createElement('div');
    hdr.className = 'folder-hdr';
    hdr.innerHTML =
      '<span class="folder-icon">'+folder.icon+'</span>' +
      '<span class="folder-name">'+esc(folder.folder)+'</span>' +
      '<span class="folder-badge" style="color:'+c.accent+';border-color:'+c.border+';background:'+c.dim+';">'+folder.count+' video'+(folder.count!==1?'s':'')+'</span>' +
      '<span class="folder-arrow">&#9658;</span>';

    var vids = document.createElement('div');
    vids.className = 'folder-videos';

    folder.videos.forEach(function(v){
      var row = document.createElement('div');
      row.className = 'video-row';
      row.dataset.search = (v.name + ' ' + folder.folder + ' ' + (v.tags||[]).join(' ')).toLowerCase();
      var tagsHtml = (v.tags||[]).map(function(t){
        return '<span class="tag" style="color:'+c.accent+';border-color:'+c.border+';background:'+c.dim+';">'+esc(t)+'</span>';
      }).join('');
      row.innerHTML =
        '<span class="play-icon">&#9654;</span>' +
        '<span class="video-row-name">'+esc(v.name)+'</span>' +
        '<span class="tags">'+tagsHtml+'</span>' +
        '<span class="video-row-size">'+v.size+'</span>';
      row.onclick = function(){
        playVideo(v.name, folder.path, folder.folder+' / '+v.name);
      };
      vids.appendChild(row);
    });

    // Add image section
    var imgSection = renderImageSection(folder.images || [], folder.path, folder.colors);
    vids.appendChild(imgSection);

    hdr.onclick = function(){
      var arrow = hdr.querySelector('.folder-arrow');
      var isOpen = vids.classList.contains('open');
      vids.classList.toggle('open', !isOpen);
      arrow.classList.toggle('open', !isOpen);
    };

    section.appendChild(hdr);
    section.appendChild(vids);
    libEl.appendChild(section);
  });
}

function filterVideos(query) {
  var q = query.toLowerCase().trim();
  document.querySelectorAll('.folder-section').forEach(function(section){
    var rows = section.querySelectorAll('.video-row');
    var vis = 0;
    rows.forEach(function(row){
      var match = !q || row.dataset.search.includes(q);
      row.style.display = match ? 'flex' : 'none';
      if (match) vis++;
    });
    section.style.display = vis > 0 ? 'block' : 'none';
    if (q && vis > 0) {
      section.querySelector('.folder-videos').classList.add('open');
      section.querySelector('.folder-arrow').classList.add('open');
    }
  });
}

function playVideo(name, folder, displayTitle) {
  var player = $('video-player');
  var card = $('player-card');
  var path = folder ? folder+'/'+name : name;
  player.src = '/video?path=' + encodeURIComponent(path);
  $('player-title').textContent = displayTitle || name;
  card.style.display = 'block';
  player.play();
  card.scrollIntoView({behavior:'smooth'});
}


function askFree(question) {
  var btn = $('ask-btn');
  var resultsEl = $('results');
  btn.disabled = true; btn.textContent = 'Thinking...';
  resultsEl.innerHTML = '';

  var info = document.createElement('div');
  info.className = 'info-bar';
  info.textContent = 'Free Answer mode — Ollama answering from its own knowledge, not Kiwix library.';
  resultsEl.appendChild(info);

  var ansCard = document.createElement('div');
  ansCard.className = 'card';
  ansCard.innerHTML = '<div class="card-head"><span class="badge badge-o">llama3 free</span><span class="card-title">Answering from model knowledge...</span></div><div class="card-head" style="background:transparent"><span class="badge badge-s">no kiwix</span><span class="card-title" id="ans-status">generating...</span></div><div class="card-body" id="answer-body"></div>';
  resultsEl.appendChild(ansCard);

  var bodyEl = ansCard.querySelector('#answer-body');
  var cursorEl = document.createElement('span');
  cursorEl.className = 'cursor';
  bodyEl.appendChild(cursorEl);

  fetch('/ask-free?q=' + encodeURIComponent(question))
    .then(function(res){
      var reader = res.body.getReader();
      var decoder = new TextDecoder();
      function read() {
        reader.read().then(function(result){
          if (result.done) { cursorEl.remove(); ansCard.querySelector('#ans-status').textContent='complete'; btn.disabled=false; btn.textContent='Search'; return; }
          bodyEl.insertBefore(document.createTextNode(decoder.decode(result.value,{stream:true})), cursorEl);
          bodyEl.scrollIntoView({behavior:'smooth',block:'end'});
          read();
        });
      }
      read();
    })
    .catch(function(e){ cursorEl.remove(); bodyEl.textContent='Error: '+e.message; btn.disabled=false; btn.textContent='Search'; });
}

function askCombined(question) {
  var btn = $('ask-btn');
  var resultsEl = $('results');
  btn.disabled = true; btn.textContent = 'Searching...';
  resultsEl.innerHTML = '';

  fetch('/search-smart?q=' + encodeURIComponent(question))
    .then(function(r){ return r.json(); })
    .then(function(data){
      var hasGood = data.results && data.results.length > 0 && data.results[0].score && data.results[0].score > 0.5;

      if (hasGood) {
        var info = document.createElement('div');
        info.className = 'info-bar';
        info.textContent = 'Combined — ' + data.semantic_count + ' Kiwix matches found. Free answer below.';
        resultsEl.appendChild(info);

        var card = document.createElement('div');
        card.className = 'card';
        var head = document.createElement('div');
        head.className = 'card-head';
        head.innerHTML = '<span class="badge badge-s">Kiwix Results</span><span class="card-title">Click an article for an AI answer</span>';
        card.appendChild(head);
        var list = document.createElement('div');
        list.className = 'article-list';
        data.results.forEach(function(r, i){
          var btn2 = document.createElement('div');
          btn2.className = 'article-btn';
          btn2.style.cursor = 'pointer';
          var scoreTag = r.score ? '<span class="badge badge-sc">' + Math.round(r.score*100) + '%</span>' : '';
          var snippet = r.snippet ? '<div class="article-snippet">' + esc(r.snippet.substring(0,120)) + '...</div>' : '';
          btn2.innerHTML = '<div class="article-btn-head"><span class="article-num">' + (i+1) + '.</span><span style="flex:1;">' + esc(r.title) + '</span>' + scoreTag + '<span class="badge badge-s">kiwix</span></div>' + snippet;
          (function(result){ btn2.onclick = function(){ ask(encodeURIComponent(question), encodeURIComponent(result.url), encodeURIComponent(result.title)); }; })(r);
          list.appendChild(btn2);
        });
        card.appendChild(list);
        resultsEl.appendChild(card);

        var divider = document.createElement('div');
        divider.style.cssText = 'text-align:center;font-family:monospace;font-size:10px;color:var(--muted);padding:6px;';
        divider.textContent = '— also: free answer from Ollama —';
        resultsEl.appendChild(divider);
      } else {
        var info = document.createElement('div');
        info.className = 'info-bar';
        info.textContent = 'Combined — No strong Kiwix matches. Showing free Ollama answer.';
        resultsEl.appendChild(info);
      }

      var ansCard = document.createElement('div');
      ansCard.className = 'card';
      var ahead = document.createElement('div');
      ahead.className = 'card-head';
      ahead.innerHTML = '<span class="badge badge-o">llama3</span><span class="card-title">Free answer from model knowledge</span>';
      var ahead2 = document.createElement('div');
      ahead2.className = 'card-head';
      ahead2.style.background = 'transparent';
      var statusSpan = document.createElement('span');
      statusSpan.className = 'badge badge-s';
      statusSpan.textContent = 'combined';
      var statusTitle = document.createElement('span');
      statusTitle.className = 'card-title';
      statusTitle.id = 'ans-status-c';
      statusTitle.textContent = 'generating...';
      ahead2.appendChild(statusSpan);
      ahead2.appendChild(statusTitle);
      var abody = document.createElement('div');
      abody.className = 'card-body';
      abody.id = 'answer-body-c';
      ansCard.appendChild(ahead);
      ansCard.appendChild(ahead2);
      ansCard.appendChild(abody);
      resultsEl.appendChild(ansCard);

      var cursorEl = document.createElement('span');
      cursorEl.className = 'cursor';
      abody.appendChild(cursorEl);

      fetch('/ask-free?q=' + encodeURIComponent(question))
        .then(function(res){
          var reader = res.body.getReader();
          var decoder = new TextDecoder();
          function read() {
            reader.read().then(function(result){
              if (result.done) {
                cursorEl.remove();
                statusTitle.textContent = 'complete';
                btn.disabled = false; btn.textContent = 'Search';
                return;
              }
              abody.insertBefore(document.createTextNode(decoder.decode(result.value,{stream:true})), cursorEl);
              abody.scrollIntoView({behavior:'smooth',block:'end'});
              read();
            });
          }
          read();
        })
        .catch(function(e){
          cursorEl.remove();
          abody.textContent = 'Error: ' + e.message;
          btn.disabled = false; btn.textContent = 'Search';
        });
    })
    .catch(function(e){
      resultsEl.innerHTML = '<div class="err">Error: ' + esc(e.message) + '</div>';
      btn.disabled = false; btn.textContent = 'Search';
    });
}


function openLightbox(src, title) {
  var lb = $('lightbox');
  var img = $('lightbox-img');
  var t = $('lightbox-title');
  img.src = src;
  t.textContent = title;
  lb.classList.add('open');
}

function closeLightbox() {
  $('lightbox').classList.remove('open');
  $('lightbox-img').src = '';
}

function renderImageSection(images, folderPath, colors) {
  if (!images || !images.length) {
    // Just show drop zone even if no images
    var section = document.createElement('div');
    section.className = 'img-section';
    section.innerHTML = '<div class="img-section-title">🖼️ Images</div><div class="img-grid" id="grid-' + folderPath + '"></div>';
    var drop = makeImageDropZone(folderPath, colors, section.querySelector('.img-grid'));
    section.appendChild(drop);
    return section;
  }

  var section = document.createElement('div');
  section.className = 'img-section';
  var title = document.createElement('div');
  title.className = 'img-section-title';
  title.textContent = 'Images (' + images.length + ')';
  section.appendChild(title);

  var grid = document.createElement('div');
  grid.className = 'img-grid';
  grid.id = 'grid-' + folderPath;

  images.forEach(function(img) {
    var path = folderPath ? folderPath + '/' + img.name : img.name;
    var src = '/image?path=' + encodeURIComponent(path);
    var thumb = document.createElement('img');
    thumb.className = 'img-thumb';
    thumb.src = src;
    thumb.alt = img.name;
    thumb.title = img.name;
    thumb.onclick = function() { openLightbox(src, img.name); };
    grid.appendChild(thumb);
  });

  section.appendChild(grid);
  var drop = makeImageDropZone(folderPath, colors, grid);
  section.appendChild(drop);
  return section;
}

function makeImageDropZone(folderPath, colors, grid) {
  var drop = document.createElement('div');
  drop.className = 'img-drop';
  drop.textContent = '+ Add images';
  if (colors) { drop.style.borderColor = colors.border; drop.style.color = colors.accent; }

  var fileInput = document.createElement('input');
  fileInput.type = 'file';
  fileInput.multiple = true;
  fileInput.accept = 'image/*';
  fileInput.style.display = 'none';
  fileInput.onchange = function() { uploadImages(fileInput.files, folderPath, grid); };

  drop.onclick = function() { fileInput.click(); };
  drop.ondragover = function(e) { e.preventDefault(); drop.classList.add('dragover'); };
  drop.ondragleave = function() { drop.classList.remove('dragover'); };
  drop.ondrop = function(e) {
    e.preventDefault();
    drop.classList.remove('dragover');
    uploadImages(e.dataTransfer.files, folderPath, grid);
  };

  var wrapper = document.createElement('div');
  wrapper.appendChild(fileInput);
  wrapper.appendChild(drop);
  return wrapper;
}

function uploadImages(files, folderPath, grid) {
  Array.from(files).forEach(function(file) {
    if (!file.type.startsWith('image/')) return;
    var fd = new FormData();
    fd.append('file', file);
    var url = '/upload-image?folder=' + encodeURIComponent(folderPath || '');
    fetch(url, {method: 'POST', body: fd})
      .then(function(r) { return r.json(); })
      .then(function(d) {
        if (d.success) {
          // Add thumbnail immediately
          var path = folderPath ? folderPath + '/' + d.filename : d.filename;
          var src = '/image?path=' + encodeURIComponent(path);
          var thumb = document.createElement('img');
          thumb.className = 'img-thumb';
          thumb.src = src;
          thumb.alt = d.filename;
          thumb.title = d.filename;
          thumb.onclick = function() { openLightbox(src, d.filename); };
          grid.appendChild(thumb);
        }
      })
      .catch(function(e) { console.error('Image upload error:', e); });
  });
}

function loadZimLibrary() {
  fetch('/list-zims')
    .then(function(r){ return r.json(); })
    .then(function(data){
      $('lib-zim-count').textContent = data.count;
      $('lib-zim-size').textContent = data.total;
      var grid = $('zim-grid');
      grid.querySelectorAll('.folder-section,div:not(#zim-loading)').forEach(function(el){ 
        if(el.id !== 'zim-loading') el.remove(); 
      });
      var loading = $('zim-loading');

      if (!data.categories || !data.categories.length) {
        if(loading) loading.textContent = 'No ZIM files found in ~/Kiwix/';
        return;
      }
      if(loading) loading.style.display = 'none';

      data.categories.forEach(function(cat){
        var section = document.createElement('div');
        section.className = 'folder-section';

        var hdr = document.createElement('div');
        hdr.className = 'folder-hdr';
        hdr.innerHTML = '<span class="folder-icon">'+cat.icon+'</span>' +
          '<span class="folder-name">'+esc(cat.name)+'</span>' +
          '<span class="folder-badge" style="color:var(--blue);border-color:rgba(88,166,255,0.25);background:rgba(88,166,255,0.1);">'+cat.count+' files</span>' +
          '<span class="folder-arrow">&#9658;</span>';

        var body = document.createElement('div');
        body.className = 'folder-videos';

        cat.zims.forEach(function(zim){
          var item = document.createElement('div');
          item.className = 'video-row';
          var badge = zim.english
            ? '<span class="badge badge-o" style="flex-shrink:0;font-size:9px;">EN</span>'
            : '<span class="badge" style="background:rgba(125,133,144,0.1);color:var(--muted);flex-shrink:0;font-size:9px;">MULTI</span>';
          item.innerHTML = '<span style="font-size:14px;">📚</span>' +
            '<span class="video-row-name" style="font-size:11px;font-family:monospace;">'+esc(zim.name)+'</span>' +
            badge +
            '<span class="video-row-size">'+zim.size+'</span>';
          body.appendChild(item);
        });

        hdr.onclick = function(){
          var arrow = hdr.querySelector('.folder-arrow');
          var isOpen = body.classList.contains('open');
          body.classList.toggle('open', !isOpen);
          arrow.classList.toggle('open', !isOpen);
        };

        section.appendChild(hdr);
        section.appendChild(body);
        grid.appendChild(section);
      });
    })
    .catch(function(e){ $('zim-loading').textContent = 'Error: ' + e.message; });
}

function refreshLibrary() {
  var btn = event.target;
  btn.textContent = '⟳ Refreshing...';
  btn.disabled = true;
  fetch('/refresh-library')
    .then(function(r){ return r.json(); })
    .then(function(d){
      if (d.ok) {
        btn.textContent = '✓ Done!';
        setTimeout(function(){ 
          btn.textContent = '⟳ Refresh Library';
          btn.disabled = false;
          loadZimLibrary();
        }, 2000);
      } else {
        btn.textContent = '⚠ Error';
        btn.disabled = false;
      }
    })
    .catch(function(){ btn.textContent = '⚠ Error'; btn.disabled = false; });
}

function handleZimDrop(e) {
  e.preventDefault();
  $('zim-drop-zone').classList.remove('dragover');
  handleZimUpload(e.dataTransfer.files);
}

function handleZimUpload(files) {
  var file = files[0];
  if (!file || !file.name.toLowerCase().endsWith('.zim')) {
    alert('Please select a .zim file!');
    return;
  }
  var prog = $('zim-progress');
  prog.style.display = 'block';
  prog.textContent = 'Uploading ' + file.name + ' (' + Math.round(file.size/1024/1024) + 'MB)... please wait...';
  var fd = new FormData();
  fd.append('file', file);
  fetch('/upload-zim', {method:'POST', body:fd})
    .then(function(r){ return r.json(); })
    .then(function(d){
      if (d.success) {
        prog.textContent = '✓ ' + d.filename + ' saved! Click Refresh Library to activate it.';
        prog.style.color = 'var(--green)';
        loadZimLibrary();
      } else {
        prog.textContent = '⚠ Error: ' + d.error;
        prog.style.color = 'var(--red)';
      }
    })
    .catch(function(e){ prog.textContent = '⚠ Error: ' + e.message; prog.style.color='var(--red)'; });
}
function closePlayer() {
  $('video-player').pause();
  $('video-player').src = '';
  $('player-card').style.display = 'none';
}
</script>
</body>
</html>"""


# ── HTTP Server ───────────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args): pass

    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)

        if parsed.path == "/":
            self._respond(200, "text/html", HTML_PAGE.encode())
        elif parsed.path == "/search":
            self._json({"results": search_kiwix(params.get("q",[""])[0])})
        elif parsed.path == "/search-smart":
            self._json(index_and_search(params.get("q",[""])[0]))
        elif parsed.path == "/index-counts":
            self._json(get_indexed_counts())
        elif parsed.path == "/kiwix-status":
            try:
                requests.get(KIWIX_URL, timeout=3)
                self._json({"ok": True})
            except:
                self._json({"ok": False})

        elif parsed.path == "/clear-index":
            try:
                requests.delete(f"{QDRANT_URL}/collections/{COLLECTION}", timeout=5)
                ensure_collection(COLLECTION)
                self._json({"ok": True})
            except Exception as e:
                self._json({"ok": False, "error": str(e)})

        elif parsed.path == "/list-docs":
            self._json({"docs": get_uploaded_docs()})

        elif parsed.path == "/list-docs-library":
            self._json({"library": get_doc_library()})

        elif parsed.path == "/list-zims":
            try:
                kiwix_dir = os.path.expanduser("~/Kiwix")
                total_size = 0
                
                # Category definitions
                categories = {
                    "Wikipedia":        {"icon": "📖", "match": ["wikipedia_"], "zims": []},
                    "Gutenberg":        {"icon": "📚", "match": ["gutenberg_"], "zims": []},
                    "Stack Exchange":   {"icon": "💬", "match": ["stackexchange", "stackoverflow"], "zims": []},
                    "TED Talks":        {"icon": "🎬", "match": ["ted_"], "zims": []},
                    "Preppers": {"icon": "🎒", "match": ["canadian_prepper", "urban_prepper", "urbanprepper", "urbansurvival", "prepper"], "zims": []},
                    "Appropedia":       {"icon": "🌿", "match": ["appropedia"], "zims": []},
                    "Wikimedia":        {"icon": "🌐", "match": ["wikibooks","wikiversity","wikivoyage","wikinews","wikiquote","wiktionary"], "zims": []},
                    "Other":            {"icon": "📁", "match": [], "zims": []},
                }
                
                def get_size_str(size):
                    if size > 1024*1024*1024: return f"{size/(1024*1024*1024):.1f}GB"
                    elif size > 1024*1024: return f"{size//(1024*1024)}MB"
                    else: return f"{size//1024}KB"
                
                for f in sorted(os.listdir(kiwix_dir)):
                    if not f.lower().endswith('.zim') or f.startswith('.'): continue
                    fp = os.path.join(kiwix_dir, f)
                    size = os.path.getsize(fp)
                    total_size += size
                    entry = {"name": f, "size": get_size_str(size), "english": "_en_" in f}
                    
                    categorized = False
                    for cat_name, cat in categories.items():
                        if cat_name == "Other": continue
                        if any(m in f.lower() for m in cat["match"]):
                            cat["zims"].append(entry)
                            categorized = True
                            break
                    if not categorized:
                        categories["Other"]["zims"].append(entry)
                
                # Build result
                result = []
                for cat_name, cat in categories.items():
                    if not cat["zims"]: continue
                    result.append({
                        "name": cat_name,
                        "icon": cat["icon"],
                        "zims": cat["zims"],
                        "count": len(cat["zims"])
                    })
                
                total_str = f"{total_size/(1024*1024*1024):.1f}GB" if total_size > 1024*1024*1024 else f"{total_size//(1024*1024)}MB"
                total_count = sum(len(cat["zims"]) for cat in categories.values())
                self._json({"categories": result, "count": total_count, "total": total_str})
            except Exception as e:
                self._json({"categories": [], "count": 0, "total": "0MB", "error": str(e)})

        elif parsed.path == "/refresh-library":
            try:
                import subprocess
                kiwix_dir = os.path.expanduser("~/Kiwix")
                lib_path = os.path.expanduser("~/kiwix_english.xml")
                # Rebuild english library
                result = subprocess.run(
                    ["/usr/local/bin/kiwix-manage", lib_path, "add"] + 
                    [os.path.join(kiwix_dir, f) for f in os.listdir(kiwix_dir) 
                     if f.lower().endswith('.zim') and '_en_' in f],
                    capture_output=True, text=True, timeout=60
                )
                # Restart kiwix-serve
                subprocess.run(["killall", "kiwix-serve"], capture_output=True)
                import time; time.sleep(1)
                subprocess.Popen(
                    ["/usr/local/bin/kiwix-serve", "--library", lib_path, "--port", "8080"],
                    stdout=open("/tmp/kiwix.log","w"), stderr=subprocess.STDOUT
                )
                self._json({"ok": True, "message": "Library refreshed and kiwix-serve restarted!"})
            except Exception as e:
                self._json({"ok": False, "error": str(e)})
        elif parsed.path == "/list-videos":
            self._json({"library": get_video_library()})
        elif parsed.path == "/video":
            path = unquote(params.get("path",[""])[0])
            if not path: path = unquote(params.get("name",[""])[0])
            full_path = os.path.join(VIDEO_DIR, path)
            exts = ('.mov','.mp4','.m4v','.avi','.mkv')
            if os.path.exists(full_path) and full_path.lower().endswith(exts):
                try:
                    size = os.path.getsize(full_path)
                    ext = full_path.lower().split(".")[-1]
                    mime = "video/quicktime" if ext=="mov" else "video/mp4"
                    self.send_response(200)
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(size))
                    self.send_header("Accept-Ranges", "bytes")
                    self.end_headers()
                    with open(full_path,"rb") as f:
                        while True:
                            chunk = f.read(65536)
                            if not chunk: break
                            try: self.wfile.write(chunk)
                            except: break
                except: self.send_response(500); self.end_headers()
            else: self.send_response(404); self.end_headers()
        elif parsed.path == "/image":
            path = unquote(params.get("path",[""])[0])
            full_path = os.path.join(VIDEO_DIR, path)
            if os.path.exists(full_path) and full_path.lower().endswith(('.jpg','.jpeg','.png','.gif','.webp','.heic')):
                try:
                    ext = full_path.lower().split(".")[-1]
                    mime_map = {"jpg":"image/jpeg","jpeg":"image/jpeg","png":"image/png","gif":"image/gif","webp":"image/webp","heic":"image/heic"}
                    mime = mime_map.get(ext, "image/jpeg")
                    size = os.path.getsize(full_path)
                    self.send_response(200)
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(size))
                    self.end_headers()
                    with open(full_path,"rb") as f:
                        self.wfile.write(f.read())
                except: self.send_response(500); self.end_headers()
            else: self.send_response(404); self.end_headers()

        elif parsed.path == "/upload-image":
            try:
                ct = self.headers.get("Content-Type","")
                length = int(self.headers.get("Content-Length",0))
                body = self.rfile.read(length)
                folder = unquote(params.get("folder",[""])[0])
                boundary = ct.split("boundary=")[-1].encode()
                parts = body.split(b"--" + boundary)
                filename = file_bytes = None
                for part in parts:
                    if b"filename=" in part:
                        header, _, file_content = part.partition(b"\r\n\r\n")
                        hstr = header.decode("utf-8", errors="ignore")
                        for line in hstr.split("\r\n"):
                            if "filename=" in line:
                                filename = line.split('filename="')[-1].rstrip('"').strip()
                        if filename and file_content:
                            file_bytes = file_content.rstrip(b"\r\n")
                if filename and file_bytes:
                    save_folder = os.path.join(VIDEO_DIR, folder) if folder else VIDEO_DIR
                    os.makedirs(save_folder, exist_ok=True)
                    save_path = os.path.join(save_folder, filename)
                    with open(save_path, "wb") as f: f.write(file_bytes)
                    self._json({"success": True, "filename": filename})
                else:
                    self._json({"success": False, "error": "No file received"})
            except Exception as e:
                self._json({"success": False, "error": str(e)})

        elif parsed.path == "/ask-free":
            question = params.get("q",[""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for token in ask_ollama_free(question):
                try: self.wfile.write(token.encode("utf-8")); self.wfile.flush()
                except: break

        elif parsed.path == "/ask":
            question = params.get("q",[""])[0]
            url      = unquote(params.get("url",[""])[0])
            title    = unquote(params.get("title",[""])[0])
            article  = fetch_article(url)
            if article:
                stype = "document" if url.startswith("local://") else "kiwix"
                col = DOCS_COLLECTION if stype=="document" else COLLECTION
                threading.Thread(target=store_in_qdrant,
                    args=(url,title,article,col,stype), daemon=True).start()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for token in ask_ollama_stream(question, article, title):
                try: self.wfile.write(token.encode("utf-8")); self.wfile.flush()
                except: break
        else: self.send_response(404); self.end_headers()

    def do_POST(self):
        if self.path == "/upload-zim":
            try:
                ct = self.headers.get("Content-Type","")
                length = int(self.headers.get("Content-Length",0))
                body = self.rfile.read(length)
                boundary = ct.split("boundary=")[-1].encode()
                parts = body.split(b"--" + boundary)
                filename = file_bytes = None
                for part in parts:
                    if b"filename=" in part:
                        header, _, file_content = part.partition(b"\r\n\r\n")
                        hstr = header.decode("utf-8", errors="ignore")
                        for line in hstr.split("\r\n"):
                            if "filename=" in line:
                                filename = line.split('filename="')[-1].rstrip('"').strip()
                        if filename and file_content:
                            file_bytes = file_content.rstrip(b"\r\n")
                if filename and file_bytes and filename.lower().endswith('.zim'):
                    kiwix_dir = os.path.expanduser("~/Kiwix")
                    save_path = os.path.join(kiwix_dir, filename)
                    with open(save_path, "wb") as f: f.write(file_bytes)
                    self._json({"success": True, "filename": filename, 
                               "message": f"Saved {filename} to ~/Kiwix/"})
                else:
                    self._json({"success": False, "error": "Not a valid .zim file"})
            except Exception as e:
                self._json({"success": False, "error": str(e)})
            return

        if self.path.startswith("/upload"):
            # Get folder from query string if present
            parsed_post = urlparse(self.path)
            post_params = parse_qs(parsed_post.query)
            upload_subfolder = unquote(post_params.get("folder",[""])[0])
        if self.path.startswith("/upload"):
            try:
                ct = self.headers.get("Content-Type","")
                length = int(self.headers.get("Content-Length",0))
                body = self.rfile.read(length)
                boundary = ct.split("boundary=")[-1].encode()
                parts = body.split(b"--" + boundary)
                filename = file_bytes = None
                for part in parts:
                    if b"filename=" in part:
                        header, _, content = part.partition(b"\r\n\r\n")
                        hstr = header.decode("utf-8", errors="ignore")
                        for line in hstr.split("\r\n"):
                            if "filename=" in line:
                                filename = line.split('filename="')[-1].rstrip('"').strip()
                        if filename and content:
                            file_bytes = content.rstrip(b"\r\n")
                if filename and file_bytes:
                    save_folder = os.path.join(UPLOAD_DIR, upload_subfolder) if upload_subfolder else UPLOAD_DIR
                    os.makedirs(save_folder, exist_ok=True)
                    with open(os.path.join(save_folder, filename),"wb") as f: f.write(file_bytes)
                    text = extract_text(filename, file_bytes)
                    if text and not text.startswith("["):
                        ensure_collection(DOCS_COLLECTION)
                        doc_id = f"local://{upload_subfolder}/{filename}" if upload_subfolder else f"local://{filename}"
                        store_in_qdrant(doc_id, filename, text, DOCS_COLLECTION, "document")
                        self._json({"success": True, "folder": upload_subfolder})
                    else: self._json({"success": False, "error": "Could not extract text"})
                else: self._json({"success": False, "error": "No file received"})
            except Exception as e: self._json({"success": False, "error": str(e)})
        else: self.send_response(404); self.end_headers()

    def _respond(self, code, ct, body):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data):
        self._respond(200, "application/json", json.dumps(data).encode())


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print("\n" + "="*60)
    print("  Kiwix x Ollama x Qdrant — Full Offline AI Assistant")
    print("="*60)
    print(f"\n  Upload folder: {UPLOAD_DIR}")
    print(f"  Video folder:  {VIDEO_DIR}")
    print(f"\n  Checking services...\n")
    for url, label, hint in [
        (KIWIX_URL, "Kiwix", "run: kiwix-serve --port 8080 ~/Kiwix/*.zim"),
        (f"{OLLAMA_URL}/api/tags", "Ollama", "open from Applications"),
        (f"{QDRANT_URL}/collections", "Qdrant", "run: qdrant &")
    ]:
        try: requests.get(url, timeout=4); print(f"  OK  {label}")
        except: print(f"  ERR {label} -- {hint}")
    ensure_collection(COLLECTION)
    ensure_collection(DOCS_COLLECTION)
    counts = get_indexed_counts()
    library = get_video_library()
    total_videos = sum(f["count"] for f in library)
    print(f"  OK  Index  ({counts['kiwix']} kiwix + {counts['docs']} docs)")
    print(f"  OK  Videos ({total_videos} in {len(library)} folders)")
    print(f"\n  Opening browser at http://localhost:{PORT}")
    print(f"  Press Ctrl+C to stop\n")
    threading.Timer(1.2, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()
    server = HTTPServer(("localhost", PORT), Handler)
    try: server.serve_forever()
    except KeyboardInterrupt:
        print("\n\n  Goodbye!\n")
        server.shutdown()

if __name__ == "__main__":
    main()
