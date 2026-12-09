# MotionStudio HTML Renderer

A standalone HTML/CSS/JavaScript to MP4 renderer.

It uses:
- Python
- Playwright and Chromium
- FFmpeg
- Edge-TTS for optional public/demo narration
- A private XTTS adapter when rendering jobs from the private YouTube Automation Factory

## Output

- Vertical video: 1080x1920
- Frame rate: 30 FPS
- MP4: H.264 video with AAC audio
- Private factory renders use the existing Arabic and English cloned XTTS-v2 voices.

## Recommended: render private factory jobs on the public runner

The public repository supplies the GitHub-hosted runner, Chromium and FFmpeg. The HTML source, XTTS adapter, cloned voice samples and final MP4 are checked out from or stored in the **private** repository. No HTML or MP4 artifact is uploaded to this public repository.

### One-time secret setup

In **MotionStudio-HTML-Renderer → Settings → Secrets and variables → Actions**, add:

1. `PRIVATE_FACTORY_READ_TOKEN`: a fine-grained token with **Contents: Read-only** access to `YouTube-Automation-Factory`.
2. `PRIVATE_FACTORY_WRITE_TOKEN`: a separate fine-grained token with **Contents: Read and write** access to `YouTube-Automation-Factory`. It is used only to create a private release and upload the rendered MP4.

Keep both tokens as Actions secrets. Never put them in files, workflow inputs, commits, or logs. Only run this workflow from the default branch after reviewing changes to the public workflow, because the workflow can access these secrets.

### Run a private render

1. In the private factory, place the HTML job at `jobs/<job_id>/input.html` on the `render-jobs` branch. Keep any relative assets beside the HTML or in the same checked-out job tree.
2. Open **MotionStudio-HTML-Renderer → Actions → Private Factory HTML Render (XTTS)**.
3. Select **Run workflow**.
4. Enter the job ID, the jobs branch (normally `render-jobs`), and the private factory code ref (normally `audit-hardening-2026-12`).
5. Leave **no_tts** disabled to use the existing private Arabic/English cloned XTTS voices.
6. When the run succeeds, open the private `YouTube-Automation-Factory` repository → **Releases**. The MP4 is attached to a private release named `MotionStudio render <job_id>`.

The workflow does not upload source HTML, cloned voice files, logs, or MP4 artifacts to the public repository. It does not call Telegram, YouTube, Facebook, or any publishing service. The runner is GitHub-hosted and temporary; the render itself runs there, while the final file is saved only as a release asset in the private factory.

### Required token permissions

Use two separate fine-grained tokens, both restricted to the single private factory repository:
- Read token: Contents — Read-only.
- Write token: Contents — Read and write.

The write token is necessary because the public runner cannot use the private repository's `GITHUB_TOKEN` to write to a different repository.

## Public/demo rendering (public input only)

For HTML that you explicitly intend to make public, put the file inside `input/`, commit it, then run **MotionStudio HTML Render** and download the public workflow artifact. Do not place private episodes, account data, voice samples, or credentials in this public repository.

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

The engine detects scene elements and narration metadata. Existing HTML pages can define their own motion timeline. The engine's default Arabic and English voices can be overridden through the HTML motion metadata supported by the engine.

## Security

Never commit API keys, bot tokens, passwords, private credentials, or personal account configuration files. The private render workflow uses GitHub Actions secrets and a private release destination.
