#!/usr/bin/env python3
"""UserPromptSubmit hook for Claude Code: the `/say` family.

`/say` reads the last assistant response aloud, then stops the prompt from
reaching the model via the `continue: false` control (so NO model turn happens
and Claude Code shows no "blocked by hook" error banner). Any other prompt
passes straight through (exit 0, nothing written to stdout).

A response is made of one or more text blocks (the "●" blobs in Claude Code).
Plain `/say` reads only the LAST block (the final answer — usually what you
want); `/say full` reads the whole response.

Subcommands:
  /say                speak the last block of the response (audio only)
  /say full           speak the entire response (all blocks)
  /say show           open the floating read-along panel — a native always-on-top
                      window that uses the system voice (same as the terminal),
                      reads along word by word, and has play/pause, prev/next
                      sentence, click-a-sentence-to-start, and a speed slider.
                      Falls back to a chromeless browser popup if the panel
                      binary (say_panel) is not built.
  /say show full      same panel, but auto-start from the top of the response
  /say web            force the browser popup instead of the native panel
  /say panel on|off   make plain /say open the read-along panel by default
  /say stop           stop any in-progress speech
  /say voice <name>   set + persist the voice (and play a short sample)
  /say rate <wpm>     set + persist the speech rate in words-per-minute
  /say browser <name> set the browser for the popup (e.g. Arc, Google Chrome)
  /say voices         list installed English voices (shown in the chat)
  /say config         show the current settings
  /say reset          clear saved settings (back to system default)

Settings persist to ~/.claude/say.conf and are read at call-time, so changes
take effect immediately with no restart. Env vars override the file:
  CLAUDE_SAY_VOICE, CLAUDE_SAY_RATE, CLAUDE_SAY_MAXCHARS (default 8000),
  CLAUDE_SAY_VIEW_PATH (where the read-along HTML is written),
  CLAUDE_SAY_DRYRUN (print instead of speaking/opening — for testing).
"""
import sys
import os
import json
import re
import shutil
import tempfile
import subprocess

SENTINEL = "SAY_HOOK_SPEAK_LAST_RESPONSE"
# Paths are resolved relative to this script so the plugin works wherever Claude
# Code installs it (${CLAUDE_PLUGIN_ROOT}/scripts). The panel binary is compiled
# next to its source on first use; runtime artifacts go in a temp cache; the only
# persistent user file is ~/.claude/say.conf.
_HERE = os.path.dirname(os.path.abspath(__file__))
_CACHE = os.path.join(tempfile.gettempdir(), "say-aloud")
try:
    os.makedirs(_CACHE, exist_ok=True)
except Exception:
    _CACHE = tempfile.gettempdir()

CONFIG_PATH = os.environ.get("CLAUDE_SAY_CONFIG") or os.path.expanduser("~/.claude/say.conf")
VIEW_PATH = os.environ.get("CLAUDE_SAY_VIEW_PATH") or os.path.join(_CACHE, "say_view.html")
# Native floating panel (compiled from say_panel.swift): system voice + floats
# over fullscreen apps. Preferred for `/say show` when the binary is present.
PANEL_BIN = os.path.join(_HERE, "say_panel")
PANEL_SRC = os.path.join(_HERE, "say_panel.swift")
PANEL_JSON = os.environ.get("CLAUDE_SAY_PANEL_JSON") or os.path.join(_CACHE, "say_panel.json")


