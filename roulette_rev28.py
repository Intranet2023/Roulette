#!/usr/bin/env python3
"""
Steel City Roulette — Rev24 (Gold Center + Improved Ball + Persistent Bank)

What's new in this revision:
- **Improved ball physics**:
  • Smooth radial drift using outer/inner track radii.
  • Lightweight "deflector" bumps near drop speed for a more organic wobble (with subtle ticks).
  • Pocket selection at drop time with Gaussian scatter; decaying ring bounce.

- **Persistent Player Bank**:
  • A separate "Bank" you can stash money into across sessions. Saved in bank_state.json next to the script.
  • "BANK +" deposits (by selected chip) and automatically *removes the same amount from chips on the table* first;
    if the deposit exceeds what's on the table, the remainder comes from your rack (bankroll) if available.
  • "BANK −" withdraws (by selected chip) from the Bank into your rack (bankroll) at any time.
  • HUD shows: You / On Table / **Bank** / AI On Table / AI count.
  • Modal warns when you’re out of rack money; if you have money in the Bank, it offers **WITHDRAW ALL**.

- **Betting layout**: retains earlier fixes (no overlap; columns row between grid and even-money; alignment for streets/six‑lines).
- **Special bets**: standard corners, splits, six‑lines, columns, dozens, even‑money, **edge/topline (0‑00‑1‑2‑3 @ 6:1)**,
  and **zero corner (0‑1‑2‑3 @ 8:1)** pad on the zero area.
- **Wheel**: gold center hub and finial.

Hotkeys:
  SPACE spin • 1–6 chip • U undo • C clear • R rebet • / chat • S settings
  b deposit selected chip to Bank (first pulls same from table), B deposit all from table
  n withdraw selected chip from Bank, N withdraw all from Bank
"""

import pygame
from pygame import gfxdraw
import math, random, time, os, subprocess, shutil, threading, queue, platform, json

TITLE = "Steel City Roulette"
VERSION = "Rev24"
VIRTUAL_W, VIRTUAL_H = 2240, 1260
CHIP_SET = [1,5,10,25,100,500]
START_BANKROLL = 1000
AI_START_BANKROLL = 1000
TABLE_MIN = 5
TABLE_MAX = 5000
POPUP_DURATION = 4.0
RESULT_HOLD = 1.3

# --- Wheel / Ball physics tuning ---
WHEEL_SPEED_INIT_RANGE = (5.4, 8.0)
BALL_SPEED_INIT_RANGE  = (16.0, 20.0)
WHEEL_FRICTION = 0.990
BALL_FRICTION  = 0.982
LOCKIN_SMOOTH = 1.6
BOUNCE_DUR = 1.0
LOCKIN_THRESHOLD = 4.0

BALL_R_OUTER = 0.965   # high-speed track radius (as fraction of wheel R)
BALL_R_INNER = 0.860   # drop/bounce track radius
DEFLECTOR_COUNT = 12   # diamonds/deflectors around the bowl (approx)
DEFLECTOR_MIN_FRAC = 0.35  # start bumping once speed < this fraction of initial

SKYLINE_PATH = os.path.join(os.path.dirname(__file__), "assets", "pittsburgh.png")
SKYLINE_ALPHA = 220

# Persistent bank storage
BANK_FILE = os.path.join(os.path.dirname(__file__), "bank_state.json")

class Theme:
    bg=(17,19,24); panel=(28,30,36); panel_hi=(36,39,48); text=(236,238,243)
    muted=(179,182,189); accent=(99,152,255); grid=(78,80,88); win_glow=(255,220,120,110)
    good=(46,204,113); bad=(231,76,60)
    ai_colors=[(98,168,255),(255,140,140),(184,150,255)]
    felt_pad=(18,20,26,210)
    pad_split=(80,180,255,55); pad_corner=(255,200,120,60); pad_six=(190,160,255,55); pad_col=(160,210,160,55)
    pad_edge=(255,215,0,70)  # gold tint for the Edge (basket) bet

RED={1,3,5,7,9,12,14,16,18,19,21,23,25,27,30,32,34,36}
AMER=[0,28,9,26,30,11,7,20,32,17,5,22,34,15,3,24,36,13,1,'00',27,10,25,29,12,8,19,31,18,6,21,33,16,4,23,35,14,2]

def clamp(v,a,b): return max(a,min(b,v))
def angle_diff(a,b): return (a-b+math.pi)%(2*math.pi)-math.pi

