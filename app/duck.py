"""Duck.ai image engine via Camoufox (headless, single-process slim prefs).
One long-lived browser, requests serialized. Personal low-volume use only.
"""
import base64, hashlib, os, threading, time
from concurrent.futures import ThreadPoolExecutor
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='duck')
from pathlib import Path


for _k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
    if os.environ.get(_k, "").strip().lower() in ("none", ""):
        os.environ.pop(_k, None)
os.environ.setdefault("TMPDIR", str(Path(__file__).parent / "tmp"))
Path(os.environ["TMPDIR"]).mkdir(exist_ok=True)
CACHE = Path(__file__).parent / "cache"; CACHE.mkdir(exist_ok=True)

_lock = threading.Lock()
_state = {"browser": None, "page": None, "last_ok": None, "last_error": None,
          "duck_images_today": 0, "day": time.strftime("%Y-%m-%d", time.gmtime()),
          "limit_hit_day": None}

def _browser_page():
    if _state["page"] is not None:
        return _state["page"]
    from camoufox.sync_api import Camoufox
    cm = Camoufox(headless=True, geoip=False, i_know_what_im_doing=True,
                  firefox_user_prefs={
                      "browser.tabs.remote.autostart": False,
                      "browser.tabs.remote.autostart.2": False,
                      "dom.ipc.processCount": 1,
                      "dom.ipc.processCount.webIsolated": 1,
                      "browser.cache.disk.enable": False,
                      "browser.cache.memory.capacity": 8192,
                      "gfx.webrender.all": False,
                      "layers.acceleration.disabled": True,
                      "media.autoplay.default": 5,
                      "browser.sessionstore.max_tabs_undo": 0,
                  })
    browser = cm.__enter__()
    _state["cm"] = cm; _state["browser"] = browser
    page = browser.new_page()
    page.goto("https://duck.ai/", timeout=90000)
    page.wait_for_selector("text=New Image", timeout=90000)
    _state["page"] = page
    return page

def _reset_browser():
    try:
        if _state.get("cm"): _state["cm"].__exit__(None, None, None)
    except Exception:
        pass
    _state["page"] = None; _state["browser"] = None; _state["cm"] = None

def _duck_image(prompt: str) -> bytes:
    page = _browser_page()
    page.goto("https://duck.ai/", timeout=90000)
    page.wait_for_selector("text=New Image", timeout=90000)
    page.click("text=New Image", timeout=30000)
    page.wait_for_timeout(2000)
    page.fill("textarea", prompt)
    page.wait_for_timeout(700)
    try:
        btn = page.get_by_role("button", name="Create", exact=True)
        if btn.count() == 0:
            btn = page.get_by_role("button", name="Send", exact=True)
        btn.first.click(timeout=15000)
    except Exception:
        dump = page.evaluate("""() => ({
            url: location.href, text: document.body.innerText.slice(0, 1500),
            buttons: [...document.querySelectorAll('button')].map(b =>
                (b.innerText || b.getAttribute('aria-label') || '').trim() + (b.disabled ? '[disabled]' : ''))})""")
        (Path(__file__).parent / "last-fail.txt").write_text(str(dump))
        raise
    for _ in range(40):
        page.wait_for_timeout(3000)
        text = page.inner_text("body")
        if "bots use DuckDuckGo" in text or "complete the following challenge" in text:
            raise RuntimeError("duck-captcha")
        if "temporarily unavailable" in text:
            raise RuntimeError("duck-unavailable")
        if "limit" in text.lower() and "reached" in text.lower():
            _state["limit_hit_day"] = _state["day"]
            raise RuntimeError("duck-limit")
        found = page.evaluate("""() => [...document.querySelectorAll('img')]
            .some(im => im.naturalWidth >= 512)""")
        if found:
            data = page.evaluate("""async () => {
                const im = [...document.querySelectorAll('img')].find(i => i.naturalWidth >= 512);
                if (im.src.startsWith('data:')) return im.src.split(',')[1];
                const r = await fetch(im.src);
                const buf = await r.arrayBuffer();
                let bin = ''; const bytes = new Uint8Array(buf);
                for (let k = 0; k < bytes.length; k += 32768)
                    bin += String.fromCharCode(...bytes.subarray(k, k+32768));
                return btoa(bin);
            }""")
            return base64.b64decode(data)
    raise RuntimeError("duck-timeout")


def _generate(prompt: str) -> bytes:
    """Duck image bytes, or raise. Serialized; resets browser on captcha/timeout."""
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if today != _state["day"]:
        _state["day"] = today; _state["duck_images_today"] = 0
    if _state["limit_hit_day"] == today:
        raise RuntimeError("duck-limit-hit-today")
    with _lock:
        try:
            data = _duck_image(prompt)
            _state["duck_images_today"] += 1
            _state["last_ok"] = time.time(); _state["last_error"] = None
            return data
        except Exception as e:
            _state["last_error"] = str(e)
            if "captcha" in str(e) or "timeout" in str(e):
                _reset_browser()
            raise

def status() -> dict:
    return {"browser_up": _state["page"] is not None,
            "last_ok": _state["last_ok"], "last_error": _state["last_error"],
            "duck_images_today": _state["duck_images_today"],
            "limit_hit_day": _state["limit_hit_day"]}

def _chat(message: str) -> str:
    """Duck chat reply (default model), or raise. Serialized with image gen."""
    import re
    with _lock:
        try:
            page = _browser_page()
            page.goto("https://duck.ai/", timeout=90000)
            page.wait_for_selector("text=New Chat", timeout=90000)
            page.click("text=New Chat", timeout=30000)
            page.wait_for_timeout(2000)
            page.fill("textarea", message)
            page.wait_for_timeout(700)
            btn = page.get_by_role("button", name="Ask", exact=True)
            if btn.count() == 0:
                btn = page.get_by_role("button", name="Send", exact=True)
            btn.first.click(timeout=30000)
            last, stable = "", 0
            for _ in range(30):
                page.wait_for_timeout(3000)
                text = page.inner_text("body")
                if "bots use DuckDuckGo" in text:
                    raise RuntimeError("duck-captcha")
                m = re.search(r"Duck\.ai said\n[^\n]+\n\n(.*?)(?:\n\n2nd Opinion|\n\nDuck\.ai works best)", text, re.S)
                reply = m.group(1).strip() if m else ""
                if reply and reply == last:
                    stable += 1
                    if stable >= 1:
                        break
                else:
                    stable = 0
                last = reply
            if not last:
                raise RuntimeError("duck-chat-no-reply")
            _state["last_ok"] = time.time(); _state["last_error"] = None
            return last
        except Exception as e:
            _state["last_error"] = str(e)
            if "captcha" in str(e):
                _reset_browser()
            raise

def generate(prompt: str) -> bytes:
    return _worker.submit(_generate, prompt).result()

def chat(message: str) -> str:
    return _worker.submit(_chat, message).result()
