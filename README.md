# MotionStudio HTML Renderer

A standalone HTML/CSS/JavaScript to MP4 renderer.

It uses:
- Python
- Playwright and Chromium
- FFmpeg
- Edge-TTS for optional narration

The renderer preserves HTML-authored motion and supports deterministic
time-seeking through the engine's motion timeline interface.

## Output

- Vertical video: 1080x1920
- Frame rate: 30 FPS
- MP4: H.264 video with AAC audio
- Default Arabic voice: ar-KW-NouraNeural
- Default English voice: en-US-AriaNeural

## GitHub Actions rendering

1. Put your HTML file inside `input/`.
2. Commit and push it.
3. Open the Actions tab.
4. Select **MotionStudio HTML Render**.
5. Select **Run workflow**.
6. Enter the HTML path, for example `input/episode.html`.
7. Choose whether to disable narration.
8. Download the generated MP4 from the workflow artifact.

The workflow only renders and uploads an artifact.
It does not publish to YouTube, Facebook, Telegram, or other services.

## Local installation on Ubuntu

Install system dependencies:

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-venv ffmpeg \
  fontconfig fonts-dejavu-core fonts-noto-core fonts-noto-extra fonts-noto-cjk
```

Create an environment and install Python packages:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install --with-deps chromium
```

Render:

```bash
.venv/bin/python engine/html_motion_engineT.py \
  templates/sample_template.html \
  --out output/video.mp4
```

Disable TTS:

```bash
.venv/bin/python engine/html_motion_engineT.py \
  templates/sample_template.html \
  --no-tts \
  --out output/video.mp4
```

Inspect the render plan:

```bash
.venv/bin/python engine/html_motion_engineT.py \
  templates/sample_template.html --plan
```

## HTML motion interface

The engine detects scene elements and narration metadata.
Existing HTML pages can define their own motion timeline.
The engine's default Arabic and English voices can be overridden
through the HTML motion metadata supported by the engine.

## Security

Never commit API keys, bot tokens, passwords, private credentials,
or personal account configuration files.

This repository is a renderer only. It contains no publishing credentials
or social account integrations.