def draw_rounded(surf,rect,color,rad=12):
    x,y,w,h=rect; r=min(rad,w//2,h//2)
    pygame.draw.rect(surf,color,(x+r,y,w-2*r,h)); pygame.draw.rect(surf,color,(x,y+r,w,h-2*r))
    for cx,cy in [(x+r,y+r),(x+w-r-1,y+r),(x+r,y+h-r-1),(x+w-r-1,y+h-r-1)]:
        gfxdraw.aacircle(surf,cx,cy,r,color); gfxdraw.filled_circle(surf,cx,cy,r,color)

def soft_shadow(surf, rect, blur=18, spread=6, col=(0,0,0,130)):
    x,y,w,h=rect; base=pygame.Surface((w+blur*2,h+blur*2), pygame.SRCALPHA)
    for i in range(blur,0,-1):
        a=int(col[3]*(i/blur)**2); draw_rounded(base,(blur-i,blur-i,w+2*i,h+2*i),(col[0],col[1],col[2],a),14+i//3)
    surf.blit(base,(x-blur,y-blur))

def chip_surface(font,value,selected=False,scale=1.0, alpha=None, tint=None, tag=None):
    size=int(38*scale); s=pygame.Surface((size,size),pygame.SRCALPHA); cx=cy=size//2
    ring=(205,205,220)
    if value<=1: ring=(220,220,220)
    elif value<=5: ring=(82,196,26)
    elif value<=10: ring=(102,178,255)
    elif value<=25: ring=(66,133,244)
    elif value<=100: ring=(250,129,0)
    else: ring=(186,85,211)
    gfxdraw.filled_circle(s,cx,cy,cx,(0,0,0,64))
    gfxdraw.filled_circle(s,cx,cy,cx-2,(246,248,252,255))
    gfxdraw.filled_circle(s,cx,cy,cx-6,ring)
    gfxdraw.filled_circle(s,cx,cy,cx-12,(246,248,252,255))
    if tint:
        pygame.draw.circle(s, (*tint,90), (cx,cy), cx-6, 6)
        pygame.draw.circle(s, (*tint,140), (cx,cy), 6)
    if selected: pygame.draw.circle(s,(99,152,255),(cx,cy),cx-4,2)
    t=font.render(str(value),True,(30,33,40)); s.blit(t,t.get_rect(center=(cx,cy)))
    if tag:
        lab=font.render(tag,True,(255,255,255))
        b=pygame.Surface((lab.get_width()+8, lab.get_height()+2), pygame.SRCALPHA)
        draw_rounded(b,(0,0,b.get_width(),b.get_height()), (*tint,180) if tint else (0,0,0,160), 6)
        b.blit(lab,(4,1)); s.blit(b,(size-b.get_width()-2,2))
    if alpha is not None: s.set_alpha(alpha)
    return s

def noise_whoosh(ms=220, vol=0.12, sr=44100):
    import random
    n=int(sr*(ms/1000.0)); buf=bytearray(); y=0.0
    for i in range(n):
        white = (random.random()*2-1.0)
        y = 0.93*y + 0.07*white
        s=int(max(-1.0,min(1.0,y))*32767*vol)
        buf+=s.to_bytes(2,"little",signed=True)
    return pygame.mixer.Sound(buffer=bytes(buf))

def click(ms=18, vol=0.25, sr=44100):
    n=int(sr*(ms/1000.0)); buf=bytearray()
    for i in range(n):
        env=1.0 - i/n
        v=math.sin(2*math.pi*1800*(i/sr))*env
        s=int(max(-1.0,min(1.0,v))*32767*vol)
        buf+=s.to_bytes(2,"little",signed=True)
    return pygame.mixer.Sound(buffer=bytes(buf))

# --- Audio robustness helpers ---
class _NullChan:
    def play(self, *a, **k): pass
    def set_volume(self, *a, **k): pass
    def stop(self): pass
    def fadeout(self, *a, **k): pass
    def get_busy(self): return False

class SoundMgr:
    def __init__(self, sfx_volume=0.7):
        self.sfx=sfx_volume
        self.enabled = pygame.mixer.get_init() is not None
        if not self.enabled:
            self.roll = self.tick = self.clack = None
            self.ch_roll = self.ch_tick = self.ch_clack = _NullChan()
            return
        try:
            self.roll = noise_whoosh(ms=200, vol=0.28)
            self.tick = click(ms=16, vol=0.25)
            self.clack = click(ms=70, vol=0.30)
        except Exception:
            self.roll=self.tick=self.clack=None
        self.ch_roll=pygame.mixer.Channel(1)
        self.ch_tick=pygame.mixer.Channel(2)
        self.ch_clack=pygame.mixer.Channel(3)

    def start_roll(self):
        if self.roll and not self.ch_roll.get_busy():
            self.ch_roll.play(self.roll, loops=-1)
            self.ch_roll.set_volume(0,0)

    def fadeout_roll(self, ms=350):
        try: self.ch_roll.fadeout(ms)
        except Exception: self.ch_roll.stop()

    def stop_roll(self): self.ch_roll.stop()

    def update_roll_pan(self, theta, speed01):
        if not self.enabled: return
        base = 0.08 + 0.35*speed01
        l = (0.5+0.5*math.sin(theta))*0.5 + 0.5
        r = (0.5+0.5*math.sin(theta+math.pi))*0.5 + 0.5
        self.ch_roll.set_volume(base*l*self.sfx, base*r*self.sfx)

    def play_tick(self, vol=1.0):
        if self.tick and self.enabled:
            v=self.sfx*0.6*vol; self.ch_tick.set_volume(v,v); self.ch_tick.play(self.tick)

    def play_clack(self):
        if self.clack and self.enabled:
            v=self.sfx*0.9; self.ch_clack.set_volume(v,v); self.ch_clack.play(self.clack)

def fmt_money(n:int)->str: return f"${n:,}"

# ---------- Dealer with AI TTS (LLM) primary, system TTS fallback ----------
class Dealer:
    """
    Dealer voice with AI TTS (LLM) as primary backend.
    Configure via env:
        AI_VOICE_ENDPOINT : HTTP endpoint for LLM TTS (e.g., http://localhost:5005/tts)
        AI_VOICE_API_KEY  : optional Bearer token
        AI_VOICE_VOICE    : voice/model name (e.g., "Dealer")
        AI_VOICE_FMT      : "wav" or "ogg" (wav recommended)
    Fallbacks: macOS 'say' or pyttsx3 if AI endpoint is unavailable.
    """
    def __init__(self, enable=True, prefer_voice="Samantha", fallback_voice="Tessa", rate=160):
        self.enable = enable
        self.prefer_voice = prefer_voice
        self.fallback_voice = fallback_voice
        self.rate = rate  # words/min; mapped to speed ~ rate/160

        # AI voice config
        self.ai_voice_endpoint = os.environ.get("AI_VOICE_ENDPOINT", "").strip()
        self.ai_voice_api_key  = os.environ.get("AI_VOICE_API_KEY", "").strip()
        self.ai_voice_voice    = os.environ.get("AI_VOICE_VOICE", "Dealer").strip()
        self.ai_voice_format   = os.environ.get("AI_VOICE_FMT", "wav").strip().lower()
        self.use_ai_voice = bool(self.ai_voice_endpoint)

        # System TTS fallbacks
        self._say_path=shutil.which("say") if platform.system()!="Windows" else None
        self.use_say = bool(self._say_path)
        self.engine=None
        if not self.use_say:
            try:
                import pyttsx3
                self.engine=pyttsx3.init()
                self.engine.setProperty('rate', rate); self.engine.setProperty('volume', 0.9)
            except Exception: self.engine=None

        # Voice mixer channel
        try:
            self.voice_ch = pygame.mixer.Channel(0)
            self.voice_enabled = pygame.mixer.get_init() is not None
        except Exception:
            self.voice_ch = None
            self.voice_enabled = False

        self.q=queue.Queue(); self._stop=False
        self._thread=threading.Thread(target=self._run, daemon=True); self._thread.start()

    def say(self, text:str): self.q.put(text)
    def stop(self): self._stop=True; self.q.put(None)

    def _run(self):
        import time
        while not self._stop:
            t=self.q.get()
            if t is None: break
            text=t.strip()
            if not self.enable or not text: continue

            # 1) AI voice first
            if self.use_ai_voice and self.voice_enabled:
                snd=None
                try:
                    snd=self._ai_tts_sound(text)
                except Exception:
                    snd=None
                if snd is not None:
                    try:
                        self.voice_ch.set_volume(0.95)
                        self.voice_ch.play(snd)
                        while self.voice_ch.get_busy() and not self._stop:
                            time.sleep(0.01)
                        continue
                    except Exception:
                        pass

            # 2) Fallback to system TTS
            try:
                if self.use_say:
                    res=subprocess.run([self._say_path, "-v", self.prefer_voice, "-r", str(self.rate), text],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    if res.returncode!=0 and self.fallback_voice:
                        subprocess.run([self._say_path, "-v", self.fallback_voice, "-r", str(self.rate), text],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                elif self.engine:
                    self.engine.say(text); self.engine.runAndWait()
            except Exception:
                pass

    def _ai_tts_sound(self, text:str):
        """
        POST AI_VOICE_ENDPOINT with {"text","voice","speed","format"}.
        Accepts raw audio (audio/wav|ogg|mp3) or JSON with base64 under 'audio'/'audio_base64'.
        Returns pygame.mixer.Sound or None.
        """
        import requests, base64, tempfile
        headers={}
        if self.ai_voice_api_key: headers["Authorization"]=f"Bearer {self.ai_voice_api_key}"
        payload={"text":text,"voice":self.ai_voice_voice,"speed":float(clamp(self.rate/160.0,0.5,2.0)),"format":self.ai_voice_format}
        r=requests.post(self.ai_voice_endpoint, json=payload, headers=headers, timeout=12)
        if not r.ok: return None
        ct=r.headers.get("Content-Type","").lower()

        def _load_to_sound(raw:bytes, suf:str):
            with tempfile.NamedTemporaryFile(delete=False, suffix=suf) as f:
                f.write(raw); tmp=f.name
            try:
                return pygame.mixer.Sound(tmp)
            finally:
                try: os.unlink(tmp)
                except Exception: pass

        if "application/json" in ct:
            data=r.json(); b64=data.get("audio") or data.get("audio_base64")
            if not b64: return None
            raw=base64.b64decode(b64)
            suf=".wav" if self.ai_voice_format=="wav" else (".ogg" if self.ai_voice_format=="ogg" else ".wav")
            return _load_to_sound(raw,suf)
        else:
            suf=".wav" if "wav" in ct else (".ogg" if "ogg" in ct else ".mp3")
            return _load_to_sound(r.content,suf)

class TinyLLM:
    def __init__(self):
        self.ollama_model=os.environ.get("OLLAMA_MODEL","").strip()
        self.openai_key=os.environ.get("OPENAI_API_KEY","").strip()
        self.system=("You are a concise, friendly roulette dealer for Steel City Roulette. "
                     "Answer in 1–3 short sentences. Accurate rules and payouts. No guaranteed-profits.")
        self.kb=[
            ("payout","What are roulette payouts?",
             "Common payouts: Straight 35:1, Split 17:1, Street 11:1, Corner 8:1, Six‑line 5:1, Dozen/Column 2:1, Even‑money 1:1. American top line 0‑00‑1‑2‑3 pays 6:1."),
            ("rules","How do spins work?",
             "Place chips while betting is open. I call 'No more bets', spin wheel and ball in opposite directions, ball drops into a pocket, and I pay winners."),
            ("edge","House edge?",
             "American (00) house edge ~5.26%. European (single‑zero) ~2.70%."),
            ("tips","Any tips?",
             "Set a budget, understand payouts, and remember each spin is independent. Even‑money bets have lower variance; single numbers have higher variance."),
            ("topline","What is the top line?",
             "Top line is 0‑00‑1‑2‑3 on American wheels; pays 6:1."),
        ]

    def ask(self, question:str)->str:
        q=question.strip()
        if not q: return "Ask me about rules, payouts, or bet types."
        if self.ollama_model:
            try:
                import requests
                req={"model": self.ollama_model, "prompt": self.system + "\nQ: " + q + "\nA:", "stream": False}
                r=requests.post("http://localhost:11434/api/generate", json=req, timeout=8)
                if r.ok:
                    j=r.json(); txt=j.get("response","").strip()
                    if txt: return txt
            except Exception: pass
        if self.openai_key:
            try:
                import requests
                headers={"Authorization": f"Bearer {self.openai_key}", "Content-Type":"application/json"}
                payload={"model":"gpt-4o-mini","messages":[{"role":"system","content":self.system},{"role":"user","content":q}],
                         "max_tokens":150, "temperature":0.5}
                r=requests.post("https://api.openai.com/v1/chat/completions", headers=headers, json=payload, timeout=10)
                if r.ok:
                    j=r.json(); txt=j["choices"][0]["message"]["content"].strip()
                    if txt: return txt
            except Exception: pass
        ql=q.lower(); best=None; best_score=0
        for tag,title,ans in self.kb:
            score=sum(1 for w in title.lower().split() if w in ql)
            if score>best_score: best=(tag,ans); best_score=score
        if best: return best[1]
        return "Try: 'What does a street pay?' or 'What's the house edge?'"

class AIPlayer:
    def __init__(self, name, color, strategy, bankroll=AI_START_BANKROLL):
        self.name=name; self.color=color; self.strategy=strategy; self.bankroll=bankroll
        self.bets={}
    def clear(self): self.bets.clear()
    def visual_color(self): return self.color
    def schedule_bets(self, game):
        acts=self.strategy(self, game)
        fac=max(0.2, game.ai_aggr)
        scaled=[(k, max(game.table_min, int(round(a*fac)) )) for (k,a) in acts]
        return [(0.35+i*0.4+random.random()*0.4, k, a) for i,(k,a) in enumerate(scaled)]
    def place(self, key, amount, game):
        if amount<game.table_min: amount=game.table_min
        if self.bankroll<amount: return False
        cur=sum(self.bets.values())
        if cur+amount>game.table_max: return False
        self.bankroll-=amount; self.bets[key]=self.bets.get(key,0)+amount; return True

def strat_red_flat(ai, game):
    acts=[ (('even','red'), 25) ]
    if random.random()<0.35:
        row=random.randint(1,12); acts.append( (('street', row), 10) )
    if random.random()<0.2:
        acts.append( (('straight', 0), 5) )
    return acts

def strat_street_hunter(ai, game):
    r1=random.randint(1,12); r2=random.randint(1,12)
    acts=[ (('street', r1), 10), (('street', r2), 10) ]
    if random.random()<0.4:
        dz=random.randint(1,3); acts.append((('dozen',dz), 15))
    return acts

def strat_topline_zero(ai, game):
    acts=[ (('topline',1), 10) ]
    if random.random()<0.7: acts.append((('straight','00'), 5))
    if random.random()<0.7: acts.append((('straight',0), 5))
    return acts

def smooth_damp(current, target, current_velocity, smooth_time, dt):
    smooth_time = max(1e-4, smooth_time)
    omega = 2.0 / smooth_time
    x = omega * dt
    exp = 1.0 / (1.0 + x + 0.48*x*x + 0.235*x*x*x)
    change = current - target
    target_temp = current - change
    temp = (current_velocity + omega * change) * dt
    new_velocity = (current_velocity - omega * temp) * exp
    new_value = target_temp + (change + temp) * exp
    return new_value, new_velocity

class Game:
    def __init__(self, win_w=1600, win_h=950, ai_count=3):
        pygame.init()
        # Audio mixer guard (gracefully continue if no audio device)
        try:
            pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
        except Exception:
            pass

        pygame.display.set_caption(f"{TITLE} — {VERSION}")
        self.window=pygame.display.set_mode((win_w,win_h), pygame.RESIZABLE|pygame.SCALED)
        self.canvas=pygame.Surface((VIRTUAL_W,VIRTUAL_H), pygame.SRCALPHA).convert_alpha()
        self.clock=pygame.time.Clock(); self.t=Theme()
        self.font=pygame.font.SysFont("Segoe UI, Helvetica, Arial",22)
        self.small=pygame.font.SysFont("Segoe UI, Helvetica, Arial",16)
        self.big=pygame.font.SysFont("Segoe UI, Helvetica, Arial",36,bold=True)

        self.show_skyline=True
        self.result_hold=RESULT_HOLD
        self.wheel_fric=WHEEL_FRICTION
        self.ball_fric=BALL_FRICTION
        self.voice_rate=160
        self.ai_aggr=1.0
        self.sfx_volume=0.7
        self.wheel_speed_boost=1.0
        self.chatter_mode=1  # 0 Off, 1 Normal, 2 Lively

        self.snd=SoundMgr(self.sfx_volume)
        self.dealer=Dealer(enable=True, prefer_voice="Samantha", fallback_voice="Tessa", rate=self.voice_rate)
        self.brain=TinyLLM()

        # Persistent bank
        self.bank = self._load_bank()

        self.bankroll=START_BANKROLL; self.table_min=TABLE_MIN; self.table_max=TABLE_MAX
        self.chips=list(CHIP_SET); self.chip_i=1
        self.bets={}; self.snap_before_spin={}
        self.state='BETTING'
        self.spin_sub='free'
        self.spin_start=0.0
        self.wheel_ang=0.0; self.ball_ang=0.0; self.target=None
        self.wheel_speed=0.0; self.ball_speed=0.0; self.ball_speed0=1.0
        self.ball_r_frac=BALL_R_OUTER
        self.buttons=[]; self.chip_buttons=[]; self.stack_buttons=[]

        self.result=None; self.dolly_rect=None
        self.winners=[]; self.losers=[]
        self.win_glow_rects=[]; self.win_glow_until=0.0
        self.payout_display_until=0.0; self.result_hold_until=0.0
        self.transfers=[]
        self.tray_pos=None
        self.popup_until=0.0; self.popup_data=(0,0)

        # Banner + modal for "out of money"
        self.banner_text=None; self.banner_until=0.0
        self.modal_open=False; self.modal_kind=None; self.modal_buttons=[]

        # Physics helpers
        self.prev_rel=None; self.rel_dir_sign=-1
        self.lock_rel=0.0; self.lock_vel=0.0; self.rel_lock_target=0.0
        self.rel_entry_vel=0.0
        self.bounce_events=[]
        self.bounce_amp=0.0; self.bounce_w=14.0; self.bounce_decay=3.6
        self.def_phase=random.random()*math.tau
        self._last_def_idx=None

        self.skyline=None
        try:
            if os.path.exists(SKYLINE_PATH):
                self.skyline=pygame.image.load(SKYLINE_PATH).convert_alpha()
        except Exception: self.skyline=None

        self.ai_pool=[("Maya", self.t.ai_colors[0], strat_red_flat),
                      ("Rico", self.t.ai_colors[1], strat_street_hunter),
                      ("Ivy",  self.t.ai_colors[2], strat_topline_zero)]
        self.ai=[]; self.ai_events=[]; self.ai_piles=[]
        self.set_ai_count(ai_count, announce=False)
        self.dealer.say("Place your bets, please.")
        self.schedule_ai()

        self.show_settings=False; self.settings_sel=0
        self.chat_open=False; self.chat_input=""; self.chat_log=[]; self.chat_busy=False

        self.history_results=[]; self.history_nets=[]; self.player_net_total=0

    # ---- Persistent bank I/O ----
    def _load_bank(self):
        try:
            with open(BANK_FILE,"r",encoding="utf-8") as f:
                data=json.load(f)
            v=int(data.get("bank",0))
            return max(0,v)
        except Exception:
            return 0

    def _save_bank(self):
        try:
            with open(BANK_FILE,"w",encoding="utf-8") as f:
                json.dump({"bank": int(self.bank), "ts": time.time()}, f)
        except Exception:
            pass

    def set_ai_count(self, n:int, announce=True):
        n=clamp(n,0,len(self.ai_pool))
        if self.state!='BETTING':
            self._pending_ai_count=n; return
        cur=len(self.ai)
        if n==cur: return
        if n<cur:
            for bot in self.ai[n:]:
                bot.bankroll += sum(bot.bets.values()); bot.bets.clear()
            self.ai=self.ai[:n]
        else:
            for i in range(cur,n):
                name,col,strat=self.ai_pool[i]
                self.ai.append(AIPlayer(name,col,strat,bankroll=AI_START_BANKROLL))
        self.schedule_ai()
        if announce: self.dealer.say(f"Players at the table: {n+1} including you.")

    def seq(self): return AMER
    def on_table(self): return sum(self.bets.values())
    def on_table_ai(self): return sum(sum(ai.bets.values()) for ai in self.ai)

    def layout(self):
        pad=26; wheel_size=int(min(VIRTUAL_H-pad*2,(VIRTUAL_W-pad*3)/2))
        wheel_rect=pygame.Rect(pad,(VIRTUAL_H-wheel_size)//2,wheel_size,wheel_size)
        table_rect=pygame.Rect(wheel_rect.right+pad,pad,VIRTUAL_W-wheel_rect.right-pad*2,VIRTUAL_H-pad*2)
        return wheel_rect, table_rect

    def build_zones(self, table_rect):
        """
        header -> dozens -> grid -> columns -> even-money -> bottom bar
        + Right sidebars for streets and six-lines.
        + Zero side has special pads: Edge (0‑00‑1‑2‑3) and Zero-corner (0‑1‑2‑3).
        """
        zones={}
        header_h=68; header_rect=pygame.Rect(table_rect.x+12,table_rect.y+12,table_rect.w-24,header_h)
        dozens_h=44; dozens_y=header_rect.bottom+14
        grid_top=dozens_y+dozens_h+14

        street_col_w = 90
        sixline_col_w = 110

        controls_reserved=260
        grid_h=int(table_rect.bottom-controls_reserved-grid_top)

        zeros_w=94
        grid_x = table_rect.x+18 + zeros_w + 8
        grid_w = table_rect.w - 36 - zeros_w - 8 - street_col_w - 8 - sixline_col_w
        grid=pygame.Rect(grid_x,grid_top,grid_w,grid_h)
        cell_w,cell_h=grid.w//3,grid.h//12

        zero00_rect=pygame.Rect(grid_x - zeros_w - 8, grid.y, zeros_w, max(cell_h*2-6, 64))
        zero0_rect =pygame.Rect(grid_x - zeros_w - 8, zero00_rect.bottom+6, zeros_w, zero00_rect.h)

        numbers=[]; idx=1; pos_map={}
        for row in range(12):
            for col in range(3):
                r=pygame.Rect(grid.x+col*cell_w+1,grid.y+(11-row)*cell_h+1,cell_w-3,cell_h-3)
                numbers.append(('straight',idx,r)); pos_map[(row+1,col)]=(idx,r); idx+=1

        street_col=pygame.Rect(grid.right+8,grid.y,street_col_w,grid.h); streets=[]
        for r in range(12):
            rr=pygame.Rect(street_col.x,street_col.y+(11-r)*cell_h+1,street_col.w-2,cell_h-3)
            streets.append((f"{r*3+1}-{r*3+3}",r+1,rr))

        dozens=[]; labels=[("1-12",(1,12)),("13-24",(13,24)),("25-36",(25,36))]; dw=(grid.w-12)//3
        for i,(lbl,_rng) in enumerate(labels):
            rr=pygame.Rect(grid.x+i*(dw+6),dozens_y,dw,dozens_h); dozens.append((lbl,i+1,rr))

        col_h=44; col_y=grid.bottom+8
        columns=[]
        for c in range(3):
            rr=pygame.Rect(grid.x + c*cell_w + 2, col_y, cell_w - 6, col_h)
            columns.append((c+1, rr))

        even_y=col_y + col_h + 10
        evens=[]; items=[("RED","red"),("BLACK","black"),("ODD","odd"),("EVEN","even"),("1-18","low"),("19-36","high")]
        ew=(table_rect.w-32-5*8)//6
        for i,(lbl,key) in enumerate(items):
            rr=pygame.Rect(table_rect.x+16+i*(ew+8),even_y,ew,48); evens.append((lbl,key,rr))

        six_col=pygame.Rect(street_col.right+8, grid.y, sixline_col_w, grid.h)
        sixlines=[]
        for r in range(1,12):
            rr=pygame.Rect(six_col.x, six_col.y+(12-r)*cell_h- (cell_h//2)+1, six_col.w-2, cell_h+cell_h-4)
            sixlines.append((r, rr))

        splits=self._build_splits(pos_map)
        corners=self._build_corners(pos_map)

        # Edge / basket and zero-corner composite pads
        zero_union = zero00_rect.union(zero0_rect)
        hh = max(24, (zero_union.h - 8)//2)
        edge_rect = pygame.Rect(zero_union.x, zero_union.y, zero_union.w, hh)
        corner0123_rect = pygame.Rect(zero_union.x, zero_union.y + hh + 6, zero_union.w, zero_union.h - hh - 6)
        edges=[('topline', edge_rect)]
        corners.append(((0,1,2,3), corner0123_rect))

        bot_bar=pygame.Rect(table_rect.x+16, table_rect.bottom-84, table_rect.w-32, 68)

        zones['header']=header_rect; zones['grid']=grid; zones['numbers']=numbers; zones['num_rect']={n:r for (t,n,r) in numbers}
        zones['streets']=streets; zones['dozens']=dozens; zones['even']=evens
        zones['zeros']=[('00','00',zero00_rect), ('0',0,zero0_rect)]
        zones['zero_rects']={ '00': zero00_rect, 0: zero0_rect }
        zones['columns']=columns
        zones['splits']=splits
        zones['corners']=corners
        zones['sixlines']=sixlines
        zones['edge']=edges
        zones['bot_bar']=bot_bar
        return zones

    def _build_splits(self, pos_map):
        splits=[]
        for r in range(1,13):
            for c in range(3):
                num,rect=pos_map[(r,c)]
                if c<2:
                    mid=pygame.Rect(rect.right-4, rect.y+rect.h//2-6, 8, 12)
                    splits.append(((num, num+1), mid))
                if r<12:
                    mid=pygame.Rect(rect.x+rect.w//2-6, rect.bottom-4, 12, 8)
                    splits.append(((num, num+3), mid))
        return splits

    def _build_corners(self, pos_map):
        corners=[]
        for r in range(1,12):
            for c in range(2):
                n1,rect=pos_map[(r,c)]
                n2=pos_map[(r,c+1)][0]; n3=pos_map[(r+1,c)][0]; n4=pos_map[(r+1,c+1)][0]
                sq=pygame.Rect(rect.right-6, rect.bottom-6, 12,12)
                corners.append(((n1,n2,n3,n4), sq))
        return corners

    def draw(self):
        self.canvas.fill(self.t.bg); wrect,trect=self.layout(); self.draw_wheel(wrect)
        zones=self.build_zones(trect); self.draw_table_layer(trect,zones); self.draw_bets_and_controls(trect,zones)
        self.draw_aux_pads(zones)
        if self.dolly_rect: pygame.draw.ellipse(self.canvas,(250,250,255,160), self.dolly_rect, 3)
        if time.time()<self.win_glow_until and self.win_glow_rects:
            surf=pygame.Surface((VIRTUAL_W,VIRTUAL_H), pygame.SRCALPHA)
            for rr in self.win_glow_rects:
                if rr and isinstance(rr, pygame.Rect):
                    pygame.draw.rect(surf,self.t.win_glow, rr.inflate(6,6), border_radius=10)
            self.canvas.blit(surf,(0,0))
        self.draw_transfers()
        self.draw_popup()
        self.draw_banner()
        self.draw_watermark()
        if self.show_settings: self.draw_settings_overlay()
        if self.chat_open: self.draw_chat_overlay()
        self.draw_modal()
        self.present()

    def draw_aux_pads(self,z):
        for (name, rr) in z.get('edge', []):
            pygame.draw.rect(self.canvas, self.t.pad_edge, rr, border_radius=8)
            t=self.small.render("EDGE 0‑00‑1‑2‑3 (6:1)", True, (20,22,26))
            self.canvas.blit(t, t.get_rect(center=rr.center))
        for (_, rr) in z['columns']:
            pygame.draw.rect(self.canvas, self.t.pad_col, rr, border_radius=8)
            t=self.small.render("2:1", True, (240,242,246)); self.canvas.blit(t, t.get_rect(center=rr.center))
        for ((a,b), rr) in z['splits']:
            pygame.draw.rect(self.canvas, self.t.pad_split, rr, border_radius=4)
        for ((a,b,c,d), rr) in z['corners']:
            pygame.draw.rect(self.canvas, self.t.pad_corner, rr, border_radius=4)
        for (row, rr) in z['sixlines']:
            pygame.draw.rect(self.canvas, self.t.pad_six, rr, border_radius=8)
            rng=f"{(row-1)*3+1}-{(row-1)*3+6}"
            t=self.small.render(rng, True, (230,232,238)); self.canvas.blit(t, t.get_rect(center=rr.center))

    def draw_watermark(self):
        txt=f"{TITLE} — {VERSION}"
        label=self.small.render(txt,True,(200,202,210))
        bg=pygame.Surface((label.get_width()+14, label.get_height()+10), pygame.SRCALPHA)
        draw_rounded(bg,(0,0,bg.get_width(),bg.get_height()),(20,22,28,140),10)
        bg.blit(label,(7,5))
        self.canvas.blit(bg,(10,VIRTUAL_H - bg.get_height() - 10))

    def draw_table_layer(self,rect,zones):
        th=self.t; soft_shadow(self.canvas,rect,24,10,(0,0,0,120)); draw_rounded(self.canvas,rect,th.panel,14)
        h=zones['header']; draw_rounded(self.canvas,h,th.panel_hi,10)
        title=self.big.render("American Roulette (00) — AI Table", True, th.text)
        self.canvas.blit(title,(h.x+16,h.y+10))
        hud_text=(f"You: {fmt_money(self.bankroll)}    On Table: {fmt_money(self.on_table())}    "
                  f"Bank: {fmt_money(self.bank)}    AI On Table: {fmt_money(self.on_table_ai())}    AI: {len(self.ai)}  ([/])")
        hud=self.font.render(hud_text,True,th.text)
        self.canvas.blit(hud,(h.x+16,h.y+10+36))

        self.ai_piles=[]
        nx=h.right-10; y=h.y+8
        for i,bot in enumerate(self.ai[::-1]):
            name=f"{bot.name} {fmt_money(bot.bankroll)}"
            r=self.small.render(name,True,(18,20,28))
            plate=pygame.Surface((r.get_width()+18, r.get_height()+8), pygame.SRCALPHA)
            draw_rounded(plate,(0,0,plate.get_width(),plate.get_height()), (*bot.color,180), 12)
            plate.blit(r,(9,4))
            nx-=plate.get_width()+10
            self.canvas.blit(plate,(nx,y))
            self.ai_piles.append((nx+plate.get_width()-22, y+plate.get_height()+18))

        grid=zones['grid']; draw_rounded(self.canvas,grid.inflate(4,4),th.panel_hi,10)
        for r in range(13): y=grid.y+r*(grid.h//12); pygame.draw.line(self.canvas,th.grid,(grid.x,y),(grid.right,y),1)
        for c in range(4): x=grid.x+c*(grid.w//3); pygame.draw.line(self.canvas,th.grid,(x,grid.y),(x,grid.bottom),1)
        for label,ident,r in zones['zeros']:
            draw_rounded(self.canvas,r,(36,139,36),10); t=self.font.render(label,True,(245,246,250)); self.canvas.blit(t,t.get_rect(center=r.center))
        for _,num,r in zones['numbers']:
            col=(200,60,60) if num in RED else (42,44,50); draw_rounded(self.canvas,r,col,8)
            t=self.font.render(str(num),True,(245,246,250)); self.canvas.blit(t,t.get_rect(center=r.center))
        for label,_,r in zones['dozens']:
            draw_rounded(self.canvas,r,th.panel_hi,10); t=self.font.render(label,True,th.text); self.canvas.blit(t,t.get_rect(center=r.center))
        for label,_,r in zones['streets']:
            draw_rounded(self.canvas,r,(35,37,44),8); t=self.small.render(label,True,th.muted); self.canvas.blit(t,t.get_rect(center=r.center))
        for label,_,r in zones['even']:
            draw_rounded(self.canvas,r,th.panel_hi,10); t=self.font.render(label,True,th.text); self.canvas.blit(t,t.get_rect(center=r.center))

    def wrap_text(self, font, text, max_width):
        words=text.split(); lines=[]; cur=""
        for w in words:
            test=w if not cur else cur+" "+w
            if font.size(test)[0] <= max_width: cur=test
            else:
                if cur: lines.append(cur); cur=w
        if cur: lines.append(cur)
        return lines

    def draw_chat_overlay(self):
        w,h=900,420; x=VIRTUAL_W//2 - w//2; y=VIRTUAL_H//2 - h//2
        soft_shadow(self.canvas,(x,y,w,h),24,10,(0,0,0,180))
        draw_rounded(self.canvas,(x,y,w,h),(30,32,40),14)
        title=self.big.render("Ask the Dealer",True,(235,236,242)); self.canvas.blit(title,(x+20,y+16))
        log_rect=pygame.Rect(x+20,y+70,w-40,h-140)
        draw_rounded(self.canvas, (log_rect.x,log_rect.y,log_rect.w,log_rect.h), (26,28,34), 10)
        line_h=self.font.get_linesize(); max_lines=max(1,(log_rect.h-20)//(line_h+4)); wrapped=[]
        for role, text in self.chat_log:
            prefix=f"{role}: "; pwidth=self.font.size(prefix)[0]
            lines=self.wrap_text(self.font, text, log_rect.w-24 - pwidth)
            for i,ln in enumerate(lines):
                wrapped.append((role, i==0, prefix if i==0 else "", ln, pwidth))
        wrapped=wrapped[-max_lines:]
        yy=log_rect.y+12
        for role,first,pre,ln,pw in wrapped:
            col=(200,230,255) if role=="Dealer" else (235,235,235)
            if pre:
                pr=self.font.render(pre, True, col); self.canvas.blit(pr,(log_rect.x+12, yy))
                tr=self.font.render(ln, True, col); self.canvas.blit(tr,(log_rect.x+12+pw, yy))
            else:
                tr=self.font.render(ln, True, col); self.canvas.blit(tr,(log_rect.x+12+pw, yy))
            yy += line_h+4
        input_rect=pygame.Rect(x+20, y+h-60, w-40, 40)
        draw_rounded(self.canvas, (input_rect.x,input_rect.y,input_rect.w,input_rect.h), (38,41,50), 10)
        caret="|" if (int(time.time()*2)%2==0 and self.chat_open) else " "
        max_in_w=input_rect.w-24; text_to_draw=self.chat_input
        while self.font.size(text_to_draw)[0] > max_in_w and len(text_to_draw)>0: text_to_draw=text_to_draw[1:]
        t=self.font.render(text_to_draw+caret, True, (240,242,246)); self.canvas.blit(t,(input_rect.x+12,input_rect.y+10))
        hint=self.small.render("Enter to ask • Esc close • / to toggle", True, (190,193,199)); self.canvas.blit(hint,(x+20,y+h-24))

    def draw_bets_and_controls(self, rect, zones):
        for (k,amt) in self.bets.items():
            r=self.rect_for_key(zones,k)
            if r: self.draw_chip_with_pad(r.center, self.visual_chip_value(amt))
        for bot in self.ai:
            for (k,amt) in bot.bets.items():
                r=self.rect_for_key(zones,k)
                if r:
                    tag=bot.name[0].upper()
                    self.draw_chip_with_pad((r.centerx-8, r.centery-6), self.visual_chip_value(amt), scale=0.92, tint=bot.color, tag=tag)
        bar=zones['bot_bar']
        draw_rounded(self.canvas, bar, self.t.panel_hi, 14)
        rack_w=520; rack=pygame.Rect(bar.x+12, bar.y+10, rack_w, bar.h-20)
        draw_rounded(self.canvas, rack, (32,34,42), 12)
        txt=self.small.render(f"Table Min: {fmt_money(self.table_min)}", True, self.t.text); self.canvas.blit(txt,(rack.x+10, rack.y+8))
        self.stack_buttons=[]
        x=rack.x-120; y=rack.y+rack.h-10
        for d in [500,100,25,10,5,1]:
            cnt=int(self.bankroll//d)
            if cnt>0:
                draw_cnt=min(12,cnt)
                for i in range(draw_cnt):
                    off=i*(-5); c=chip_surface(self.small, d, False, 0.8); self.canvas.blit(c, c.get_rect(center=(x, y+off)))
                label=self.small.render(f"{d}\u00D7{cnt}", True, self.t.text); lr=label.get_rect(midbottom=(x, y+12))
                self.canvas.blit(label, lr.topleft)
                hit=pygame.Rect(x-24, y-36, 48, 48); self.stack_buttons.append((hit,d))
            x+=44
        self.chip_buttons=[]
        for i,val in enumerate(self.chips):
            cs=chip_surface(self.small, val, selected=(i==self.chip_i))
            cx=rack.x+160+i*62; cy=rack.centery+6
            rct=cs.get_rect(center=(cx,cy))
            self.canvas.blit(cs, rct); self.chip_buttons.append((rct, i))

        # Buttons (now includes Bank deposit/withdraw)
        avail_w = bar.right - (rack.right + 24) - 12
        labels=[("SPIN", self.spin), ("UNDO", self.undo), ("CLEAR", self.clear), ("REBET", self.rebet),
                ("BANK +", self.deposit_selected), ("BANK −", self.withdraw_selected)]
        btn_gap=10; btn_w = int((avail_w - btn_gap*(len(labels)-1)) / len(labels))
        bx = rack.right + 24; by = bar.y + (bar.h-48)//2
        self.buttons=[]
        for text,fn in labels:
            br=pygame.Rect(bx,by,btn_w,48)
            if text=="SPIN":
                enabled = (self.state=='BETTING') and (bool(self.bets) or self.on_table_ai()>0)
            elif text=="BANK −":
                enabled = (self.state=='BETTING') and (self.bank>0)
            else:
                enabled = (self.state=='BETTING')
            bg_col = (self.t.accent if (text=="SPIN" and enabled) else self.t.panel_hi)
            draw_rounded(self.canvas, br, bg_col, 12)
            tcolor = (18,20,28) if (text=="SPIN" and enabled) else self.t.text
            t=self.font.render(text, True, tcolor)
            self.canvas.blit(t, t.get_rect(center=br.center))
            self.buttons.append((br,fn,enabled))
            bx+=btn_w+btn_gap

    def draw_chip_with_pad(self, center, value, scale=0.95, tint=None, tag=None):
        pad_surf=pygame.Surface((80,80), pygame.SRCALPHA)
        pygame.draw.circle(pad_surf, self.t.felt_pad, (40,40), 22)
        rect=pad_surf.get_rect(center=center)
        self.canvas.blit(pad_surf, rect.topleft)
        c=chip_surface(self.small, value, scale=scale, tint=tint, tag=tag)
        self.canvas.blit(c, c.get_rect(center=center))

    def draw_wheel(self,rect):
        cx,cy=rect.center; R=rect.w//2-6; seq=self.seq(); N=len(seq)
        soft_shadow(self.canvas,rect,24,10,(0,0,0,120)); gfxdraw.filled_circle(self.canvas,cx,cy,R+2,(25,27,34))
        for i,v in enumerate(seq):
            a0=self.wheel_ang+(i/N)*math.tau; a1=self.wheel_ang+((i+1)/N)*math.tau
            col=(36,139,36) if v in (0,'00') else ((200,55,55) if (isinstance(v,int) and v in RED) else (38,40,48))
            pts=[(cx,cy)]
            for k in range(9):
                t=k/8; ang=a0+(a1-a0)*t; pts.append((int(cx+R*math.cos(ang)),int(cy+R*math.sin(ang))))
            pygame.draw.polygon(self.canvas,col,pts)
        innerR=int(R*0.80)
        if self.skyline and self.show_skyline:
            base=pygame.transform.smoothscale(self.skyline,(innerR*2,innerR*2))
            rotated=pygame.transform.rotate(base, -math.degrees(self.wheel_ang))
            tmp=pygame.Surface((innerR*2,innerR*2), pygame.SRCALPHA)
            tmp.blit(rotated, rotated.get_rect(center=(innerR,innerR)))
            mask=pygame.Surface((innerR*2,innerR*2), pygame.SRCALPHA)
            pygame.draw.circle(mask,(255,255,255,255),(innerR,innerR),innerR)
            tmp.blit(mask,(0,0), special_flags=pygame.BLEND_RGBA_MULT)
            tmp.set_alpha(SKYLINE_ALPHA)
            self.canvas.blit(tmp,(cx-innerR, cy-innerR))
        gfxdraw.aacircle(self.canvas,cx,cy,int(R*0.82),(52,56,66))
        for i,v in enumerate(seq):
            ang=self.wheel_ang+((i+0.5)/N)*math.tau; rt=int(R*0.9); label=str(v)
            c=(170,240,170) if v in (0,'00') else ((255,210,210) if (isinstance(v,int) and v in RED) else (210,215,230))
            t=self.small.render(label,True,c); self.canvas.blit(t,t.get_rect(center=(int(cx+rt*math.cos(ang)),int(cy+rt*math.sin(ang)))))
        # Gold hub
        hub=int(R*0.18)
        gold=(212,175,55); gold_dark=(164,126,20); gold_light=(255,236,139)
        gfxdraw.filled_circle(self.canvas,cx,cy,hub,gold)
        gfxdraw.aacircle(self.canvas,cx,cy,hub,gold_light)
        gfxdraw.aacircle(self.canvas,cx,cy,int(hub*0.86),gold_dark)
        # Spokes
        for i in range(12):
            ang=i*(math.tau/12)+self.wheel_ang*0.3
            x1=int(cx+hub*0.6*math.cos(ang)); y1=int(cy+hub*0.6*math.sin(ang))
            x2=int(cx+(hub+18)*math.cos(ang)); y2=int(cy+(hub+18)*math.sin(ang))
            pygame.draw.line(self.canvas,gold_light,(x1,y1),(x2,y2),2)
        # Gold finial
        self.draw_finial_gold(cx, cy, hub)

        # Ball
        r_ball=int(R*self.ball_r_frac)
        bx=int(cx+r_ball*math.cos(self.ball_ang)); by=int(cy+r_ball*math.sin(self.ball_ang))
        gfxdraw.filled_circle(self.canvas,bx,by,12,(245,246,250)); gfxdraw.aacircle(self.canvas,bx,by,12,(200,200,210))

    def draw_finial_gold(self, cx, cy, hub):
        cap = max(6, int(hub*0.78))
        dome = pygame.Surface((cap*2+6, cap*2+6), pygame.SRCALPHA)
        for r in range(cap, 0, -1):
            t = 1 - (r/float(cap))
            a = int(230 * (t**1.6))
            R = int(160 + (212-160)*t); G = int(120 + (175-120)*t); B = int(20 + (55-20)*t)
            gfxdraw.filled_circle(dome, cap+3, cap+3, r, (R,G,B,a))
        self.canvas.blit(dome, (cx - cap - 3, cy - cap - 3))
        gfxdraw.aacircle(self.canvas, cx, cy, cap, (255,236,139,180))
        pin = max(2, cap//5)
        gfxdraw.filled_circle(self.canvas, cx - pin//2, cy - pin//2, pin, (255,246,180))
        gfxdraw.aacircle(self.canvas, cx - pin//2, cy - pin//2, pin, (180,150,40))

    def rect_for_key(self, zones, key):
        typ,ident=key
        if typ=='straight':
            if isinstance(ident,int) and 1<=ident<=36: return zones['num_rect'][ident]
            if ident in zones['zero_rects']: return zones['zero_rects'][ident]
        if typ=='dozen': return zones['dozens'][ident-1][2]
        if typ=='street': return zones['streets'][ident-1][2]
        if typ=='even':
            mapping={'red':'RED','black':'BLACK','odd':'ODD','even':'EVEN','low':'1-18','high':'19-36'}
            for lbl,key2,rr in zones['even']:
                if lbl==mapping[ident]: return rr
        if typ=='topline':
            r0=zones['zero_rects'][0]; r00=zones['zero_rects']['00']; return r0.union(r00).inflate(6,6)
        if typ=='edge':
            for name, rr in zones.get('edge', []):
                if name == ident: return rr
        if typ=='column':
            for cid, r in zones['columns']:
                if cid == ident:
                    return r
            return None
        if typ=='split':
            a,b=ident
            for (pair, r) in zones['splits']:
                if set(pair)==set((a,b)): return r
        if typ=='corner':
            want=set(ident)
            for (quad, r) in zones['corners']:
                if set(quad)==want: return r
        if typ=='sixline':
            row=ident
            for (row_i, rr) in zones['sixlines']:
                if row_i==row:
                    return rr
        return None

    def present(self):
        WW,HH=self.window.get_size(); scale=min(WW/VIRTUAL_W,HH/VIRTUAL_H); vw,vh=int(VIRTUAL_W*scale),int(VIRTUAL_H*scale)
        surf=pygame.transform.smoothscale(self.canvas,(vw,vh)); x=(WW-vw)//2; y=(HH-vh)//2
        self.window.fill((7,8,10)); self.window.blit(surf,(x,y)); pygame.display.flip()

    def visual_chip_value(self,amount):
        for v in reversed(self.chips):
            if amount>=v: return v
        return self.chips[0]

    def to_virtual_coords(self,pos):
        WW,HH=self.window.get_size(); scale=min(WW/VIRTUAL_W,HH/VIRTUAL_H); vw,vh=int(VIRTUAL_W*scale),int(VIRTUAL_H*scale)
        x_off=(WW-vw)//2; y_off=(HH-vh)//2; return int((pos[0]-x_off)/scale),int((pos[1]-y_off)/scale)

    def handle_click(self,mx,my,right=False):
        # Modal takes precedence
        if self.modal_open:
            for rect, action in self.modal_buttons:
                if rect.collidepoint(mx,my):
                    if action=='ok':
                        self.modal_open=False; self.start_new_game()
                    elif action=='withdraw_all':
                        self.modal_open=False; self.bank_withdraw(self.bank)
                    else:
                        self.modal_open=False
                    return
            return

        for br,fn,enabled in self.buttons:
            if br.collidepoint(mx,my):
                if enabled: fn()
                return
        for r,i in self.chip_buttons:
            if r.collidepoint(mx,my): self.chip_i=i; return
        for r,den in self.stack_buttons:
            if r.collidepoint(mx,my):
                if den in self.chips: self.chip_i=self.chips.index(den); return
        if self.chat_open: return
        if self.state!='BETTING': return

        # If rack is empty and no table chips, offer Bank / new game
        if not right and self.is_broke():
            self.notify_out_of_money()
            self.prompt_new_game()
            return

        z=self.build_zones(self.layout()[1])
        cands=[('straight',n,r) for (_,n,r) in z['numbers']]
        cands += [('straight',ident,r) for (_,ident,r) in z['zeros']]
        cands += [('dozen',i,r) for (_,i,r) in z['dozens']]
        cands += [('street',i,r) for (_,i,r) in z['streets']]
        cands += [('even',key,r) for (lbl,key,r) in z['even']]
        cands += [('column',cid,r) for (cid,r) in z['columns']]
        cands += [('split',pair,r) for (pair,r) in z['splits']]
        cands += [('corner',quad,r) for (quad,r) in z['corners']]
        cands += [('sixline',row,r) for (row,r) in z['sixlines']]
        cands += [('edge','topline',r) for (name,r) in z.get('edge',[])]
        for typ,ident,r in cands:
            if r.collidepoint(mx,my):
                key=(typ,ident)
                if not right:
                    if self.bankroll <= 0:
                        self.notify_out_of_money(); self.prompt_new_game(); return
                    starting_new = (key not in self.bets)
                    if starting_new and self.bankroll < self.table_min:
                        self.banner_text = f"Need at least {fmt_money(self.table_min)} to start a bet."
                        self.banner_until = time.time() + 3.0
                        return
                    if self.bankroll < self.chips[self.chip_i]:
                        self.banner_text = "Not enough for selected chip."
                        self.banner_until = time.time() + 2.0
                        return
                    self.place_bet(key,self.chips[self.chip_i])
                else:
                    if key in self.bets:
                        refund=min(self.chips[self.chip_i], self.bets[key]); self.bets[key]-=refund; self.bankroll+=refund
                        if self.bets[key]<=0: self.bets.pop(key,None)
                return

    def spin(self):
        if self.state!='BETTING' or (not self.bets and all(not ai.bets for ai in self.ai)):
            if self.is_broke():
                self.notify_out_of_money()
                self.prompt_new_game()
            return
        self.snap_before_spin = dict(self.bets)
        self.dealer.say(random.choice(["No more bets.","That's it, no more bets.","Hands off the layout—no more bets."]))
        self.snd.start_roll()
        self.spin_start=time.time()
        self.state='SPINNING'; self.spin_sub='free'
        self.wheel_speed = random.uniform(*WHEEL_SPEED_INIT_RANGE) * self.wheel_speed_boost
        self.ball_speed  = -random.uniform(*BALL_SPEED_INIT_RANGE)
        self.ball_speed0 = abs(self.ball_speed)
        self.prev_rel=None; self.rel_dir_sign=-1
        self.bounce_events=[]
        self.target=None
        self.ai_events.clear()
        self._last_def_idx=None

    def _update_spin_free(self, dt, now):
        fric_w = self.wheel_fric**(dt*60.0)
        fric_b = self.ball_fric**(dt*60.0)
        self.wheel_ang = (self.wheel_ang + self.wheel_speed*dt) % (2*math.pi)
        self.ball_ang  = (self.ball_ang  + self.ball_speed*dt)  % (2*math.pi)
        self.wheel_speed *= fric_w; self.ball_speed *= fric_b

        # Radial drift based on speed fraction
        speed01 = clamp(abs(self.ball_speed)/max(1e-6,self.ball_speed0),0,1)
        s = speed01**0.55  # sit a bit longer on the outer track
        self.ball_r_frac = BALL_R_INNER + (BALL_R_OUTER - BALL_R_INNER)*s

        # Relative angle & spin direction
        rel = (self.ball_ang - self.wheel_ang) % (2*math.pi)
        if self.prev_rel is not None:
            d=angle_diff(rel, self.prev_rel)
            if abs(d)>1e-6: self.rel_dir_sign=1 if d>0 else -1
        self.prev_rel=rel

        # Deflector bumps when slowing down
        if speed01 < (1.0 - DEFLECTOR_MIN_FRAC):
            phi = (2*math.pi)/DEFLECTOR_COUNT
            idx = int(((rel + self.def_phase) % (2*math.pi)) / phi)
            if idx != self._last_def_idx:
                self._last_def_idx = idx
                if abs(self.ball_speed) < self.ball_speed0*0.75:
                    self.snd.play_tick(0.35)
                    # Tiny perturbations to angle & speed
                    self.ball_ang += self.rel_dir_sign * random.uniform(-0.013, 0.013)
                    self.ball_speed *= (0.986 + random.uniform(-0.006, 0.006))

        # Pan/volume for roll loop
        self.snd.update_roll_pan(rel, speed01)

        # Drop to lock-in
        if (abs(self.ball_speed) <= LOCKIN_THRESHOLD) and (now - self.spin_start >= 3.0):
            idx=self.choose_drop_index(rel)
            self.target = self.seq()[idx]
            rel_target = ((idx+0.5)/len(self.seq()))*2*math.pi
            rt=rel_target
            if self.rel_dir_sign<0:
                while rt>rel: rt-=2*math.pi
            else:
                while rt<rel: rt+=2*math.pi
            self.rel_lock_target = rt
            self.lock_rel = rel; self.lock_vel=0.0
            self.rel_entry_vel = (self.ball_speed - self.wheel_speed)
            self.lock_start = now; self.spin_sub='lockin'; self.snd.fadeout_roll(340)

    def _update_spin_lockin(self, dt, now):
        self.wheel_ang = (self.wheel_ang + self.wheel_speed*dt) % (2*math.pi)
        self.wheel_speed *= self.wheel_fric**(dt*60.0)
        self.ball_r_frac = BALL_R_INNER + 0.01
        self.lock_rel, self.lock_vel = smooth_damp(self.lock_rel, self.rel_lock_target, self.lock_vel, LOCKIN_SMOOTH, dt)
        self.ball_ang = (self.wheel_ang + (self.lock_rel % (2*math.pi))) % (2*math.pi)
        if abs(self.lock_rel - self.rel_lock_target) < 1e-3:
            self.bounce_start = now; self.spin_sub='bounce'
            self.bounce_w = 14.0 + 6.0 * clamp(abs(self.rel_entry_vel) / 8.0, 0.0, 1.0)
            A = self.rel_entry_vel / self.bounce_w
            A = max(-0.22, min(0.22, A))
            if abs(A) < 0.05: A = 0.05 * (1 if self.rel_dir_sign>0 else -1)
            self.bounce_amp = A
            self.bounce_decay = 3.6
            self.bounce_events=[(now+0.10,0.7),(now+0.25,0.5),(now+0.40,0.35),(now+0.62,0.18)]

    def _update_spin_bounce(self, dt, now):
        self.wheel_ang = (self.wheel_ang + self.wheel_speed*dt) % (2*math.pi)
        self.wheel_speed *= self.wheel_fric**(dt*60.0)
        t = max(0.0, now - self.bounce_start)
        offset = self.bounce_amp * math.exp(-self.bounce_decay * t) * math.sin(self.bounce_w * t)
        rel = self.rel_lock_target + offset
        self.ball_ang = (self.wheel_ang + (rel % (2*math.pi))) % (2*math.pi)
        s = min(1.0, t/BOUNCE_DUR)
        self.ball_r_frac = BALL_R_INNER + 0.035*(1-s)*(0.5+0.5*math.cos(6*math.pi*s))
        while self.bounce_events and now >= self.bounce_events[0][0]:
            _,vol=self.bounce_events.pop(0); self.snd.play_tick(vol)
        if s>=1.0 and t>BOUNCE_DUR+0.15:
            self.snd.play_clack()
            zones=self.build_zones(self.layout()[1]); self.resolve_and_stage(zones); self.state='RESULT'
            self.result_hold_until=time.time()+self.result_hold

    def choose_drop_index(self, rel_now):
        seq = self.seq(); N = len(seq)
        base = (rel_now / (2*math.pi)) * N - 0.5
        base_idx = int(round(base)) % N
        offsets = list(range(-6, 7))  # ±6 pockets
        weights = [math.exp(-0.5*(o/2.2)**2) for o in offsets]  # σ≈2.2
        off = random.choices(offsets, weights=weights, k=1)[0]
        return (base_idx + off) % N

    def _tally(self, bets_dict, res):
        winners=[]; losers=[]
        for (typ,ident),amt in bets_dict.items():
            won=False; payout=0
            if typ=='straight':
                won=(ident==res); payout=amt*35 if won else 0
            elif typ=='dozen':
                lo,hi=[(1,12),(13,24),(25,36)][ident-1]; won=(isinstance(res,int) and lo<=res<=hi); payout=amt*2 if won else 0
            elif typ=='street':
                lo=(ident-1)*3+1; hi=lo+2; won=(isinstance(res,int) and lo<=res<=hi); payout=amt*11 if won else 0
            elif typ=='even':
                if isinstance(res,int):
                    if ident=='red' and res in RED: won=True
                    elif ident=='black' and res not in RED: won=True
                    elif ident=='odd' and res%2==1: won=True
                    elif ident=='even' and res%2==0: won=True
                    elif ident=='low' and 1<=res<=18: won=True
                    elif ident=='high' and 19<=res<=36: won=True
                payout=amt if won else 0
            elif typ=='topline' or typ=='edge':
                won = res in (0,'00',1,2,3); payout=amt*6 if won else 0
            elif typ=='column':
                won = isinstance(res,int) and ((res - ident) % 3 == 0); payout=amt*2 if won else 0
            elif typ=='split':
                a,b=ident; won = res in (a,b); payout=amt*17 if won else 0
            elif typ=='corner':
                won = isinstance(res,int) and res in set(ident); payout=amt*8 if won else 0
            elif typ=='sixline':
                lo=(ident-1)*3+1; hi=lo+5; won=(isinstance(res,int) and lo<=res<=hi); payout=amt*5 if won else 0
            (winners if won else losers).append(((typ,ident),amt,payout) if won else ((typ,ident),amt))
        wins_amt=sum(pay for (_,_,pay) in winners); losses_amt=sum(amt for (_,amt) in losers); net=wins_amt - losses_amt
        return winners, losers, wins_amt, losses_amt, net

    def resolve_and_stage(self, zones):
        res=self.target
        self.announce_result(res)
        self.result=res
        self.dolly_rect = None if res in (0,'00') else zones['num_rect'][int(res)].inflate(6,6)
        pl_win, pl_loss, wins_amt, losses_amt, net = self._tally(self.bets, res)
        self.winners, self.losers = pl_win, pl_loss
        if wins_amt>0: self.dealer.say(random.choice([f"You win {fmt_money(wins_amt)}.", f"Nice hit — {fmt_money(wins_amt)}.", f"Paid {fmt_money(wins_amt)}."]))
        self.popup_data=(wins_amt, net); self.popup_until=time.time()+POPUP_DURATION
        glows=[]
        for (k,amt) in self.losers:
            r=self.rect_for_key(zones,k)
            if r:
                end=(r.centerx, -80)
                self.transfers.append({'val':amt,'start':r.center,'end':end,'t0':time.time(),'dur':0.75,'trail':True})
        for (k,amt,pay) in pl_win:
            r=self.rect_for_key(zones,k)
            if r: glows.append(r)
            self.bets[k]=amt+pay
        self.win_glow_rects=glows
        self.win_glow_until=time.time()+3.0
        self.payout_display_until=time.time()+1.5

        self.ai_winners=[]; self.ai_losers=[]
        for i,bot in enumerate(self.ai):
            win, loss, ai_wins, ai_losses, ai_net = self._tally(bot.bets, res)
            self.ai_winners.append(win); self.ai_losers.append(loss)
            for (k,amt) in loss:
                r=self.rect_for_key(zones,k)
                if r:
                    end=(r.centerx, -80)
                    self.transfers.append({'val':amt,'start':r.center,'end':end,'t0':time.time(),'dur':0.75,'trail':True,'owner':('ai',i)})
            for (k,amt,pay) in win:
                rr=self.rect_for_key(zones,k)
                if rr: self.win_glow_rects.append(rr)
                bot.bets[k]=amt+pay
            if ai_wins>0: self.dealer.say(f"{bot.name} wins {fmt_money(ai_wins)}.")

        self.history_results.append(res)
        self.history_nets.append(net); self.player_net_total+=net
        self.maybe_chatter_after_result(res, wins_amt, net)

    def maybe_chatter_after_result(self, res, gross, net):
        if self.chatter_mode==0: return
        chance=0.5 if self.chatter_mode==2 else 0.28
        if random.random()>chance: return
        msgs=[]
        if isinstance(res,int):
            color="red" if res in RED else "black"
            parity="odd" if res%2 else "even"
            msgs.append(f"{color.title()} {parity} hits.")
        if len(self.history_results)>=3:
            last3=self.history_results[-3:]
            if all(isinstance(x,int) and (x in RED) for x in last3): msgs.append("That's three reds in a row. Streaky layout.")
            if all(isinstance(x,int) and (x not in RED) for x in last3): msgs.append("Three blacks back‑to‑back.")
        if len(self.history_nets)>=3:
            tri=self.history_nets[-3:]
            if sum(1 for x in tri if x>0)>=3: msgs.append("Three wins in a row—nice run.")
            elif sum(1 for x in tri if x<=0)>=3: msgs.append("Tough stretch—remember each spin is independent.")
        if net>0: msgs.append("Well done.")
        elif net<0 and gross==0: msgs.append("No hits that time.")
        if msgs:
            self.dealer.say(random.choice(msgs))

    def move_winners_to_pile(self, zones):
        target_pos=(self.layout()[1].x-80, self.layout()[1].bottom-24)
        for (k,amt,pay) in self.winners:
            r=self.rect_for_key(zones,k)
            if r:
                total=amt+pay
                self.transfers.append({'val':total,'start':r.center,'end':target_pos,'t0':time.time(),'dur':1.2,'trail':True,'owner':'player'})
        for (k,amt,pay) in self.winners: self.bets.pop(k, None)
        for i,win_list in enumerate(self.ai_winners):
            pile = self.ai_piles[i] if i < len(self.ai_piles) else (self.layout()[1].right-120, self.layout()[1].y+50+40*i)
            for (k,amt,pay) in win_list:
                r=self.rect_for_key(zones,k)
                if r:
                    total=amt+pay
                    self.transfers.append({'val':total,'start':r.center,'end':pile,'t0':time.time(),'dur':1.2,'trail':True,'owner':('ai',i)})
            for (k,amt,pay) in win_list:
                self.ai[i].bets.pop(k, None)

    def draw_transfers(self):
        now=time.time(); keep=[]
        for tr in self.transfers:
            t=clamp((now-tr['t0'])/tr['dur'],0,1)
            e=(0.5 - math.cos(math.pi*t)/2)
            x=tr['start'][0] + (tr['end'][0]-tr['start'][0])*e
            y=tr['start'][1] + (tr['end'][1]-tr['start'][1])*e
            if tr.get('trail'):
                for off,alpha in [(0.10,120),(0.20,60),(0.30,25)]:
                    tt=max(0.0,t-off); ee=(0.5 - math.cos(math.pi*tt)/2)
                    tx=tr['start'][0] + (tr['end'][0]-tr['start'][0])*ee
                    ty=tr['start'][1] + (tr['end'][1]-tr['start'][1])*ee
                    ghost=chip_surface(self.small, self.visual_chip_value(tr['val']), scale=0.95, alpha=alpha)
                    self.canvas.blit(ghost, ghost.get_rect(center=(int(tx),int(ty))))
            chip=chip_surface(self.small, self.visual_chip_value(tr['val']), scale=0.95)
            self.canvas.blit(chip, chip.get_rect(center=(int(x),int(y))))
            if t<1.0: keep.append(tr)
            else:
                own=tr.get('owner')
                if own=='player': self.bankroll += tr['val']
                elif isinstance(own, tuple) and own[0]=='ai':
                    idx=own[1]; self.ai[idx].bankroll += tr['val']
        self.transfers=keep

    def draw_popup(self):
        if time.time()>self.popup_until: return
        gross, net = self.popup_data
        txt=f"Gross: +{fmt_money(gross)}    Net: {fmt_money(net)}"
        color=self.t.good if net>=0 else self.t.bad
        surf=pygame.Surface((740,52), pygame.SRCALPHA)
        draw_rounded(surf, pygame.Rect(0,0,740,52), (*color,40), 12)
        t=self.font.render(txt, True, (245,246,250))
        surf.blit(t, t.get_rect(center=(370,26)))
        self.canvas.blit(surf, (VIRTUAL_W//2-370, 18))

    def draw_banner(self):
        if not self.banner_text or time.time()>self.banner_until: return
        y = 18
        if time.time() < self.popup_until:
            y += 58
        t=self.font.render(self.banner_text, True, (245,246,250))
        w = max(380, t.get_width()+36); h=50
        surf=pygame.Surface((w,h), pygame.SRCALPHA)
        draw_rounded(surf, pygame.Rect(0,0,w,h), (*self.t.bad, 38), 12)
        surf.blit(t, t.get_rect(center=(w//2, h//2)))
        self.canvas.blit(surf, (VIRTUAL_W//2 - w//2, y))

    def draw_modal(self):
        if not self.modal_open: return
        overlay = pygame.Surface((VIRTUAL_W, VIRTUAL_H), pygame.SRCALPHA)
        overlay.fill((0,0,0,150))
        self.canvas.blit(overlay, (0,0))
        w,h = 720, 300
        x = VIRTUAL_W//2 - w//2; y = VIRTUAL_H//2 - h//2
        soft_shadow(self.canvas,(x,y,w,h),24,10,(0,0,0,200))
        draw_rounded(self.canvas,(x,y,w,h),(30,32,40),14)
        if self.modal_kind == 'NEW_GAME':
            title_text = "Out of money"
            if self.bank>0:
                body = f"You have {fmt_money(self.bank)} in the Bank. Withdraw or start a new game?"
            else:
                body = f"Start a new game with {fmt_money(START_BANKROLL)}?"
        else:
            title_text = "Confirm"; body = "Proceed?"
        title=self.big.render(title_text,True,(235,236,242))
        self.canvas.blit(title,(x+24,y+22))
        bodyr=self.font.render(body,True,(220,223,230))
        self.canvas.blit(bodyr,(x+24,y+22+56))
        btn_w=200; btn_h=50; pad=24
        ok_rect = pygame.Rect(x + w - pad - btn_w, y + h - pad - btn_h, btn_w, btn_h)
        draw_rounded(self.canvas, ok_rect, self.t.accent, 12)
        t2=self.font.render("NEW GAME", True, (18,20,28)); self.canvas.blit(t2, t2.get_rect(center=ok_rect.center))
        self.modal_buttons=[(ok_rect,'ok')]
        if self.bank>0:
            mid_rect = pygame.Rect(ok_rect.x - (btn_w + 14), ok_rect.y, btn_w, btn_h)
            draw_rounded(self.canvas, mid_rect, (80,160,120), 12)
            tmid=self.font.render("WITHDRAW ALL", True, (18,20,28)); self.canvas.blit(tmid, tmid.get_rect(center=mid_rect.center))
            self.modal_buttons.append((mid_rect,'withdraw_all'))
        cancel_rect = pygame.Rect(x + pad, ok_rect.y, btn_w, btn_h)
        draw_rounded(self.canvas, cancel_rect, self.t.panel_hi, 12)
        t1=self.font.render("CANCEL", True, self.t.text); self.canvas.blit(t1, t1.get_rect(center=cancel_rect.center))
        self.modal_buttons.append((cancel_rect,'cancel'))

    def announce_result(self, res):
        if res in (0,'00'): call=f"Winning number {res}. Green."
        else:
            color="red" if res in RED else "black"; parity="odd" if res%2==1 else "even"; highlow="high" if res>=19 else "low"
            call=f"Winning number {res}. {color}, {parity}, {highlow}."
        self.dealer.say(call)

    # --- Bank mechanics ---
    def _remove_from_table(self, amount:int)->int:
        """Remove up to 'amount' from current table bets (LIFO), refunding to rack. Returns removed."""
        if amount<=0: return 0
        removed=0
        for k in list(self.bets.keys())[::-1]:
            if removed>=amount: break
            take=min(self.bets[k], amount-removed)
            self.bets[k]-=take
            removed+=take
            if self.bets[k]<=0: self.bets.pop(k,None)
        if removed>0:
            self.bankroll += removed  # refund to rack before any further operation
        return removed

    def bank_deposit(self, amount:int):
        """Deposit amount to Bank, first pulling the same amount from chips-on-table; any shortfall comes from rack."""
        if amount<=0: return
        # pull from table first
        pulled = self._remove_from_table(min(amount, self.on_table()))
        need = amount - pulled
        if need>0:
            if self.bankroll<=0:
                self.banner_text="No rack funds to complete deposit."
                self.banner_until=time.time()+2.2
                amount = pulled  # cap to what we actually moved
            else:
                take=min(need, self.bankroll)
                self.bankroll -= take
                pulled += take
                amount = pulled
        if amount>0:
            self.bank += amount
            self._save_bank()
            self.dealer.say(f"Banked {fmt_money(amount)}.")
        else:
            self.banner_text="Nothing to bank."
            self.banner_until=time.time()+2.0

    def bank_withdraw(self, amount:int):
        """Withdraw from Bank to rack."""
        if amount<=0 or self.bank<=0:
            self.banner_text="No funds in Bank."
            self.banner_until=time.time()+2.0
            return
        take=min(amount, self.bank)
        self.bank -= take
        self.bankroll += take
        self._save_bank()
        self.dealer.say(f"Withdrew {fmt_money(take)}.")

    def deposit_selected(self):
        self.bank_deposit(self.chips[self.chip_i])

    def withdraw_selected(self):
        self.bank_withdraw(self.chips[self.chip_i])

    # --- Bankroll & alerts ---
    def is_broke(self):
        # Rack is below table min and no chips on table (but Bank may still have funds)
        return (self.bankroll < self.table_min) and (self.on_table()==0)

    def notify_out_of_money(self):
        if self.bank>0:
            self.banner_text = f"Rack empty. You have {fmt_money(self.bank)} in the Bank."
        else:
            self.banner_text = f"You're out of money. Table min is {fmt_money(self.table_min)}."
        self.banner_until = time.time() + 4.0
        self.dealer.say("You're out of money.")

    def prompt_new_game(self):
        self.modal_open=True
        self.modal_kind='NEW_GAME'
        self.modal_buttons=[]
        if self.bank>0:
            self.dealer.say("You can withdraw from your Bank, or start a new game.")
        else:
            self.dealer.say("You're out of money. Start a new game?")

    def start_new_game(self):
        self.bankroll=START_BANKROLL
        self.bets.clear()
        self.snap_before_spin.clear()
        self.history_nets.clear(); self.history_results.clear(); self.player_net_total=0
        for bot in self.ai:
            bot.bets.clear()
            bot.bankroll = AI_START_BANKROLL
        self.transfers.clear()
        self.state='BETTING'
        self.spin_sub='free'
        self.result=None; self.dolly_rect=None
        self.win_glow_rects=[]
        self.popup_until=0
        self.banner_text=None
        self.schedule_ai()
        self.dealer.say("New game. Place your bets, please.")

    def place_bet(self,key,amount):
        first=(key not in self.bets) or (self.bets.get(key,0)==0)
        effective=max(amount,self.table_min) if first else amount
        if self.on_table()+effective>self.table_max: return False
        if self.bankroll<effective:
            if self.is_broke():
                self.notify_out_of_money()
                self.prompt_new_game()
            return False
        self.bankroll-=effective; self.bets[key]=self.bets.get(key,0)+effective
        return True

    def undo(self):
        if not self.bets: return
        k=list(self.bets.keys())[-1]
        refund=min(self.chips[self.chip_i], self.bets[k])
        self.bets[k]-=refund; self.bankroll+=refund
        if self.bets[k]<=0: self.bets.pop(k,None)

    def clear(self):
        self.bankroll+=self.on_table(); self.bets.clear()
        for bot in self.ai:
            bot.bankroll += sum(bot.bets.values())
            bot.bets.clear()
        if self.is_broke():
            self.notify_out_of_money()
            self.prompt_new_game()

    def rebet(self):
        if not self.snap_before_spin: return
        need=sum(self.snap_before_spin.values())
        if need>self.bankroll:
            if self.is_broke():
                self.notify_out_of_money()
                self.prompt_new_game()
            return
        for k,v in self.snap_before_spin.items():
            if not self.place_bet(k,v): break

    def schedule_ai(self):
        self.ai_events.clear()
        now=time.time()
        for i,bot in enumerate(self.ai):
            acts=bot.schedule_bets(self)
            t0=now
            for delay,key,amt in acts:
                self.ai_events.append((t0+delay, i, key, amt))
        self.ai_events.sort(key=lambda x:x[0])

    def update_ai(self, now):
        if self.state!='BETTING': return
        if not self.ai_events: return
        fire=[]
        while self.ai_events and self.ai_events[0][0]<=now:
            fire.append(self.ai_events.pop(0))
        for t, idx, key, amt in fire:
            self.ai[idx].place(key, amt, self)

    def run(self):
        running=True; self._pending_ai_count=None
        while running:
            dt=self.clock.tick(60)/1000.0
            for e in pygame.event.get():
                if e.type==pygame.QUIT: running=False
                elif e.type==pygame.MOUSEBUTTONDOWN:
                    mx,my=self.to_virtual_coords(e.pos)
                    if self.modal_open:
                        hit=False
                        for rect,action in self.modal_buttons:
                            if rect.collidepoint(mx,my):
                                hit=True
                                if action=='ok':
                                    self.modal_open=False; self.start_new_game()
                                elif action=='withdraw_all':
                                    self.modal_open=False; self.bank_withdraw(self.bank)
                                else:
                                    self.modal_open=False
                                break
                        if hit: continue
                        else: continue
                    if e.button in (1,3): self.handle_click(mx,my, right=(e.button==3))
                elif e.type==pygame.KEYDOWN:
                    if self.modal_open:
                        if e.key in (pygame.K_RETURN, pygame.K_y):
                            self.modal_open=False; self.start_new_game(); continue
                        elif e.key==pygame.K_w:
                            self.modal_open=False; self.bank_withdraw(self.bank); continue
                        elif e.key in (pygame.K_ESCAPE, pygame.K_n):
                            self.modal_open=False; continue

                    if self.chat_open:
                        if e.key==pygame.K_ESCAPE: self.chat_open=False; self.chat_input=""; continue
                        elif e.key==pygame.K_RETURN:
                            if self.chat_input.strip() and not self.chat_busy:
                                q=self.chat_input.strip(); self.chat_input=""; self.ask_dealer_async(q)
                            continue
                        elif e.key==pygame.K_BACKSPACE:
                            self.chat_input=self.chat_input[:-1]; continue
                        else:
                            ch=e.unicode
                            if ch and ch.isprintable(): self.chat_input+=ch
                            continue
                    if self.show_settings:
                        if e.key==pygame.K_UP: self.settings_sel=(self.settings_sel-1)%10
                        elif e.key==pygame.K_DOWN: self.settings_sel=(self.settings_sel+1)%10
                        elif e.key==pygame.K_LEFT: self.adjust_setting(-1)
                        elif e.key==pygame.K_RIGHT: self.adjust_setting(1)
                        elif e.key in (pygame.K_RETURN, pygame.K_ESCAPE): self.show_settings=False
                    else:
                        if e.key==pygame.K_SPACE: self.spin()
                        elif e.key in [pygame.K_1,pygame.K_2,pygame.K_3,pygame.K_4,pygame.K_5,pygame.K_6]: self.chip_i=e.key-pygame.K_1
                        elif e.key==pygame.K_u: self.undo()
                        elif e.key==pygame.K_c: self.clear()
                        elif e.key==pygame.K_r: self.rebet()
                        elif e.key==pygame.K_b: self.deposit_selected()
                        elif e.key==pygame.K_n: self.withdraw_selected()
                        elif e.key==pygame.K_s: self.show_settings=not self.show_settings
                        elif e.key==pygame.K_SLASH: self.chat_open=not self.chat_open()
                        # Shift variants: B=deposit all from table; N=withdraw all from bank
                        elif e.key==pygame.K_b and (e.mod & pygame.KMOD_SHIFT): self.bank_deposit(self.on_table())
                        elif e.key==pygame.K_n and (e.mod & pygame.KMOD_SHIFT): self.bank_withdraw(self.bank)

            now=time.time()
            self.update_ai(now)

            if self.state=='SPINNING':
                if self.spin_sub=='free': self._update_spin_free(dt, now)
                elif self.spin_sub=='lockin': self._update_spin_lockin(dt, now)
                elif self.spin_sub=='bounce': self._update_spin_bounce(dt, now)
            elif self.state=='RESULT':
                if now>=self.payout_display_until and now>=self.result_hold_until:
                    zones=self.build_zones(self.layout()[1]); self.move_winners_to_pile(zones); self.state='PAYOUT_MOVE'
            elif self.state=='PAYOUT_MOVE':
                if not self.transfers:
                    if self._pending_ai_count is not None:
                        self.set_ai_count(self._pending_ai_count); self._pending_ai_count=None
                    self.bets.clear(); self.dolly_rect=None
                    for bot in self.ai: bot.clear()
                    self.maybe_chatter_before_betting()
                    self.schedule_ai()
                    self.state='BETTING'
                    if self.is_broke():
                        self.notify_out_of_money()
                        self.prompt_new_game()

            self.draw()
        self.dealer.stop()
        self._save_bank()
        pygame.quit()

    def maybe_chatter_before_betting(self):
        if self.is_broke():
            self.notify_out_of_money()
            self.prompt_new_game()
            return
        if self.chatter_mode==0: 
            self.dealer.say("Place your bets, please."); return
        base=random.choice(["Bets are open.","Place your bets, please.","Bring your chips in."])
        msg=base
        if self.history_nets:
            last=self.history_nets[-1]
            if last>0: msg+=" Nice pickup last spin."
            elif last<0: msg+=" Fresh spin, anything can happen."
        self.dealer.say(msg)

    def ask_dealer_async(self, question):
        self.chat_busy=True
        self.chat_log.append(("You", question))
        def worker():
            ans=self.brain.ask(question)
            self.chat_log.append(("Dealer", ans))
            self.dealer.say(ans)
            self.chat_busy=False
        threading.Thread(target=worker, daemon=True).start()

    def draw_settings_overlay(self):
        pad=18; w=820; h=500; x=VIRTUAL_W//2 - w//2; y=VIRTUAL_H//2 - h//2
        soft_shadow(self.canvas,(x,y,w,h),24,10,(0,0,0,160))
        draw_rounded(self.canvas,(x,y,w,h),(30,32,40),14)
        title=self.big.render("Settings",True,(235,236,242)); self.canvas.blit(title,(x+20,y+16))
        cm={0:"Off",1:"Normal",2:"Lively"}[self.chatter_mode]
        items=[
            ("Skyline", f"{'ON' if self.show_skyline else 'OFF'}"),
            ("Result Hold", f"{self.result_hold:.1f}s"),
            ("Wheel Friction", f"{self.wheel_fric:.3f}"),
            ("Ball Friction", f"{self.ball_fric:.3f}"),
            ("Voice Rate", f"{self.voice_rate} wpm"),
            ("AI Aggression", f"{self.ai_aggr:.2f}×"),
            ("AI Players", f"{len(self.ai)}"),
            ("SFX Volume", f"{int(self.sfx_volume*100)}%"),
            ("Wheel Speed Boost", f"{self.wheel_speed_boost:.2f}×"),
            ("Dealer Chatter", cm),
        ]
        for i,(k,v) in enumerate(items):
            row_y=y+80+i*40
            col=(255,255,255) if i==self.settings_sel else (205,208,214)
            t1=self.font.render(k,True,col); t2=self.font.render(v,True,col)
            self.canvas.blit(t1,(x+24,row_y)); self.canvas.blit(t2,(x+w-24-t2.get_width(),row_y))
        help=self.small.render("↑/↓ select  •  ←/→ adjust  •  Enter/Esc close",True,(190,193,199))
        self.canvas.blit(help,(x+24,y+h-36))

    def adjust_setting(self, direction):
        idx=self.settings_sel
        if idx==0: self.show_skyline=not self.show_skyline
        elif idx==1: self.result_hold = clamp(self.result_hold + 0.1*direction, 0.6, 2.5)
        elif idx==2: self.wheel_fric = clamp(self.wheel_fric + 0.001*direction, 0.970, 0.998)
        elif idx==3: self.ball_fric = clamp(self.ball_fric + 0.001*direction, 0.970, 0.995)
        elif idx==4:
            self.voice_rate = clamp(self.voice_rate + 5*direction, 130, 190)
            self.dealer.rate = int(self.voice_rate)
        elif idx==5: self.ai_aggr = clamp(self.ai_aggr + 0.1*direction, 0.5, 2.0)
        elif idx==6: self.set_ai_count(len(self.ai)+direction)
        elif idx==7:
            self.sfx_volume = clamp(self.sfx_volume + 0.05*direction, 0.0, 1.0)
            self.snd.sfx = self.sfx_volume
        elif idx==8:
            self.wheel_speed_boost = clamp(self.wheel_speed_boost + 0.1*direction, 0.5, 2.5)
        elif idx==9:
            self.chatter_mode = int(clamp(self.chatter_mode + direction, 0, 2))

if __name__=="__main__":
    Game().run()
