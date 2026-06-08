# PPT Narrator

Upload a `.pptx`, get back a narrated version: an AI drafts a spoken script for
each slide (using both its text and a rendered image, so it can describe charts
and photos), you review/edit the scripts, then it generates per-slide audio and
produces two outputs — a downloadable `.pptx` with the narration embedded
(auto-advancing per slide) and a browser-based player.

## One-time setup

```bash
brew install --cask libreoffice   # provides the `soffice` CLI used to render slides to images

cd ppt-narrator
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# edit .env and add your OPENAI_API_KEY
```

## Run

```bash
source venv/bin/activate
uvicorn app.main:app --reload
```

Open http://localhost:8000, upload a `.pptx`, review the drafted narration,
then download the narrated deck or open the web player.
