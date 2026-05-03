# KiwixAI 🧠📚

**A fully offline AI assistant for Mac — powered by Kiwix, Ollama and Qdrant**

> Everything local. Everything offline. Everything yours.

KiwixAI turns your offline Kiwix library into a searchable, AI-powered knowledge base — completely free, completely private, and completely offline. No internet required. No subscriptions. No data leaving your computer.

---

## ✨ Features<img width="1710" height="1066" alt="JIC-VIDS" src="https://github.com/user-attachments/assets/536154a8-053b-4d90-bd07-51dc1916ce36" />


- 🔍 **Smart Search** — searches your entire Kiwix 
ZIM library and answers with AI
- 🧠 **Semantic Search** — finds articles by meaning, not just keywords<img width="1710" height="1061" alt="JIC-SEARCH-02" src="https://github.com/user-attachments/assets/9fb2c899-4255-4ad6-ba71-05fdf0030063" />
<img width="1712" height="1067" alt="JIC-SEARCH" src="https://github.com/user-attachments/assets/ec52bbdb-6adb-4406-a6f0-9e06bd666d6b" />
- 🔀 **Combined Mode** — Kiwix results + free Ollama answer simultaneously
- 💬 **Free Answer** — ask Ollama anything from its own training knowledge
- 📚 **My Library** — browse and m

<img width="1717" height="1068" alt="JIC-LIBRARIES" src="https://github.com/user-attachments/assets/fd85ef75-c76d-48fc-888a-4985d7873556" />
anage all your ZIM files by category
- 📄 **My Documents** — upload and AI-search your o![Uploading Screenshot 2026-05-03 at 6.34.05 PM.png…]()
wn PDFs, Word docs, text files<img width="1712" height="1068" alt="JIC-DOCS" src="https://github.com/user-attachments/assets/959c9d87-f994-4edc-9dca-1336536fd144" />
- 🎬 **Prepper Videos** — organize and play local videos with image galleries
- 🖼️ **Image Upload** — add images to any video folder with lightbox viewer
- ⟳ **One-click restart** — rebuilds Kiwix library and restarts services automatically
<img width="1710" height="1066" alt="JIC-VIDS" src="https://github.com/user-attachments/assets/00468fb6-2eb3-4e7c-9c94-6e1a6c5105aa" />
<img width="1716" height="1035" alt="JIC-VIDS-02" src="https://github.com/user-attachments/assets/8d4a9967-ae83-42fe-84ba-11ebefe5a20a" />
<img width="1711" height="1067" alt="JIC-VIDS-03" src="https://github.com/user-attachments/assets/13391851-8d02-48dd-8699-9eb2a3e84565" />
---

## 🖥️ Requirements