def ensure_panel_built():
    """Compile say_panel from source if the binary is missing or stale and a
    Swift toolchain is available. Lets the panel ship as source (no unsigned
    binary to distribute / no Gatekeeper prompt). Best-effort; on any failure
    the caller falls back to the browser view."""
    try:
        if not os.path.exists(PANEL_SRC):
            return
        fresh = os.path.exists(PANEL_BIN) and os.path.getmtime(PANEL_BIN) >= os.path.getmtime(PANEL_SRC)
        if fresh or not shutil.which("swiftc"):
            return
        subprocess.run(["swiftc", "-O", "-o", PANEL_BIN, PANEL_SRC],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    except Exception:
        pass

# Browsers that can open a chromeless `--app` window (a borderless floating
# widget with no tabs/toolbar) by running their binary with `--app=`.
# NOTE: Arc is deliberately NOT here — it enforces a single instance and throws
# "Arc is already open" instead of honoring `--app`, so it can't go chromeless.
# Arc (and anything unknown) falls back to opening as a normal window/tab.
BROWSER_BINS = {
    "chrome": "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google chrome": "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "brave": "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "brave browser": "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "edge": "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "microsoft edge": "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "chromium": "/Applications/Chromium.app/Contents/MacOS/Chromium",
}
# Default popup browser. Chrome does chromeless reliably; Arc cannot.
DEFAULT_BROWSER = "Google Chrome"


# --------------------------------------------------------------------------- #
# Settings (file + env)
# --------------------------------------------------------------------------- #
def unquote(s):
    """Strip one layer of surrounding matching quotes (users type `/say browser
    "Google Chrome"` and the hook receives the quotes literally — no shell)."""
    s = (s or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        s = s[1:-1].strip()
    return s


def read_config():
    cfg = {}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                cfg[k.strip().lower()] = unquote(v)
    except Exception:
        pass
    return cfg


def write_config(cfg):
    lines = ["# Settings for the /say command. Edit here or via `/say voice|rate|browser|visual`."]
    for k in ("voice", "rate", "visual", "browser"):
        if cfg.get(k):
            lines.append("{}={}".format(k, cfg[k]))
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        return True
    except Exception as e:
        print("Could not write {}: {}".format(CONFIG_PATH, e), file=sys.stderr)
        return False


def resolve_voice_rate():
    cfg = read_config()
    voice = (os.environ.get("CLAUDE_SAY_VOICE") or cfg.get("voice") or "").strip()
    rate = (os.environ.get("CLAUDE_SAY_RATE") or cfg.get("rate") or "").strip()
    return voice, rate


def list_voices():
    """Return [(name, locale), ...] parsed from `say -v '?'`."""
    try:
        out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True).stdout
    except Exception:
        return []
    voices = []
    for line in out.splitlines():
        m = re.match(r"^(.*?)\s{2,}([a-zA-Z]{2}[-_][A-Za-z]{2,})\s+#", line)
        if m:
            voices.append((m.group(1).strip(), m.group(2).strip()))
    return voices


# --------------------------------------------------------------------------- #
# Transcript extraction + markdown cleanup
# --------------------------------------------------------------------------- #
def extract_blocks(path):
    """Return the text blocks of the last MAIN-agent response, in order.

    Each block is one "●" text blob from Claude Code (one assistant text
    block). Blocks are everything since the last real user prompt.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except Exception:
        return []

    records = []
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        try:
            records.append(json.loads(ln))
        except Exception:
            continue

    def is_main(r):
        # Sub-agent (sidechain) turns are excluded — we want the main thread.
        return not r.get("isSidechain", False)

    def msg_content(r):
        return (r.get("message") or {}).get("content")

    # Anchor on the last real main-agent user prompt (string content),
    # skipping any `/say ...` command in case it was persisted.
    anchor = -1
    for i, r in enumerate(records):
        if r.get("type") == "user" and is_main(r):
            content = msg_content(r)
            if isinstance(content, str):
                cs = content.strip()
                if cs.lower().startswith("/say") or SENTINEL in cs:
                    continue
                anchor = i

    def texts_of(r):
        content = msg_content(r)
        if isinstance(content, list):
            return [
                b.get("text", "")
                for b in content
                if isinstance(b, dict) and b.get("type") == "text" and b.get("text")
            ]
        return []

    blocks = []
    rng = records[anchor + 1:] if anchor >= 0 else records
    for r in rng:
        if r.get("type") == "assistant" and is_main(r):
            blocks.extend(texts_of(r))

    if blocks:
        return blocks

    # Fallback: the last assistant message anywhere in the transcript.
    for r in reversed(records):
        if r.get("type") == "assistant" and is_main(r):
            t = texts_of(r)
            if t:
                return t
    return []


def extract_last_response(path):
    """Whole last response, blocks joined (kept for compatibility)."""
    return "\n\n".join(extract_blocks(path))


def clean_for_speech(md):
    """Strip markdown so the spoken / displayed output is clean."""
    if not md:
        return ""
    s = md
    # Drop fenced code blocks — reading code aloud is noise.
    s = re.sub(r"```.*?```", " . code block omitted . ", s, flags=re.DOTALL)
    s = re.sub(r"~~~.*?~~~", " . code block omitted . ", s, flags=re.DOTALL)
    # Inline code -> inner text.
    s = re.sub(r"`([^`]*)`", r"\1", s)
    # Images / links -> their text.
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    # Headers, blockquotes, list markers.
    s = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", s)
    s = re.sub(r"(?m)^\s*>\s?", "", s)
    s = re.sub(r"(?m)^\s*[-*+]\s+", "", s)
    s = re.sub(r"(?m)^\s*\d+\.\s+", "", s)
    # Tables: drop separator rows, turn pipes into pauses.
    s = re.sub(r"(?m)^\s*\|?[\s:\-|]+\|?\s*$", "", s)
    s = re.sub(r"\s*\|\s*", ", ", s)
    # Emphasis / strikethrough markers.
    s = s.replace("**", "").replace("__", "")
    s = re.sub(r"(?<!\w)[*_]([^*_\n]+)[*_](?!\w)", r"\1", s)
    s = s.replace("~~", "")
    # Horizontal rules.
    s = re.sub(r"(?m)^\s*([-*_])\1{2,}\s*$", "", s)
    # Strip emoji / pictographs / arrows.
    s = re.sub(
        "[\U0001f000-\U0001faff\U00002600-\U000027bf"
        "\U0001f1e6-\U0001f1ff←-⇿⌀-⏿]",
        "",
        s,
    )
    # Collapse whitespace.
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def clean_blocks(path):
    """Cleaned, non-empty text blocks of the last response."""
    return [b for b in (clean_for_speech(x) for x in extract_blocks(path)) if b.strip()]


# --------------------------------------------------------------------------- #
# Speaking (macOS `say`, audio-only path)
# --------------------------------------------------------------------------- #
def speak(text, voice, rate, dry=False):
    if dry:
        return
    cmd = ["say"]
    if voice:
        cmd += ["-v", voice]
    if rate:
        cmd += ["-r", str(rate)]
    cmd.append(text)
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def stop_speech(dry=False):
    if not dry:
        subprocess.run(["pkill", "-x", "say"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def block(msg=None):
    """Stop the prompt from reaching the model — cleanly, no error banner.

    Uses the `continue: false` control on stdout instead of exit code 2, so
    Claude Code does NOT render the "blocked by hook / Original prompt:" banner.
    `stopReason` shows as a plain (non-error) line; omit `msg` for a silent stop.
    No model turn runs either way.
    """
    out = {"continue": False, "suppressOutput": True}
    if msg:
        out["stopReason"] = msg
    sys.stdout.write(json.dumps(out))
    sys.exit(0)


# --------------------------------------------------------------------------- #
# Subcommand handlers
# --------------------------------------------------------------------------- #
def cmd_voices():
    voices = list_voices()
    eng = [(n, loc) for (n, loc) in voices if loc.lower().startswith("en")]
    lines = ["Installed English voices (set with `/say voice <name>`):", ""]
    lines += ["  {:<22} {}".format(n, loc) for (n, loc) in eng]
    lines.append("")
    lines.append("{} voices total across all languages. See every one with `say -v '?'` in a terminal.".format(len(voices)))
    lines.append("Install premium / Siri voices: System Settings > Accessibility > Spoken Content > System Voice > Manage Voices.")
    block("\n".join(lines))


def cmd_config():
    voice, rate = resolve_voice_rate()
    cfg = read_config()
    on = cfg.get("visual", "").lower() in ("1", "on", "true", "yes")
    default_mode = "panel (read-along popup)" if on else "audio-only (final block)"
    browser = cfg.get("browser") or (DEFAULT_BROWSER + " (default)")
    block("Current /say settings:\n"
          "  voice:      {}\n  rate:       {}\n"
          "  plain /say: {}\n  browser:    {}\n"
          "(config file: {})\n"
          "Toggle the default with `/say panel on` / `/say panel off`.".format(
              voice or "(system default)", rate or "(system default)",
              default_mode, browser, CONFIG_PATH))


def cmd_reset(dry):
    try:
        if os.path.exists(CONFIG_PATH):
            os.remove(CONFIG_PATH)
    except Exception:
        pass
    block("Reset to defaults (system voice, system rate, no popup, {}).".format(DEFAULT_BROWSER))


def cmd_set_voice(name, dry):
    name = unquote(name)
    if not name:
        cmd_config()
    valid = {n.lower(): n for (n, _loc) in list_voices()}
    canonical = valid.get(name.lower())
    if not canonical:
        hits = [n for low, n in valid.items() if name.lower() in low][:6]
        hint = ("  Did you mean: " + ", ".join(hits)) if hits else "  Run `/say voices` to list them."
        block("Voice '{}' is not installed.\n{}".format(name, hint))
    cfg = read_config()
    cfg["voice"] = canonical
    write_config(cfg)
    _voice, rate = resolve_voice_rate()
    stop_speech(dry)
    speak("This is the {} voice.".format(canonical), canonical, rate, dry)
    block("Voice set to {}. (You just heard a sample.)".format(canonical))


def cmd_set_rate(val, dry):
    if not val:
        cmd_config()
    if not re.fullmatch(r"\d{1,3}", val):
        block("Rate must be a whole number of words-per-minute, e.g. `/say rate 200`. "
              "Typical range 150-260; system default is ~175.")
    cfg = read_config()
    cfg["rate"] = val
    write_config(cfg)
    voice, _rate = resolve_voice_rate()
    stop_speech(dry)
    speak("Speaking at {} words per minute.".format(val), voice, val, dry)
    block("Rate set to {} words per minute. (You just heard a sample.)".format(val))


def cmd_set_browser(name, dry):
    if not name:
        cmd_config()
    cfg = read_config()
    cfg["browser"] = name
    write_config(cfg)
    if name.lower() in BROWSER_BINS:
        block("Browser for `/say show` set to {} — opens as a chromeless popup.".format(name))
    elif name.lower() == "arc":
        block("Browser for `/say show` set to Arc. Heads up: Arc can't open a chromeless "
              "window (it allows only one instance and rejects --app), so the popup will be a "
              "normal Arc tab. For a true floating widget use `/say browser \"Google Chrome\"`.")
    else:
        block("Browser for `/say show` set to {} — may open as a normal window, not "
              "chromeless. Chromium browsers (Google Chrome, Brave, Edge) do chromeless.".format(name))


def cmd_speak(transcript_path, dry, scope="final"):
    blocks = clean_blocks(transcript_path or "")
    if not blocks:
        block("Nothing to read — no previous response found.")
    text = "\n\n".join(blocks) if scope == "full" else blocks[-1]
    cap = int(os.environ.get("CLAUDE_SAY_MAXCHARS", "8000"))
    if len(text) > cap:
        text = text[:cap].rsplit(" ", 1)[0] + " . Response truncated."
    if dry:
        sys.stdout.write(text + "\n")
        sys.exit(0)
    voice, rate = resolve_voice_rate()
    stop_speech(dry)
    speak(text, voice, rate, dry)
    note = "entire response" if scope == "full" else "final part of the response"
    block("Reading the {} aloud (type `/say stop` to stop, `/say full` for everything).".format(note))


# --------------------------------------------------------------------------- #
# Read-along popup (browser) — interactive player
# --------------------------------------------------------------------------- #
VIEW_TEMPLATE = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>say</title>
<style>
  :root{--bg:#0d1117;--panel:#161b22;--fg:#cdd5df;--dim:#566069;--mut:#7d8794;
        --wcur-bg:#f2cc60;--wcur-fg:#1c1f26;--accent:#58a6ff;--line:#222a33;}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%}
  body{background:var(--bg);color:var(--fg);height:100vh;display:flex;flex-direction:column;
       font:16px/1.85 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;-webkit-user-select:none;user-select:none}
  header{display:flex;align-items:center;gap:10px;padding:9px 14px;background:var(--panel);
         border-bottom:1px solid var(--line);position:sticky;top:0;z-index:3}
  header .title{color:var(--accent);font-weight:600;letter-spacing:.06em}
  header .meta{color:var(--dim);font-size:12px}
  header .spacer{flex:1}
  .ghost{background:transparent;color:var(--mut);border:1px solid var(--line);border-radius:7px;
         padding:5px 10px;font:inherit;font-size:13px;cursor:pointer}
  .ghost:hover{border-color:var(--accent);color:#fff}
  #wrap{flex:1;overflow:auto;padding:24px 22px 30vh}
  #doc{max-width:74ch;margin:0 auto}
  .blk{display:flex;gap:12px;margin:0 0 15px}
  .blk .dot{color:var(--accent);flex:none;opacity:.7;user-select:none}
  .blk .btext{flex:1;white-space:pre-wrap;word-break:break-word}
  .sent{cursor:pointer;border-radius:6px;padding:1px 2px;transition:background .1s}
  .sent:hover{background:#1b212b}
  .sent.read{color:var(--dim)}
  .sent.cur{background:#12304a55}
  .w{border-radius:4px;padding:0 1px}
  .w.wread{color:var(--mut)}
  .sent.read .w.wread{color:var(--dim)}
  .w.wcur{background:var(--wcur-bg);color:var(--wcur-fg)}
  footer{display:flex;align-items:center;gap:10px;padding:9px 14px;background:var(--panel);
         border-top:1px solid var(--line);flex-wrap:wrap}
  .tbtn{background:#1c232c;color:var(--fg);border:1px solid var(--line);border-radius:8px;
        min-width:38px;height:34px;padding:0 10px;font-size:15px;cursor:pointer;line-height:1}
  .tbtn:hover{border-color:var(--accent);color:#fff}
  .tbtn.play{background:#1f6feb;border-color:#1f6feb;color:#fff;font-size:14px}
  .rate{display:flex;align-items:center;gap:7px;color:var(--mut);font-size:12px;margin-left:auto}
  input[type=range]{width:120px;accent-color:var(--accent)}
  .hint{color:var(--dim);font-size:11px;width:100%;text-align:center;padding-top:2px}
  #overlay{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;
           background:rgba(13,17,23,.86);cursor:pointer;z-index:5}
  #overlay.hidden{display:none}
  #overlay .play{font-size:50px;color:var(--accent)}
  #overlay .h{color:var(--fg);margin-top:10px;font-size:14px;text-align:center}
</style></head>
<body>
<header>
  <span class="title">say</span><span class="meta" id="meta"></span>
  <span class="spacer"></span>
  <button class="ghost" id="btnFull">Read all from top</button>
  <button class="ghost" id="btnClose">Close</button>
</header>
<div id="wrap"><div id="doc"></div></div>
<footer>
  <button class="tbtn" id="btnPrev" title="Previous sentence (left arrow)">&#9198;</button>
  <button class="tbtn play" id="btnPlay" title="Play / pause (space)">&#9208;</button>
  <button class="tbtn" id="btnNext" title="Next sentence (right arrow)">&#9197;</button>
  <button class="tbtn" id="btnTop" title="Restart from top (R)">&#8635;</button>
  <span class="rate">speed <input type="range" id="rate" min="0.5" max="2" step="0.1"><b id="ratev">1.0x</b></span>
  <div class="hint">click any sentence to read from there &middot; space play/pause &middot; arrows prev/next &middot; R top &middot; Esc close</div>
</footer>
<div id="overlay" class="hidden"><div><div class="play">&#9658;</div><div class="h">Press space or click to start</div></div></div>
<script>
const BLOCKS=__BLOCKS_JSON__, WANT_VOICE=__VOICE__, WANT_WPM=__RATE_WPM__, START_BLOCK=__START_BLOCK__;
const doc=document.getElementById("doc"), metaEl=document.getElementById("meta"),
      overlay=document.getElementById("overlay"), btnPlay=document.getElementById("btnPlay"),
      rateEl=document.getElementById("rate"), ratev=document.getElementById("ratev");

const sentences=[]; let startSent=0;
BLOCKS.forEach(function(btxt,bi){
  const blk=document.createElement("div"); blk.className="blk";
  const dot=document.createElement("span"); dot.className="dot"; dot.textContent="●"; blk.appendChild(dot);
  const body=document.createElement("div"); body.className="btext"; blk.appendChild(body);
  const parts=[];
  btxt.split(/\n+/).forEach(function(line){ line=line.trim(); if(!line) return;
    line.split(/(?<=[.!?])\s+/).forEach(function(s){ s=s.trim(); if(s) parts.push(s); }); });
  if(!parts.length) parts.push(btxt.trim());
  parts.forEach(function(stext){
    const sEl=document.createElement("span"); sEl.className="sent";
    const sIdx=sentences.length, words=[];
    let last=0,mm; const re=/\S+/g;
    while((mm=re.exec(stext))!==null){
      if(mm.index>last) sEl.appendChild(document.createTextNode(stext.slice(last,mm.index)));
      const w=document.createElement("span"); w.className="w"; w.textContent=mm[0];
      sEl.appendChild(w); words.push({el:w,ce:mm.index+mm[0].length}); last=mm.index+mm[0].length;
    }
    if(last<stext.length) sEl.appendChild(document.createTextNode(stext.slice(last)));
    sEl.appendChild(document.createTextNode(" "));
    sEl.addEventListener("click",function(){ playFrom(sIdx); });
    body.appendChild(sEl);
    sentences.push({block:bi,text:stext,el:sEl,words:words});
  });
  doc.appendChild(blk);
});
for(let i=0;i<sentences.length;i++){ if(sentences[i].block>=START_BLOCK){ startSent=i; break; } }

let voice=null, rate=1.0, cur=-1, playing=false;
function pickVoice(){ const vs=speechSynthesis.getVoices();
  if(WANT_VOICE){ const w=WANT_VOICE.toLowerCase();
    voice=vs.find(v=>v.name.toLowerCase()===w)||vs.find(v=>v.name.toLowerCase().indexOf(w)>=0)||null; } }
if("onvoiceschanged" in speechSynthesis) speechSynthesis.onvoiceschanged=pickVoice;
pickVoice();
rate=1.0; if(WANT_WPM){ const n=parseInt(WANT_WPM,10); if(n) rate=Math.min(2,Math.max(.5,Math.round(n/180*10)/10)); }
rateEl.value=rate; ratev.textContent=rate.toFixed(1)+"x";

function setMeta(i){ const s=sentences[i]; metaEl.textContent=(i+1)+" / "+sentences.length+" sentences"+
  (s?"  ·  block "+(s.block+1)+"/"+BLOCKS.length:""); }
function setPlay(){ btnPlay.innerHTML = playing ? "&#9208;" : "&#9658;"; }
function clearWords(s){ for(const w of s.words){ w.el.classList.remove("wread","wcur"); } }
function markSentence(i){
  for(let j=0;j<sentences.length;j++){ const s=sentences[j];
    s.el.classList.toggle("read",j<i); s.el.classList.toggle("cur",j===i); if(j!==i) clearWords(s); }
  const el=sentences[i]&&sentences[i].el;
  if(el){ const r=el.getBoundingClientRect();
    if(r.top<86||r.bottom>window.innerHeight*0.68) el.scrollIntoView({block:"center",behavior:"smooth"}); }
  setMeta(i);
}
function markWord(s,ci){ let idx=-1;
  for(let k=0;k<s.words.length;k++){ if(s.words[k].ce>ci){ idx=k; break; } }
  if(idx<0) idx=s.words.length-1;
  for(let k=0;k<s.words.length;k++){ const w=s.words[k].el;
    w.classList.toggle("wread",k<idx); w.classList.toggle("wcur",k===idx); }
}
function speakFrom(i){
  speechSynthesis.cancel();
  if(i<0||i>=sentences.length){ playing=false; setPlay(); return; }
  cur=i; markSentence(i);
  const s=sentences[i], u=new SpeechSynthesisUtterance(s.text);
  if(voice) u.voice=voice; u.rate=rate;
  u.onboundary=function(ev){ if(typeof ev.charIndex==="number") markWord(s,ev.charIndex); };
  u.onend=function(){ if(playing && cur===i) speakFrom(i+1); };
  playing=true; setPlay();
  speechSynthesis.speak(u);
}
function playFrom(i){ overlay.classList.add("hidden"); speakFrom(i); }
function toggle(){
  if(speechSynthesis.paused){ speechSynthesis.resume(); playing=true; setPlay(); return; }
  if(speechSynthesis.speaking){ speechSynthesis.pause(); playing=false; setPlay(); return; }
  playFrom(cur<0?startSent:cur);
}
document.getElementById("btnPrev").onclick=function(){ playFrom(Math.max(0,cur-1)); };
document.getElementById("btnNext").onclick=function(){ playFrom(Math.min(sentences.length-1,(cur<0?startSent:cur)+1)); };
document.getElementById("btnTop").onclick=function(){ playFrom(0); };
document.getElementById("btnFull").onclick=function(){ playFrom(0); };
btnPlay.onclick=toggle;
document.getElementById("btnClose").onclick=function(){ speechSynthesis.cancel(); window.close(); };
overlay.onclick=function(){ playFrom(startSent); };
rateEl.oninput=function(){ rate=parseFloat(rateEl.value); ratev.textContent=rate.toFixed(1)+"x";
  if(speechSynthesis.speaking||speechSynthesis.paused) speakFrom(cur<0?startSent:cur); };
document.addEventListener("keydown",function(e){
  if(e.target&&e.target.tagName==="INPUT") return;
  if(e.code==="Space"){ e.preventDefault(); toggle(); }
  else if(e.key==="ArrowRight"){ e.preventDefault(); playFrom(Math.min(sentences.length-1,(cur<0?startSent:cur)+1)); }
  else if(e.key==="ArrowLeft"){ e.preventDefault(); playFrom(Math.max(0,cur-1)); }
  else if(e.key==="r"||e.key==="R"){ playFrom(0); }
  else if(e.key==="Escape"){ speechSynthesis.cancel(); window.close(); }
});
setMeta(startSent); markSentence(startSent); cur=startSent;
window.addEventListener("load",function(){ setTimeout(function(){
  try{ speakFrom(startSent); }catch(e){}
  setTimeout(function(){ if(!speechSynthesis.speaking) overlay.classList.remove("hidden"); },450);
},120); });
</script></body></html>
'''


def build_view_html(blocks, voice, rate, start_block):
    return (VIEW_TEMPLATE
            .replace("__BLOCKS_JSON__", json.dumps(blocks))
            .replace("__VOICE__", json.dumps(voice or ""))
            .replace("__RATE_WPM__", json.dumps(rate or ""))
            .replace("__START_BLOCK__", json.dumps(int(start_block))))


def launch_panel(blocks, voice, rate, start_block, dry):
    """Write the panel's JSON input and launch the native floating panel.
    Returns True on success, False if it couldn't be written/launched."""
    try:
        with open(PANEL_JSON, "w", encoding="utf-8") as f:
            json.dump({"blocks": blocks, "voice": voice, "rate": rate,
                       "start_block": int(start_block)}, f)
    except Exception:
        return False
    if dry:
        return True
    stop_speech(dry)  # the panel does the audio
    subprocess.run(["pkill", "-x", "say_panel"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        subprocess.Popen([PANEL_BIN, PANEL_JSON], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except Exception:
        return False


def launch_view(path, dry):
    """Open the popup as a chromeless `--app` window if the browser is a
    Chromium variant; otherwise open it as a normal window. Returns (name, ok)."""
    if dry:
        return ("(dry)", True)
    browser = (read_config().get("browser") or DEFAULT_BROWSER).strip()
    url = "file://" + path
    binp = BROWSER_BINS.get(browser.lower())
    # Chromeless path: run the Chromium binary directly with --app. This is safe
    # for Chrome/Brave/Edge/Chromium (they route a second invocation to a new
    # app window). It is NOT done for Arc, which would error "already open".
    if binp and os.path.exists(binp):
        args = [binp, "--app=" + url, "--window-size=600,720", "--window-position=140,110"]
        try:
            subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return (browser, True)
        except Exception:
            pass
    # Fallback: open as a normal window/tab via LaunchServices (`open -a` routes
    # to a running app cleanly, so Arc gets a tab instead of the error dialog).
    cmd = ["open"] + (["-a", browser] if browser else []) + [path]
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception:
        subprocess.Popen(["open", path], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return (browser, False)


def cmd_show(transcript_path, dry, start_at_top=False, force_web=False):
    blocks = clean_blocks(transcript_path or "")
    if not blocks:
        block("Nothing to read — no previous response found.")
    # Guard against a pathologically long response.
    cap = int(os.environ.get("CLAUDE_SAY_MAXCHARS", "8000")) * 3
    while len(blocks) > 1 and sum(len(b) for b in blocks) > cap:
        blocks.pop(0)
    start_block = 0 if start_at_top else len(blocks) - 1
    voice, rate = resolve_voice_rate()
    where = "top" if start_at_top else "final part"

    if not force_web:
        ensure_panel_built()  # compile from source on first use if needed

    # Preferred: the native floating panel — system voice, floats over fullscreen.
    if not force_web and os.path.exists(PANEL_BIN):
        if launch_panel(blocks, voice, rate, start_block, dry):
            if dry:
                sys.stdout.write("PANEL blocks={} start_block={}\n".format(len(blocks), start_block))
                sys.exit(0)
            block("Opening the floating read-along panel from the {} — it stays on top of "
                  "fullscreen and uses your system voice; click a sentence to jump, space to "
                  "pause, Esc to close. (`/say web` for the browser version.)".format(where))
        # if the panel could not launch, fall through to the browser version

    # Fallback: chromeless browser popup.
    try:
        with open(VIEW_PATH, "w", encoding="utf-8") as f:
            f.write(build_view_html(blocks, voice, rate, start_block))
    except Exception as e:
        block("Could not write the read-along view: {}".format(e))
    if dry:
        sys.stdout.write("WROTE_VIEW {} blocks={} start_block={}\n".format(
            VIEW_PATH, len(blocks), start_block))
        sys.exit(0)
    stop_speech(dry)  # the browser does the audio here
    name, chromeless = launch_view(VIEW_PATH, dry)
    tail = "" if chromeless else (" (opened as a normal window — for a chromeless popup set a "
                                  "Chromium browser, e.g. `/say browser \"Google Chrome\"`)")
    block("Opening read-along popup in {} from the {} — click any sentence to read from there, "
          "space to pause.{}".format(name, where, tail))


# --------------------------------------------------------------------------- #
def main():
    raw = sys.stdin.read()
    try:
        data = json.loads(raw)
    except Exception:
        sys.exit(0)  # Not parseable -> let the prompt through untouched.

    prompt = (data.get("prompt") or "").strip()

    m = re.match(r"^/say\b\s*(.*)$", prompt, re.IGNORECASE | re.DOTALL)
    if m:
        arg = m.group(1).strip()
    elif SENTINEL in prompt:
        arg = ""  # bare `/say` that arrived as the expanded command body
    else:
        sys.exit(0)  # Normal prompt -> pass through, write nothing to stdout.

    dry = bool(os.environ.get("CLAUDE_SAY_DRYRUN"))
    tp = data.get("transcript_path")
    low = arg.lower()

    if low in ("stop", "off"):
        stop_speech(dry)
        block("Stopped reading aloud.")
    elif low in ("voices", "list", "list voices"):
        cmd_voices()
    elif low in ("config", "settings", "status"):
        cmd_config()
    elif low in ("reset", "clear", "default", "defaults"):
        cmd_reset(dry)
    elif low in ("panel on", "visual on", "show on", "view on", "default panel", "popup on"):
        cfg = read_config(); cfg["visual"] = "on"; write_config(cfg)
        block("Plain /say now opens the read-along panel by default. "
              "(`/say panel off` for audio-only; `/say show` is always a one-off.)")
    elif low in ("panel off", "visual off", "show off", "view off", "default audio", "popup off"):
        cfg = read_config(); cfg.pop("visual", None); write_config(cfg)
        block("Plain /say is now audio-only (reads the final block). "
              "Use `/say show` to open the panel on demand.")
    elif low in ("web full", "show web full"):
        cmd_show(tp, dry, start_at_top=True, force_web=True)
    elif low in ("web", "webview", "show web", "show browser", "browser-view"):
        cmd_show(tp, dry, start_at_top=False, force_web=True)
    elif low in ("show full", "show all", "full show", "show everything", "view full", "view all"):
        cmd_show(tp, dry, start_at_top=True)
    elif low in ("show", "view", "visual", "read", "readalong", "read-along", "watch", "panel", "float"):
        cmd_show(tp, dry, start_at_top=False)
    elif low in ("full", "all", "everything", "entire"):
        cmd_speak(tp, dry, scope="full")
    elif low in ("final", "last", "this"):
        cmd_speak(tp, dry, scope="final")
    elif low.startswith("browser"):
        cmd_set_browser(arg[len("browser"):].strip(), dry)
    elif low.startswith("voice"):
        cmd_set_voice(arg[len("voice"):].strip(), dry)
    elif low.startswith("rate") or low.startswith("speed"):
        token = arg.split(None, 1)
        cmd_set_rate(token[1].strip() if len(token) > 1 else "", dry)
    elif arg == "":
        if read_config().get("visual", "").lower() in ("1", "on", "true", "yes"):
            cmd_show(tp, dry, start_at_top=False)
        else:
            cmd_speak(tp, dry, scope="final")
    else:
        block("Unknown /say option '{}'. Try: (nothing), full, show, show full, web, stop, "
              "voice <name>, rate <wpm>, browser <name>, voices, visual on|off, config, reset.".format(arg))


if __name__ == "__main__":
    main()
