"""Build a self-contained HTML page that plays each slide image with its narration clip."""
import json
import shutil
from pathlib import Path

_PLAYER_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Narrated Presentation</title>
<style>
  body { margin: 0; background: #111; color: #eee; font-family: system-ui, sans-serif;
         display: flex; flex-direction: column; align-items: center; min-height: 100vh; justify-content: center; }
  #topbar { position: fixed; top: 0; left: 0; padding: .75rem 1rem; }
  #topbar a { color: #9cf; text-decoration: none; font-size: .9rem; }
  #topbar a:hover { text-decoration: underline; }
  #slide { max-width: 90vw; max-height: 70vh; box-shadow: 0 4px 24px rgba(0,0,0,.5); }
  #controls { margin-top: 1rem; display: flex; flex-wrap: wrap; gap: .75rem; align-items: center; justify-content: center; max-width: 90vw; }
  #seekRow { margin-top: .5rem; display: flex; gap: .5rem; align-items: center; width: 90vw; max-width: 700px; }
  #seek { flex: 1; }
  #time { font-variant-numeric: tabular-nums; font-size: .85rem; color: #aaa; min-width: 7em; text-align: right; }
  button, select { background: #333; color: #eee; border: 1px solid #555; border-radius: 6px;
           padding: .5rem 1rem; cursor: pointer; font-size: 1rem; }
  button:hover { background: #444; }
  #counter { font-variant-numeric: tabular-nums; }
  label { font-size: .9rem; color: #ccc; display: flex; align-items: center; gap: .35rem; cursor: pointer; }
  #thumbStrip { margin-top: 1rem; display: none; flex-wrap: wrap; gap: .5rem; max-width: 90vw;
                justify-content: center; max-height: 22vh; overflow-y: auto; padding: .5rem; }
  #thumbStrip.open { display: flex; }
  #thumbStrip img { width: 120px; border: 2px solid transparent; border-radius: 4px; cursor: pointer;
                    opacity: .6; display: block; }
  #thumbStrip img:hover { opacity: 1; }
  #thumbStrip img.active { border-color: #9cf; opacity: 1; }
</style>
</head>
<body>
  <div id="topbar"><a href="__RESULT_URL__">&larr; Back to results</a></div>
  <img id="slide" alt="Current slide">
  <audio id="narration"></audio>
  <div id="seekRow">
    <input type="range" id="seek" min="0" max="100" value="0" step="0.1">
    <span id="time">0:00 / 0:00</span>
  </div>
  <div id="controls">
    <button id="prev">&laquo; Prev</button>
    <button id="playPause">Start</button>
    <button id="replay">Replay slide</button>
    <span id="counter"></span>
    <button id="next">Next &raquo;</button>
    <button id="toggleThumbs">Slides</button>
    <select id="speed">
      <option value="0.75">0.75x</option>
      <option value="1" selected>1x</option>
      <option value="1.25">1.25x</option>
      <option value="1.5">1.5x</option>
    </select>
    <label><input type="checkbox" id="autoAdvance" checked> Auto-advance</label>
    <button id="fullscreen">Fullscreen</button>
  </div>
  <div id="thumbStrip"></div>
<script>
  const SLIDES = __SLIDES_JSON__;
  const img = document.getElementById('slide');
  const audio = document.getElementById('narration');
  const counter = document.getElementById('counter');
  const playPauseBtn = document.getElementById('playPause');
  const seek = document.getElementById('seek');
  const time = document.getElementById('time');
  const speed = document.getElementById('speed');
  const autoAdvance = document.getElementById('autoAdvance');
  const thumbStrip = document.getElementById('thumbStrip');
  const toggleThumbsBtn = document.getElementById('toggleThumbs');
  let current = 0;
  let seeking = false;

  function fmtTime(seconds) {
    if (!isFinite(seconds)) return '0:00';
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return `${m}:${s.toString().padStart(2, '0')}`;
  }

  function highlightThumb() {
    thumbStrip.querySelectorAll('img').forEach((el, i) => {
      el.classList.toggle('active', i === current);
    });
  }

  function show(index, autoplay) {
    current = Math.max(0, Math.min(index, SLIDES.length - 1));
    const slide = SLIDES[current];
    img.src = slide.image;
    audio.src = slide.audio;
    counter.textContent = `Slide ${current + 1} / ${SLIDES.length}`;
    seek.value = 0;
    time.textContent = '0:00 / 0:00';
    highlightThumb();
    if (autoplay) {
      audio.play();
    }
  }

  audio.addEventListener('play', () => { playPauseBtn.textContent = 'Pause'; });
  audio.addEventListener('pause', () => { playPauseBtn.textContent = 'Play'; });
  audio.addEventListener('ended', () => {
    playPauseBtn.textContent = 'Play';
    if (autoAdvance.checked && current < SLIDES.length - 1) show(current + 1, true);
  });

  audio.addEventListener('loadedmetadata', () => {
    seek.max = audio.duration || 0;
    time.textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(audio.duration)}`;
  });
  audio.addEventListener('timeupdate', () => {
    if (!seeking) seek.value = audio.currentTime;
    time.textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(audio.duration)}`;
  });
  seek.addEventListener('input', () => {
    seeking = true;
    audio.currentTime = parseFloat(seek.value);
    time.textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(audio.duration)}`;
  });
  seek.addEventListener('change', () => { seeking = false; });

  playPauseBtn.addEventListener('click', () => {
    if (audio.paused) audio.play();
    else audio.pause();
  });

  document.getElementById('replay').addEventListener('click', () => {
    audio.currentTime = 0;
    audio.play();
  });

  document.getElementById('prev').addEventListener('click', () => show(current - 1, true));
  document.getElementById('next').addEventListener('click', () => show(current + 1, true));

  speed.addEventListener('change', () => { audio.playbackRate = parseFloat(speed.value); });

  toggleThumbsBtn.addEventListener('click', () => { thumbStrip.classList.toggle('open'); });

  document.getElementById('fullscreen').addEventListener('click', () => {
    if (!document.fullscreenElement) {
      (document.documentElement.requestFullscreen || document.documentElement.webkitRequestFullscreen)
        .call(document.documentElement);
    } else {
      (document.exitFullscreen || document.webkitExitFullscreen).call(document);
    }
  });

  SLIDES.forEach((slide, index) => {
    const thumb = document.createElement('img');
    thumb.src = slide.image;
    thumb.alt = `Slide ${index + 1}`;
    thumb.addEventListener('click', () => show(index, true));
    thumbStrip.appendChild(thumb);
  });

  show(0, false);
</script>
</body>
</html>
"""


def build_player(png_paths, clips, out_dir, result_url):
    """Copy slide images + audio clips into out_dir and write index.html.

    `result_url` is the path back to the job's result page (e.g. /result/{job_id}),
    rendered as a back-link in the player.

    Returns the path to the generated index.html.
    """
    out_dir = Path(out_dir)
    media_dir = out_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    slides = []
    for index, (png_path, clip) in enumerate(zip(png_paths, clips)):
        image_name = f"slide_{index:03d}.png"
        audio_name = f"slide_{index:03d}.mp3"
        shutil.copy(png_path, media_dir / image_name)
        shutil.copy(clip["path"], media_dir / audio_name)
        slides.append({"image": f"media/{image_name}", "audio": f"media/{audio_name}"})

    html = (_PLAYER_TEMPLATE
            .replace("__SLIDES_JSON__", json.dumps(slides))
            .replace("__RESULT_URL__", result_url))
    index_path = out_dir / "index.html"
    index_path.write_text(html, encoding="utf-8")
    return index_path