- **Mac** with macOS 12 or later (Apple Silicon M1/M2/M3 recommended)
- **16GB RAM minimum** (32GB recommended for large ZIM libraries)
- **Homebrew** — [brew.sh](https://brew.sh)
- **Python 3.10+** via Homebrew
- **Ollama** — [ollama.com](https://ollama.com)
- **Kiwix ZIM files** — [kiwix.org/en/download](https://kiwix.org/en/download) or [Zimit](https://youzim.it)

---

## 📦 Installation

### Step 1 — Install Homebrew
```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

### Step 2 — Install Python
```bash
brew install python3
```

### Step 3 — Install Python packages
```bash
pip3 install requests beautifulsoup4 pymupdf python-docx --break-system-packages
```

### Step 4 — Install Ollama
Download from [ollama.com](https://ollama.com) and open it from Applications.

Then pull the required models:
```bash
ollama pull llama3
ollama pull nomic-embed-text
```

### Step 5 — Install Kiwix-serve and Qdrant
```bash
# Kiwix-serve
brew install kiwix-tools

# Qdrant
brew install qdrant
```

### Step 6 — Download ZIM files
Download ZIM files from [kiwix.org](https://kiwix.org/en/download) and place them in:
```
~/Kiwix/
```

### Step 7 — Build your library file
```bash
kiwix-manage ~/kiwix_english.xml add ~/Kiwix/*_en_*.zim
```

### Step 8 — Download the app
Save `kiwix_ai.py` to your Downloads folder.

### Step 9 — Create startup script
Save `start_kiwix_ai.sh` to your Home folder, then make it executable:
```bash
chmod +x ~/start_kiwix_ai.sh
```

Create `StartKiwixAI.command` in your Home folder containing:
```bash
bash ~/start_kiwix_ai.sh
```

Make it executable:
```bash
chmod +x ~/StartKiwixAI.command
```

---

## 🚀 Running the App

1. Open **Ollama** from Applications
2. Double-click **StartKiwixAI.command** from your Home folder
3. Browser opens automatically at `http://localhost:9090`

That's it! 🎉

---

## 📁 Folder Structure

```
~/Kiwix/               ← Your ZIM files go here
~/KiwixUploads/        ← Your uploaded documents (auto-created)
│   ├── first-aid/     ← Create subfolders to organize docs
│   ├── gardening/
│   └── recipes/
~/Kiwix/prepper vids/  ← Your local videos go here
│   ├── First Aid/
│   ├── Gardening/
│   └── Recipes/
```

---

## 🔍 How Search Works

| Mode | Description |
|------|-------------|
| **Smart Search** | Searches Kiwix directly + semantic index. Best for most queries. |
| **Combined** | Shows Kiwix results AND a free Ollama answer simultaneously. |
| **Free Answer** | Ollama answers from its own training knowledge. No Kiwix needed. |

**Tip:** The semantic index grows smarter as you use it. Every article you open gets indexed, making future searches more relevant to YOUR interests.

---

## 📚 Adding New ZIM Files

**Small files (under 500MB):**
Go to **My Library** tab → drop the ZIM file into the upload zone → click **Refresh Library**

**Large files:**
1. Drop the ZIM file into `~/Kiwix/` in Finder
2. Go to **My Library** tab
3. Click **Refresh Library**

---

## 🎬 Video Library

Place video folders inside `~/Kiwix/prepper vids/`:
- Subfolders are auto-detected and color-coded by topic
- Supported formats: `.mov`, `.mp4`, `.m4v`, `.avi`, `.mkv`
- Add images to any folder — they appear in a gallery below the videos
- Search across all folders and tags instantly

---

## 📄 My Documents

Upload documents through the **My Documents** tab:
- Supported: PDF, Word (.docx), Text (.txt), Markdown (.md), CSV
- Create subfolders in `~/KiwixUploads/` in Finder to organize by topic
- Folders are auto-detected and color-coded
- Click **Ask AI** on any document to query it with Ollama

---

## ⚙️ Troubleshooting

**Search returns no results:**
- Make sure Kiwix-serve is running (check top bar — kiwix count should be > 0)
- Try shorter keywords (1-3 words work best)
- Click **⟳ reset index** in the top right to clear stale results

**0 kiwix shown in top bar:**
- Kiwix-serve isn't running — restart with StartKiwixAI.command

**App won't start:**
- Make sure the filename in `start_kiwix_ai.sh` matches your downloaded file
- Run: `cat ~/start_kiwix_ai.sh` to verify

**ZIM files not loading:**
- Make sure you ran `kiwix-manage` to build the library XML file
- Only English ZIM files work reliably (files with `_en_` in the name)

---

## 🛠️ Built With

- [Kiwix](https://kiwix.org) — Offline knowledge library
- [Ollama](https://ollama.com) — Local AI models (llama3, nomic-embed-text)
- [Qdrant](https://qdrant.tech) — Vector database for semantic search
- Python 3 — Web server and backend logic
- Vanilla HTML/CSS/JavaScript — No frameworks, no dependencies

---

## 🌱 Roadmap

- [ ] Settings tab for editing categories in-app
- [ ] Whisper audio transcription for videos
- [ ] Video + Kiwix article linking
- [ ] Notes on videos and articles
- [ ] Bookmarks for favorite articles
- [ ] Windows/Linux support

---

## 🤝 Contributing

Contributions welcome! This project is designed to be:
- **Simple** — one Python file, no build system
- **Offline-first** — everything runs locally
- **Cross-community** — useful for preppers, researchers, educators, anyone offline

Feel free to open an Issue or Pull Request.

---

## 📄 License

MIT License — free to use, modify and share.

---

*Built for the off-grid and prepper community. Runs entirely on your Mac. No cloud. No subscriptions. No tracking.*
