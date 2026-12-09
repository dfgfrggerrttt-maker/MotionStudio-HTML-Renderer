#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
html_motion_engineT.py
======================
Standalone HTML -> MP4 motion-graphics engine (Termux / Linux).

  * Reads scenes, narration text, images and design from an HTML file you pass.
  * No video content is hard-coded in this script.
  * Narration: edge-tts (default voice ar-KW-NouraNeural), generated on every run.
  * Frames: Chromium via Playwright (deterministic, time-seeked animations).
  * Encode: FFmpeg -> vertical 1080x1920 @ 30fps H.264 + AAC MP4.

Usage:
    python html_motion_engineT.py                 # asks for the HTML path
    python html_motion_engineT.py my_video.html
    python html_motion_engineT.py my.html --preview          # fast low-res test
    python html_motion_engineT.py my.html --plan             # only show scene plan
    python html_motion_engineT.py --check                    # environment doctor
"""
import argparse
import asyncio
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_HTML = Path(os.environ.get(
    "HTML_ENGINE_TEMPLATE", str(PROJECT_DIR / "templates" / "sample_template.html")
)).expanduser()
OUTPUT_DIR = Path(os.environ.get("HTML_ENGINE_OUTPUT_DIR", str(PROJECT_DIR / "output"))).expanduser()
WORK_DIR = Path(os.environ.get("HTML_ENGINE_WORK_DIR", str(PROJECT_DIR / "work"))).expanduser()

# Fallback defaults (technical settings only - never content).
DEF_VOICE = "ar-KW-NouraNeural"
DEF_EN_VOICE = "en-US-AriaNeural"
DEF_RATE = "+0%"
DEF_HOLD = 0.6          # seconds of silence after narration ends
DEF_SCENE_SECONDS = 3.0  # scene length when it has no narration
DEF_FPS = 30
DEF_SIZE = (1080, 1920)
DEF_DESIGN = (1080, 1920)  # viewport size the HTML is designed for

CHROMIUM_ARGS = [
    "--no-sandbox",
    "--disable-gpu",
    "--disable-dev-shm-usage",
    "--hide-scrollbars",
    "--force-color-profile=srgb",
    "--font-render-hinting=none",
]


AUTO_PREP_JS = """() => {
  const selector = '.scene, [data-scene]';
  const candidates = [...document.querySelectorAll(
    'main > section, body > section, main > article, body > article'
  )];
  // Keep explicitly marked scenes and fill only unmarked sibling sections.
  const unmarked = candidates.filter(el => !el.closest(selector));
  if (unmarked.length) {
    unmarked.forEach(el => el.setAttribute('data-scene', ''));
  } else if (!document.querySelector(selector)) {
    const root = document.querySelector('main') || document.body;
    root.setAttribute('data-scene', '');
  }
}"""

AUTO_DESIGN_CSS = """
html, body { width:100%; height:100%; margin:0; }
body { box-sizing:border-box; overflow:hidden; padding:7%; display:flex; align-items:stretch; justify-content:center; background:#111827; color:#f9fafb; font-family:Inter,Arial,sans-serif; direction:inherit; }
body > main, body > article, body > section, main { box-sizing:border-box; width:100%; height:100%; min-height:100%; }
[data-scene], .scene { box-sizing:border-box; width:100%; height:100%; min-height:100%; padding:6%; display:flex; flex-direction:column; justify-content:center; align-items:stretch; gap:2.2%; overflow:hidden; border-radius:2.5%; background:linear-gradient(145deg,#1f2937,#111827); box-shadow:0 24px 70px rgba(0,0,0,.28); }
h1 { margin:0 0 .25em; color:#fff; font-size:clamp(34px,6.2vw,76px); line-height:1.08; font-weight:800; }
h2,h3,h4 { margin:.2em 0; color:#f3f4f6; line-height:1.15; font-weight:750; }
p, li, blockquote { color:#d1d5db; font-size:clamp(18px,2.8vw,34px); line-height:1.45; }
img, svg { max-width:100%; height:auto; object-fit:contain; }
button, a { font:inherit; }
"""

AUTO_MOTION_CSS = """
[data-m-auto-motion] {
  animation-name: mAutoRise, mAutoExit;
  animation-duration: .72s, .42s;
  animation-timing-function: cubic-bezier(.16,1,.3,1), cubic-bezier(.7,0,.84,0);
  animation-delay: var(--m-entry-delay, 0s), var(--m-exit-delay, 9999s);
  animation-fill-mode: both, forwards;
  animation-play-state: paused, paused;
  will-change: transform, opacity;
}
@keyframes mAutoRise {
  0% { opacity: 0; transform: translate3d(0, 30px, 0) scale(.985); }
  72% { opacity: 1; transform: translate3d(0, -2px, 0) scale(1.006); }
  100% { opacity: 1; transform: translate3d(0, 0, 0) scale(1); }
}
@keyframes mAutoExit {
  0% { opacity: 1; transform: translate3d(0, 0, 0) scale(1); }
  100% { opacity: 0; transform: translate3d(0, -18px, 0) scale(.985); }
}
"""

AUTO_MOTION_JS = """() => {
  const scenes = [...document.querySelectorAll('.scene, [data-scene]')];
  const selector = 'h1,h2,h3,h4,p,li,img,figure,button,a,blockquote,[data-animate]';
  let total = 0;
  scenes.forEach(scene => {
    let sceneTotal = 0;
    let nodes = [...scene.querySelectorAll(selector)];
    nodes = nodes.filter(el => {
      if (el.closest('.narration,[data-role="narration"],narration')) return false;
      const cs = getComputedStyle(el);
      return cs.display !== 'none' && cs.visibility !== 'hidden' &&
        el.dataset.motion !== 'off' && !el.hasAttribute('data-motion-preserve');
    });
    if (!nodes.length) nodes = [...scene.children].filter(el =>
      !el.matches('script,style,link,meta,.narration,[data-role="narration"],narration'));
    let n = 0;
    nodes.forEach(el => {
      if (getComputedStyle(el).animationName !== 'none') return;
      el.setAttribute('data-m-auto-motion', '');
      el.style.setProperty('--m-entry-delay', (Math.min(n, 10) * 0.085) + 's');
      el.dataset.mAutoIndex = String(n);
      n++; total++; sceneTotal++;
    });
    scene.dataset.mAutoCount = String(sceneTotal);
  });
  return { scenes: scenes.length, animatedElements: total };
}"""

SCENE_SELECTOR = ".scene, [data-scene]"
NARRATION_SELECTOR = ".narration, [data-role='narration'], narration"


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def log(msg=""):
    print(msg, flush=True)


def die(msg, code=1):
    print(f"ERROR: {msg}", file=sys.stderr, flush=True)
    sys.exit(code)


def parse_size(s, what="size"):
    m = re.fullmatch(r"(\d+)[xX](\d+)", s.strip())
    if not m:
        die(f"bad {what} '{s}', expected WIDTHxHEIGHT e.g. 1080x1920")
    return int(m.group(1)), int(m.group(2))


ANDROID_NODE_PATCH = """Object.defineProperty(process, 'platform', {value: 'linux'});
try { require('os').platform = () => 'linux'; } catch (e) {}
"""


def setup_env():
    """Apply the Node platform shim only to Termux/Android, never ordinary Linux."""
    node = shutil.which("node")
    is_termux = bool(node and "com.termux" in node)
    is_android = sys.platform == "android"
    if is_termux and "PLAYWRIGHT_NODEJS_PATH" not in os.environ:
        os.environ["PLAYWRIGHT_NODEJS_PATH"] = node
    if not (is_termux or is_android):
        return
    patch = PROJECT_DIR / "_node_android_patch.js"
    if not patch.exists():
        patch.write_text(ANDROID_NODE_PATCH, encoding="utf-8")
    opts = os.environ.get("NODE_OPTIONS", "")
    if str(patch) not in opts:
        os.environ["NODE_OPTIONS"] = f"{opts} --require {patch}".strip()


def find_chromium(cli_path=None):
    cands = [cli_path, os.environ.get("CHROMIUM_PATH")]
    for n in ("chromium", "chromium-browser", "google-chrome",
              "google-chrome-stable", "chrome"):
        cands.append(shutil.which(n))
    prefix = os.environ.get("PREFIX", "")
    if prefix:
        cands += [f"{prefix}/bin/chromium", f"{prefix}/lib/chromium/chrome",
                  f"{prefix}/lib/chromium/chromium"]
    for c in cands:
        if c and Path(c).exists() and os.access(c, os.X_OK):
            return str(c)
    return None  # let Playwright use its own bundled browser if any


def need_tool(name):
    if not shutil.which(name):
        die(f"'{name}' not found in PATH. Install FFmpeg and ensure it is available on PATH.")


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def probe_duration(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)])
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise RuntimeError(f"ffprobe could not read duration of {path}: {r.stderr}")


def resolve_html(arg):
    # Use the fixed template when no HTML argument is supplied.
    if not arg:
        p = TEMPLATE_HTML
    else:
        arg = arg.strip().strip("'\\\"")
        p = Path(os.path.expanduser(arg))
        if p.is_dir():
            p = p / "index.html"

    if not p.is_file():
        die(f"HTML file not found: {p}")
    return p.resolve()


def unique_path(p):
    """Never overwrite: add _2, _3 ... if the file exists."""
    p = Path(p)
    if not p.exists():
        return p
    i = 2
    while True:
        q = p.with_name(f"{p.stem}_{i}{p.suffix}")
        if not q.exists():
            return q
        i += 1


async def launch(pw, exe):
    kw = {"headless": True, "args": CHROMIUM_ARGS}
    if exe:
        kw["executable_path"] = exe
    return await pw.chromium.launch(**kw)


# --------------------------------------------------------------------------
# JS injected into the page
# --------------------------------------------------------------------------
META_JS = """() => {
  const o = {};
  document.querySelectorAll('meta[name^="motion:"]').forEach(m => {
    o[m.getAttribute('name').slice(7)] = m.getAttribute('content');
  });
  return o;
}"""

SCENES_JS = """([sel, nsel]) => {
  const nodes = [...document.querySelectorAll(sel)];
  return nodes.map((el, i) => {
    let narr = el.getAttribute('data-narration');
    if (narr === null) {
      const n = el.querySelector(nsel);
      narr = n ? n.textContent : '';
    }
    const num = v => (v === undefined || v === '' ? null : parseFloat(v));
    return {
      index: i,
      narration: (narr || '').replace(/\\s+/g, ' ').trim(),
      minDuration: num(el.dataset.minDuration),
      duration: num(el.dataset.duration),
      hold: num(el.dataset.hold),
      voice: el.dataset.voice || '',
      rate: el.dataset.rate || '',
      lang: el.getAttribute('lang') || el.dataset.lang || '',
      autoElementCount: parseInt(el.dataset.mAutoCount || '0', 10)
    };
  });
}"""

INSTALL_JS = """([sel]) => {
  window.__mScene = (i, dur) => {
    window.__mDur = dur;
    document.querySelectorAll(sel).forEach((el, k) => {
      if (k === i) {
        el.style.setProperty('--scene-dur', String(dur));
        el.removeAttribute('data-m-off');
        const animated = [...el.querySelectorAll('[data-m-auto-motion]')];
        animated.forEach((node, index) => {
          const entryDelay = Math.min(index, 10) * 0.085;
          const lastEntryEnd = Math.min(Math.max(animated.length - 1, 0), 10) * 0.085 + 0.72;
          const exitDelay = lastEntryEnd + index * 1.5;
          node.style.setProperty('--m-exit-delay', exitDelay.toFixed(3) + 's');
        });
      } else {
        el.setAttribute('data-m-off', '1');
      }
    });
    return new Promise(r => requestAnimationFrame(() =>
      requestAnimationFrame(() => r(true))));
  };
  window.__mSeek = (t, i) => {
    let busy = false;
    for (const a of document.getAnimations()) {
      try {
        a.pause();
        a.currentTime = t * 1000;
        const end = a.effect ? a.effect.getComputedTiming().endTime : 0;
        if (end === Infinity || end > t * 1000) busy = true;
      } catch (e) {}
    }
    if (typeof window.motionSeek === 'function') {
      window.motionSeek(t, i, window.__mDur);
      busy = true;
    }
    return busy;
  };
  return true;
}"""

ENGINE_CSS = """
[data-m-off]{display:none !important}
.narration,[data-role='narration'],narration{display:none !important}
html,body{margin:0;overflow:hidden !important}
.scene,[data-scene]{overflow:hidden !important}
"""


# --------------------------------------------------------------------------
# step 1: read scenes from the HTML
# --------------------------------------------------------------------------
async def load_html_content(page, html_path):
    """Load a local HTML document without top-level navigation; keep relative assets resolvable."""
    html_path = Path(html_path).resolve()
    source = html_path.read_text(encoding="utf-8")
    base = html_path.parent.as_uri().rstrip("/") + "/"
    base_tag = f'<base href="{base}">'
    if re.search(r"<base\b", source, flags=re.I) is None:
        if re.search(r"<head\b[^>]*>", source, flags=re.I):
            source = re.sub(r"(<head\b[^>]*>)", r"\1" + base_tag,
                            source, count=1, flags=re.I)
        else:
            source = base_tag + source
    await page.set_content(source, wait_until="load")


async def auto_motion_enabled(page, meta, requested=True):
    """Decide whether the generic auto-motion layer may run on this page.

    * --no-auto-motion or meta motion:auto-enhance=off/0/false/no -> never.
    * meta motion:auto-enhance=on/force/1/true/yes                -> always.
    * default ("auto"): a page that defines window.motionSeek owns its own
      choreography, so the engine must not layer CSS animations on top of it
      (that made elements fade out mid-scene and inflated scene durations).
    """
    if not requested:
        return False
    mode = str(meta.get("auto-enhance") or "auto").strip().lower()
    if mode in ("0", "false", "off", "no"):
        return False
    if mode in ("1", "true", "on", "yes", "force"):
        return True
    owns = await page.evaluate("typeof window.motionSeek === 'function'")
    return not owns


async def read_html(html_path, exe, design, auto_motion=True):
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        browser = await launch(pw, exe)
        page = await browser.new_page(
            viewport={"width": design[0], "height": design[1]})
        await load_html_content(page, html_path)
        meta = await page.evaluate(META_JS)
        enabled = await auto_motion_enabled(page, meta, auto_motion)
        if not enabled:
            log('Auto motion: skipped (page controls its own motion)' if auto_motion else 'Auto motion: disabled')
        if enabled:
            await page.evaluate(AUTO_PREP_JS)
            await page.add_style_tag(content=AUTO_MOTION_CSS)
            motion_report = await page.evaluate(AUTO_MOTION_JS)
            log('Auto scan: ' + str(motion_report['scenes']) + ' scenes, ' + str(motion_report['animatedElements']) + ' animated elements')
        scenes = await page.evaluate(SCENES_JS, [SCENE_SELECTOR, NARRATION_SELECTOR])
        await browser.close()
    return meta, scenes


# --------------------------------------------------------------------------
# step 2: narration (edge-tts)
# --------------------------------------------------------------------------
def pick_voice(sc, cfg):
    if sc["voice"]:
        return sc["voice"]
    lang = sc["lang"].lower()
    if lang.startswith("en"):
        return cfg["en_voice"]
    if lang.startswith("ar"):
        return cfg["voice"]
    ar = len(re.findall(r"[\u0600-\u06FF]", sc["narration"]))
    la = len(re.findall(r"[A-Za-z]", sc["narration"]))
    return cfg["en_voice"] if la > ar else cfg["voice"]


async def synth(text, voice, rate, out, retries=3, fallback_voice="ar-IQ-RanaNeural"):
    """Generate narration with the preferred voice, then an Arabic fallback."""
    try:
        import edge_tts
    except ImportError:
        raise RuntimeError("python module 'edge-tts' is missing. "
                           "Run: pip install edge-tts")

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    voices = [voice]
    if fallback_voice and fallback_voice != voice:
        voices.append(fallback_voice)

    errors = []
    for voice_index, candidate in enumerate(voices):
        attempts = retries if voice_index == 0 else max(2, min(retries, 3))
        if voice_index:
            log(f"  TTS fallback: {voice} unavailable; trying {candidate}")

        for attempt in range(attempts):
            temp_out = out.with_name(
                out.stem + f".attempt{voice_index}_{attempt + 1}" + out.suffix
            )
            temp_out.unlink(missing_ok=True)
            try:
                await edge_tts.Communicate(
                    text, candidate, rate=rate
                ).save(str(temp_out))

                if not temp_out.is_file() or temp_out.stat().st_size <= 1000:
                    raise RuntimeError("empty or incomplete audio returned")

                duration = probe_duration(temp_out)
                if duration <= 0.1:
                    raise RuntimeError(f"invalid audio duration: {duration}")

                temp_out.replace(out)

                if candidate != voice:
                    log(f"  TTS voice switched: {voice} -> {candidate}")
                return candidate

            except Exception as e:
                errors.append(
                    f"{candidate} attempt {attempt + 1}/{attempts}: {e}"
                )
                temp_out.unlink(missing_ok=True)
                if attempt + 1 < attempts:
                    await asyncio.sleep(min(8.0, 1.5 * (attempt + 1)))

    raise RuntimeError(
        "edge-tts failed for all voices: " + " | ".join(errors)
    )


def make_silence(dur, out):
    r = run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             "anullsrc=r=48000:cl=stereo", "-t", f"{dur:.4f}", str(out)])
    if r.returncode:
        raise RuntimeError(r.stderr)


def fit_audio(src, dur, out):
    """Convert to 48k stereo wav, pad with silence / trim to exactly dur."""
    r = run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af", "apad",
             "-ar", "48000", "-ac", "2", "-t", f"{dur:.4f}", str(out)])
    if r.returncode:
        raise RuntimeError(r.stderr)


async def build_plan(scenes, cfg, work, no_tts, max_seconds):
    fps = cfg["fps"]
    plan = []
    for sc in scenes:
        item = dict(sc)
        item["voice_used"] = pick_voice(sc, cfg)
        item["rate_used"] = sc["rate"] or cfg["rate"]
        hold = cfg["hold"] if sc["hold"] is None else sc["hold"]
        floor = max(sc["minDuration"] or 0, sc["duration"] or 0)
        mp3 = None
        if sc["narration"]:
            if no_tts:  # test mode: estimate speech length, no audio produced
                speech = max(1.5, len(sc["narration"]) / 13.0)
            else:
                mp3 = work / f"scene_{sc['index']:03d}.mp3"
                log(f"  TTS scene {sc['index'] + 1}: {item['voice_used']}")
                item["voice_used"] = await synth(
                    sc["narration"], item["voice_used"],
                    item["rate_used"], mp3)
                speech = probe_duration(mp3)
            raw = max(speech + hold, floor)
        else:
            raw = floor or cfg["default_scene"]
        # Reserve enough scene time for every automatic element to exit in order.
        # Entries finish first; exits are then staggered by 1.5 seconds each.
        auto_count = max(0, int(sc.get("autoElementCount") or 0))
        if cfg.get("auto_motion") and auto_count:
            last_entry_end = min(max(auto_count - 1, 0), 10) * 0.085 + 0.72
            exit_sequence_end = last_entry_end + (auto_count - 1) * 1.5 + 0.42
            raw = max(raw, exit_sequence_end)
        frames = max(1, math.ceil(raw * fps - 1e-9))
        item.update(mp3=mp3, frames=frames, dur=frames / fps)
        plan.append(item)

    if max_seconds:  # test aid: cut the video short
        cap = int(max_seconds * fps)
        out, used = [], 0
        for it in plan:
            if used >= cap:
                break
            it["frames"] = min(it["frames"], cap - used)
            it["dur"] = it["frames"] / fps
            used += it["frames"]
            out.append(it)
        plan = out
    return plan


def build_audio(plan, work):
    parts = []
    for it in plan:
        wav = work / f"scene_{it['index']:03d}.wav"
        if it["mp3"]:
            fit_audio(it["mp3"], it["dur"], wav)
        else:
            make_silence(it["dur"], wav)
        parts.append(wav)
    lst = work / "audio_list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    final = work / "audio.wav"
    r = run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", str(lst), "-c", "copy", str(final)])
    if r.returncode:
        raise RuntimeError(r.stderr)
    return final


# --------------------------------------------------------------------------
# step 3: capture frames -> ffmpeg
# --------------------------------------------------------------------------
async def capture(html_path, plan, audio, out_mp4, cfg, exe, work):
    from playwright.async_api import async_playwright
    W, H = cfg["size"]
    dw, dh = cfg["design"]
    fps = cfg["fps"]
    total = sum(p["frames"] for p in plan)
    ff_log = open(work / "ffmpeg.log", "w")
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
         "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg", "-i", "-",
         "-i", str(audio), "-map", "0:v", "-map", "1:a",
         "-vf", f"scale={W}:{H}:flags=lanczos,setsar=1",
         "-c:v", "libx264", "-preset", cfg["preset"], "-crf", str(cfg["crf"]),
         "-pix_fmt", "yuv420p", "-r", str(fps),
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_mp4)],
        stdin=subprocess.PIPE, stderr=ff_log)

    t0 = time.time()
    done = 0
    prev_bytes, prev_busy = None, True
    try:
        async with async_playwright() as pw:
            browser = await launch(pw, exe)
            ctx = await browser.new_context(
                viewport={"width": dw, "height": dh},
                device_scale_factor=W / dw)
            page = await ctx.new_page()
            await load_html_content(page, html_path)
            capture_meta = await page.evaluate(META_JS)
            auto_enabled = await auto_motion_enabled(
                page, capture_meta, cfg.get("auto_motion", True))
            if auto_enabled:
                await page.evaluate(AUTO_PREP_JS)
                # Preserve authored designs; apply baseline styling only when
                # the document has no author stylesheet.
                has_author_css = await page.evaluate("document.styleSheets.length > 0")
                if not has_author_css:
                    await page.add_style_tag(content=AUTO_DESIGN_CSS)
                await page.add_style_tag(content=AUTO_MOTION_CSS)
                await page.evaluate(AUTO_MOTION_JS)
            await page.add_style_tag(content=ENGINE_CSS)
            await page.evaluate(INSTALL_JS, [SCENE_SELECTOR])
            await page.evaluate(
                "Promise.all([document.fonts.ready, ...[...document.images]"
                ".map(i => i.decode ? i.decode().catch(() => {}) : 0)])")

            for it in plan:
                await page.evaluate("([i, d]) => window.__mScene(i, d)",
                                    [it["index"], it["dur"]])
                prev_busy = True  # always capture first frame of a scene
                for k in range(it["frames"]):
                    busy = await page.evaluate(
                        "([t, i]) => window.__mSeek(t, i)", [k / fps, it["index"]])
                    if (not busy) and (not prev_busy) and prev_bytes:
                        data = prev_bytes  # static tail: reuse last frame
                    else:
                        data = await page.screenshot(type="jpeg", quality=92)
                    prev_bytes, prev_busy = data, busy
                    ff.stdin.write(data)
                    done += 1
                    if done % fps == 0 or done == total:
                        el = time.time() - t0
                        eta = el / done * (total - done)
                        print(f"\r  frames {done}/{total} "
                              f"scene {it['index'] + 1}  ETA {eta:5.0f}s   ",
                              end="", flush=True)
            await browser.close()
        print()
        ff.stdin.close()
        rc = ff.wait()
    except BaseException:
        try:
            ff.stdin.close()
        except Exception:
            pass
        ff.kill()
        raise
    finally:
        ff_log.close()
    if rc != 0:
        raise RuntimeError("ffmpeg failed:\n" + (work / "ffmpeg.log").read_text())


# --------------------------------------------------------------------------
# step 4: verify output
# --------------------------------------------------------------------------
def verify(mp4, cfg, expected_dur):
    r = run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
             "-of", "json", str(mp4)])
    if r.returncode:
        return False, [f"ffprobe failed: {r.stderr}"]
    j = json.loads(r.stdout)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    msgs, ok = [], True

    def chk(cond, text):
        nonlocal ok
        ok &= bool(cond)
        msgs.append(("PASS " if cond else "FAIL ") + text)

    chk(v, "video stream present")
    chk(a, "audio stream present")
    if v:
        W, H = cfg["size"]
        chk((v["width"], v["height"]) == (W, H),
            f"resolution {v['width']}x{v['height']} (expected {W}x{H})")
        num, den = v["r_frame_rate"].split("/")
        fps = float(num) / float(den)
        chk(abs(fps - cfg["fps"]) < 0.01, f"fps {fps:g} (expected {cfg['fps']})")
        chk(v["codec_name"] == "h264", f"codec {v['codec_name']}")
    dur = float(j["format"]["duration"])
    chk(abs(dur - expected_dur) < 0.25,
        f"duration {dur:.2f}s (expected ~{expected_dur:.2f}s)")
    return ok, msgs


# --------------------------------------------------------------------------
# doctor
# --------------------------------------------------------------------------
def doctor(args):
    setup_env()
    ok = True

    def line(good, text):
        nonlocal ok
        ok &= good
        log(("[ OK ] " if good else "[FAIL] ") + text)

    line(sys.version_info >= (3, 9), f"python {sys.version.split()[0]}")
    for t in ("ffmpeg", "ffprobe"):
        line(bool(shutil.which(t)), f"{t}: {shutil.which(t)}")
    if shutil.which("ffmpeg"):
        enc = run(["ffmpeg", "-hide_banner", "-encoders"]).stdout
        line("libx264" in enc, "ffmpeg encoder libx264")
        line(" aac " in enc, "ffmpeg encoder aac")
    try:
        import playwright  # noqa
        line(True, "python module: playwright")
    except ImportError:
        line(False, "python module: playwright  (pip install playwright)")
    if args.no_tts:
        log("[SKIP] edge_tts: --no-tts selected")
    else:
        try:
            import edge_tts  # noqa
            line(True, "python module: edge_tts")
        except ImportError:
            line(False, "python module: edge_tts  (pip install edge-tts)")
    exe = find_chromium(args.chromium)
    log(f"       chromium: {exe or '(Playwright bundled)'}")
    try:
        async def t():
            from playwright.async_api import async_playwright
            async with async_playwright() as pw:
                b = await launch(pw, exe)
                pg = await b.new_page(viewport={"width": 300, "height": 200})
                await pg.set_content("<h1 dir=rtl>مرحبا Hello</h1>")
                png = await pg.screenshot()
                await b.close()
                return len(png)
        n = asyncio.run(t())
        line(n > 500, f"chromium launch + screenshot ({n} bytes)")
    except Exception as e:
        line(False, f"chromium launch failed: {e}")
    if not args.no_tts:
        try:
            tmp = WORK_DIR / "_doctor.mp3"
            WORK_DIR.mkdir(exist_ok=True)
            asyncio.run(synth("مرحبا بكم", args.voice or DEF_VOICE, "+0%", tmp))
            d = probe_duration(tmp)
            tmp.unlink(missing_ok=True)
            line(d > 0.3, f"edge-tts {args.voice or DEF_VOICE}: {d:.2f}s audio")
        except Exception as e:
            line(False, f"edge-tts synth failed (internet needed): {e}")
    log("\nRESULT: " + ("all good" if ok else "problems found"))
    return 0 if ok else 1


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def parse_args():
    ap = argparse.ArgumentParser(
        description="Convert a designed HTML file into a vertical MP4 video.")
    ap.add_argument("html", nargs="?", help="path to the HTML file")
    ap.add_argument("-o", "--out", help="output mp4 path (never overwrites)")
    ap.add_argument("--voice", help=f"Arabic voice (default {DEF_VOICE})")
    ap.add_argument("--en-voice", dest="en_voice",
                    help=f"voice for English scenes (default {DEF_EN_VOICE})")
    ap.add_argument("--rate", help="speech rate e.g. +10%% or -10%%")
    ap.add_argument("--fps", type=int)
    ap.add_argument("--size", help="output size WxH (default 1080x1920)")
    ap.add_argument("--design", help="viewport the HTML was designed for "
                                     "(default 1080x1920)")
    ap.add_argument("--preview", action="store_true",
                    help="fast test render: 540x960 @ 15fps")
    ap.add_argument("--no-auto-motion", action="store_true",
                    help="disable automatic scene preparation, styling and element motion")
    ap.add_argument("--max-seconds", type=float, help="render only first N seconds")
    ap.add_argument("--preset", default="veryfast", help="x264 preset")
    ap.add_argument("--crf", type=int, default=20)
    ap.add_argument("--chromium", help="path to chromium executable")
    ap.add_argument("--output-dir", help="default output directory (default: ./output)")
    ap.add_argument("--work-dir", help="temporary work directory (default: ./work)")
    ap.add_argument("--plan", action="store_true",
                    help="only print the scene plan (no TTS, no render)")
    ap.add_argument("--no-tts", action="store_true",
                    help="TEST ONLY: skip edge-tts, use silent audio")
    ap.add_argument("--keep", action="store_true", help="keep temp work folder")
    ap.add_argument("--check", action="store_true", help="environment check")
    return ap.parse_args()


def main():
    global OUTPUT_DIR, WORK_DIR
    args = parse_args()
    if args.output_dir:
        OUTPUT_DIR = Path(os.path.expanduser(args.output_dir)).resolve()
    if args.work_dir:
        WORK_DIR = Path(os.path.expanduser(args.work_dir)).resolve()
    if args.check:
        sys.exit(doctor(args))
    setup_env()
    need_tool("ffmpeg")
    need_tool("ffprobe")
    html = resolve_html(args.html)
    exe = find_chromium(args.chromium)
    design = parse_size(args.design, "design") if args.design else DEF_DESIGN
    log(f"HTML : {html}")
    log(f"Chromium: {exe or '(Playwright bundled)'}")
    try:
        meta, scenes = asyncio.run(read_html(html, exe, design, auto_motion=not args.no_auto_motion))
    except Exception as e:
        die(f"could not open the HTML in Chromium: {e}")
    if not scenes:
        die("no scenes found. Mark each scene with class=\"scene\" "
            "(or a data-scene attribute).")

    def pick(cli, key, default, cast=str):
        v = cli if cli is not None else meta.get(key)
        return cast(v) if v not in (None, "") else default

    size = parse_size(args.size or meta.get("size", "1080x1920"), "size")
    fps = pick(args.fps, "fps", DEF_FPS, int)
    if args.preview:
        size, fps = (540, 960), 15
    cfg = dict(
        voice=pick(args.voice, "voice", DEF_VOICE),
        en_voice=pick(args.en_voice, "en-voice", DEF_EN_VOICE),
        rate=pick(args.rate, "rate", DEF_RATE),
        hold=pick(None, "hold", DEF_HOLD, float),
        default_scene=pick(None, "default-duration", DEF_SCENE_SECONDS, float),
        fps=fps, size=size, design=design,
        preset=args.preset, crf=args.crf,
        auto_motion=(not args.no_auto_motion))

    if args.plan:
        log(f"\n{len(scenes)} scene(s) found | voice={cfg['voice']} "
            f"| en={cfg['en_voice']} | rate={cfg['rate']}")
        for sc in scenes:
            log(f"  [{sc['index'] + 1}] voice={pick_voice(sc, cfg)} "
                f"min={sc['minDuration']} dur={sc['duration']} "
                f"text={sc['narration'][:70]!r}")
        return

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    work = WORK_DIR / f"{html.stem}_{stamp}"
    work.mkdir()
    out = unique_path(Path(os.path.expanduser(args.out))
                      if args.out else OUTPUT_DIR / f"{html.stem}_{stamp}.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    try:
        log(f"\n[1/4] Narration ({len(scenes)} scenes)")
        plan = asyncio.run(build_plan(scenes, cfg, work, args.no_tts,
                                      args.max_seconds))
        total = sum(p["frames"] for p in plan)
        log(f"      total {total / cfg['fps']:.2f}s = {total} frames")
        log("[2/4] Audio track")
        audio = build_audio(plan, work)
        log(f"[3/4] Rendering {cfg['size'][0]}x{cfg['size'][1]} @ {cfg['fps']}fps")
        asyncio.run(capture(html, plan, audio, out, cfg, exe, work))
        log("[4/4] Verifying output")
        ok, msgs = verify(out, cfg, total / cfg["fps"])
        for m in msgs:
            log("      " + m)
    except KeyboardInterrupt:
        die("interrupted", 130)
    except Exception as e:
        log(f"\nFAILED: {e}")
        log(f"(work files kept in {work})")
        sys.exit(1)

    # Delete temporary files only after successful verification.
    if not args.keep and ok:
        shutil.rmtree(work, ignore_errors=True)
    elif not ok:
        log(f"Temporary files retained for diagnosis: {work}")

    log(f"\n{'DONE' if ok else 'DONE WITH WARNINGS'} in {time.time() - t0:.0f}s")
    log(f"VIDEO: {out}")
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
