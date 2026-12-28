# Outlier Vault

Free ($0/mo), local-first viral content research & LinkedIn second-brain engine for **Obsidian + Antigravity + Gemini Flash**.

All generated Markdown content lives in `~/llm-wiki/linkedin/` (configurable via `WIKI_LINKEDIN_DIR` in `.env`).

## Quick Start

1. **Copy `.env.example` to `.env`** and add any free-tier keys you want:
   ```bash
   cp .env.example .env
   ```
   - `GEMINI_API_KEY` (Google AI Studio free tier — optional, enables automatic hook/structure analysis)
   - `YOUTUBE_API_KEY` (YouTube Data API v3 free tier — 10,000 units/day)
   - `APIFY_API_TOKEN` (Apify `$5/mo` free credits — optional, for LinkedIn & X creator watchlists)
   - *(Reddit, Substack/RSS, and the Chrome clipper work with zero API keys.)*

2. **Initialize the wiki workspace** (safe to re-run; never overwrites existing files):
   ```bash
   .venv/bin/outlier-vault init
   ```

3. **Load the Chrome Extension** (for 1-click clipping + LinkedIn Saved Posts batch import):
   - Open `chrome://extensions` in Chrome
   - Enable **Developer mode**
   - Click **Load unpacked** and select `outlier-vault/extension/`
   - Start the local clipper server:
     ```bash
     .venv/bin/outlier-vault serve
     ```
   - Visit any LinkedIn post, X post, YouTube video, or `https://www.linkedin.com/my-items/saved-posts/` and click **Outlier Vault Clipper** (or press `Alt+Shift+E`).

4. **Edit `~/llm-wiki/linkedin/watchlists.yaml`** to add your YouTube channels, subreddits, Substack RSS feeds, and LinkedIn/X creators, then run:
   ```bash
   .venv/bin/outlier-vault sweep --platform reddit
   .venv/bin/outlier-vault sweep --platform substack
   .venv/bin/outlier-vault sweep --platform youtube
   .venv/bin/outlier-vault sweep --platform linkedin --dry-run   # preview before spending Apify credits
   .venv/bin/outlier-vault analyze --pending --limit 20          # analyze un-analyzed clips with Gemini Flash
   ```

## Optional: Auto-Start with `systemd --user`

Update `/path/to/outlier-vault` in the unit files under `systemd/` to your clone path, then:

```bash
mkdir -p ~/.config/systemd/user
cp systemd/*.service systemd/*.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now outlier-vault-clipper.service
systemctl --user enable --now outlier-vault-sweep-free.timer
# Optional (only after adding APIFY_API_TOKEN & watchlist profiles):
# systemctl --user enable --now outlier-vault-sweep-apify.timer
```
