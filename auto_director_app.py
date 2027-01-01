"""Auto Director: any mics to any ATEM inputs."""
import os, sys
os.environ["SD_ENABLE_ASIO"] = "1"   # must be set before sounddevice loads
import json, time, socket, struct, threading
import numpy as np
import sounddevice as sd
import webview
import webbrowser
from zeroconf import Zeroconf, ServiceBrowser, IPVersion

CFG = os.path.join(os.path.dirname(os.path.abspath(
        sys.executable if getattr(sys, "frozen", False) else __file__)), "switcher_settings.json")

MICS = "ABCD"

SLIDERS = [  # setting, label, lowest, highest, step
    ("min_shot", "Shortest time on a shot (s)", 1, 10, 0.5),
    ("attack", "Talk this long to count (s)", 0.1, 2, 0.1),
    ("release", "Pause this long = stopped (s)", 0.2, 3, 0.1),
    ("overlap", "Overlap before 2-shot or crosstalk (s)", 0.5, 4, 0.1),
    ("silence_wide", "Quiet before going wide (s)", 2, 20, 0.5),
    ("bleed_db", "Bleed margin (dB under loudest)", 2, 20, 1),
]

SHOTS = ["A", "B", "C", "D", "A+B", "C+D", "WIDE"]

DEFAULTS = {
    "ip": "192.168.10.240", "device": "",
    "channels": [3, 4, 5, 6], "thresholds": [-38, -38, -38, -38],
    "inputs": {s: i + 1 for i, s in enumerate(SHOTS)},
    "bleed_db": 8, "attack": 0.4, "release": 0.7, "min_shot": 2.5,
    "silence_wide": 4.0, "turn_window": 7.0, "turns": 3, "overlap": 1.2, "solo": 2.5,
}

class ATEM:
    """Just enough of the ATEM network protocol to cut and to see program."""
    HELLO = bytes.fromhex("101453ab00000000003a00000100000000000000")

    def __init__(self, ip):
        self.ip, self.connected, self.program = ip, False, None
        self.model, self.inputs = "", {}
        self.running, self.lock = True, threading.Lock()
        self.session, self.acked, self.resend_asked = 0, 0, 0   # for atem_test.py
        threading.Thread(target=self.loop, daemon=True).start()

    def packet(self, flags, ack=0, pid=0, body=b""):
        return struct.pack("!6H", (flags << 11) | (12 + len(body)), self.session,
                           ack, 0, 0, pid) + body

    def loop(self):
        while self.running:
            try:
                self.run_session()
            except OSError:
                pass                      # timed out or unplugged: try again
            self.connected = False
            time.sleep(1)

    def run_session(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(3)
            sock.connect((self.ip, 9910))
            self.sock, self.session = sock, 0x53AB
            self.sent, self.next_id, last = {}, 1, 0
            sock.send(self.HELLO)
            while self.running:
                data = sock.recv(4096)
                if len(data) < 12:
                    continue
                head, session, ack, resend, _, pid = struct.unpack("!6H", data[:12])
                flags = head >> 11
                if flags & 0x02:          # hello reply
                    sock.send(bytes.fromhex("800c53ab0000000000030000"))
                    continue
                self.session = session
                if flags & 0x10:
                    self.acked = ack
                if flags & 0x08:          # switcher missed some of our packets
                    self.resend_asked += 1
                    with self.lock:
                        for i in sorted(self.sent):
                            if i >= resend:
                                sock.send(self.sent[i])
                if flags & 0x01:          # must be acknowledged, in order
                    if pid == (last + 1) % 0x8000:
                        last = pid
                        self.parse(data[12:])
                    sock.send(self.packet(0x10, ack=last))

    def parse(self, body):
        while len(body) >= 8:
            size = struct.unpack("!H", body[:2])[0]
            if size < 8:
                return
            name, value = body[4:8], body[8:size]
            if name == b"PrgI" and value[0] == 0:
                self.program = struct.unpack("!H", value[2:4])[0]
            elif name == b"_pin":         # product name
                self.model = value[:44].split(b"\0")[0].decode(errors="ignore")
            elif name == b"InPr":         # input number and its short label
                source = struct.unpack("!H", value[:2])[0]
                self.inputs[source] = value[22:26].split(b"\0")[0].decode(errors="ignore")
            elif name == b"InCm":         # initial state finished
                self.connected = True
            body = body[size:]

    def cut(self, source):
        command = struct.pack("!HH4sBBH", 12, 0, b"CPgI", 0, 0, source)
        with self.lock:
            data = self.packet(0x01, pid=self.next_id, body=command)
            self.sent[self.next_id] = data
            self.sent.pop(self.next_id - 50, None)
            self.next_id += 1
            try:
                self.sock.send(data)
            except OSError:
                pass

    def close(self):
        self.running = False

class Director:
    """Decides which shot should be on air."""
    def __init__(self):
        self.on = [0.0] * 4       # time each mic has been loud
        self.off = [0.0] * 4      # time each mic has been quiet
        self.talking = set()
        self.turns = []           # (time, speaker)
        self.quiet_since = None
        self.overlap_since = None

    def update(self, levels, c, now, dt):
        loudest = max(levels)
        for i, m in enumerate(MICS):
            loud = levels[i] > c["thresholds"][i] and levels[i] >= loudest - c["bleed_db"]
            if loud:
                self.on[i] += dt
                self.off[i] = 0
                if self.on[i] >= c["attack"]:
                    self.talking.add(m)
            else:
                self.off[i] += dt
                if self.off[i] >= c["release"]:
                    self.on[i] = 0
                    self.talking.discard(m)

        self.turns = [t for t in self.turns if now - t[0] <= c["turn_window"]]
        if not self.talking:
            self.overlap_since = None
            self.quiet_since = self.quiet_since or now
            return "QUIET" if now - self.quiet_since >= c["silence_wide"] else None
        self.quiet_since = None

        # A handoff briefly looks like two people: wait to be sure it is real.
        if len(self.talking) > 1:
            self.overlap_since = self.overlap_since or now
            if now - self.overlap_since < c["overlap"]:
                return None
            return self.group(self.talking)
        self.overlap_since = None

        if len(self.talking) == 1:
            who = next(iter(self.talking))
            if not self.turns or self.turns[-1][1] != who:
                self.turns.append((now, who))
            recent = self.turns[-(c["turns"] + 1):]
            trading = len(recent) > c["turns"] and now - self.turns[-1][0] < c["solo"]
            if trading:                               # quick back-and-forth
                return self.group({w for _, w in recent})
            return who

    @staticmethod
    def group(people):
        if people <= {"A", "B"}:
            return "A+B"
        if people <= {"C", "D"}:
            return "C+D"
        return "CROSS"

class Finder:
    """Listens for ATEM switchers announcing themselves on the network."""
    TYPES = ["_blackmagic._tcp.local.", "_switcher_ctrl._udp.local."]

    def __init__(self):
        self.found, self.names = [], {}
        self.zc = Zeroconf(ip_version=IPVersion.V4Only)
        self.browser = ServiceBrowser(self.zc, self.TYPES, handlers=[self.seen])

    def seen(self, zeroconf, service_type, name, state_change):
        info = zeroconf.get_service_info(service_type, name)
        if not info:
            return
        # Other Blackmagic gear uses _blackmagic too, so check what it is.
        if service_type == self.TYPES[0] and info.properties.get(b"class") != b"AtemSwitcher":
            return
        for ip in info.parsed_addresses(IPVersion.V4Only):
            self.names[ip] = name.split("._")[0]
            if ip not in self.found:
                self.found.append(ip)

MODELS = {  # model: number of inputs
    "ATEM Mini": 4, "ATEM Mini Pro": 4, "ATEM Mini Pro ISO": 4,
    "ATEM Mini Extreme": 8, "ATEM Mini Extreme ISO": 8, "ATEM Mini Extreme ISO G2": 8,
    "ATEM SDI": 4, "ATEM SDI Pro ISO": 4, "ATEM SDI Extreme ISO": 8,
    "ATEM Television Studio": 6, "ATEM Television Studio HD": 8, "ATEM Television Studio Pro HD": 8,
    "ATEM Television Studio Pro 4K": 8, "ATEM Television Studio HD8": 8,
    "ATEM Television Studio HD8 ISO": 8, "ATEM Television Studio 4K8": 8,
    "ATEM Production Studio 4K": 8, "ATEM 1 M/E Production Switcher": 8,
    "ATEM 1 M/E Production Studio 4K": 10, "ATEM 2 M/E Production Switcher": 16,
    "ATEM 2 M/E Production Studio 4K": 20, "ATEM 2 M/E Broadcast Studio 4K": 20,
    "ATEM 4 M/E Broadcast Studio 4K": 20,
    "ATEM 1 M/E Constellation HD": 10, "ATEM 2 M/E Constellation HD": 20,
    "ATEM 4 M/E Constellation HD": 40, "ATEM 1 M/E Constellation 4K": 10,
    "ATEM 2 M/E Constellation 4K": 20, "ATEM 4 M/E Constellation 4K": 40,
    "ATEM 4 M/E Constellation 4K Plus": 80, "ATEM Constellation 8K": 40,
}

AUTO = "Auto (ask the switcher)"

class Brain:
    """mics: [{name,channel,threshold,input,priority}]  groups: [{members (line numbers),input,trade}]"""
    def __init__(self):
        self.on, self.off, self.talking, self.turns = {}, {}, set(), []
        self.quiet = self.overlap = None

    @staticmethod
    def shot(people, mics, groups, wide, trading=False):
        if len(people) == 1:
            return mics[next(iter(people))]["input"]
        if not trading:
            for i in sorted(people):
                if mics[i]["priority"]:
                    return mics[i]["input"]
        fits = []
        for g in groups:
            members = set(g["members"])
            if people <= members and (g["trade"] or not trading):
                fits.append((len(members), g["input"]))
        return min(fits)[1] if fits else wide      # smallest group that holds everyone

    def update(self, levels, c, now, dt):
        mics, groups, wide = c["mics"], c["groups"], c["wide"]
        loudest = max(levels, default=-90)
        for i, m in enumerate(mics):
            if levels[i] > m["threshold"] and levels[i] >= loudest - c["bleed_db"]:
                self.on[i], self.off[i] = self.on.get(i, 0) + dt, 0
                if self.on[i] >= c["attack"]:
                    self.talking.add(i)
            else:
                self.off[i] = self.off.get(i, 0) + dt
                if self.off[i] >= c["release"]:
                    self.on[i] = 0
                    self.talking.discard(i)
        self.turns = [t for t in self.turns if now - t[0] <= c["turn_window"]]
        if not self.talking:
            self.overlap = None
            self.quiet = self.quiet or now
            return c.get("quiet", wide) if now - self.quiet >= c["silence_wide"] else None
        self.quiet = None
        if len(self.talking) > 1:
            self.overlap = self.overlap or now
            if now - self.overlap < c["overlap"]:
                return None
            return self.shot(self.talking, mics, groups, wide)
        self.overlap = None
        who = next(iter(self.talking))
        if not self.turns or self.turns[-1][1] != who:
            self.turns.append((now, who))
        recent = self.turns[-(c["turns"] + 1):]
        if len(recent) > c["turns"] and now - self.turns[-1][0] < c["solo"]:
            return self.shot({w for _, w in recent}, mics, groups, wide, True)
        return mics[who]["input"]


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><style>
:root{color-scheme:dark}
body{margin:0 auto;max-width:1152px;padding:24px;background:#0e0f13;color:#f4f5f7;font:14px "Segoe UI",sans-serif;user-select:none}
.row{display:flex;justify-content:space-between;align-items:center;gap:10px}
.col{display:flex;flex-direction:column;gap:14px}[hidden]{display:none!important}
.card{background:#17191f;border:1px solid #262a33;border-radius:16px;padding:18px;display:flex;flex-direction:column;gap:12px}
.mute{color:#9aa1ae;font-size:12px}button{font:inherit;color:#f4f5f7;border:0;cursor:pointer;background:#22252d;border-radius:8px}
.chip{position:relative;display:inline-block;background:#22252d;border-radius:8px;padding:5px 10px;font-size:12px;white-space:nowrap;font-weight:400}
.chip::after{content:" ▾"}.chip select{position:absolute;inset:0;width:100%;opacity:0;cursor:pointer}
option{background:#22252d;color:#f4f5f7}
.shot{flex:1;min-width:130px;height:84px;border-radius:12px;border:2px solid #2c303a;background:#1f222a;font-size:18px;font-weight:600;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:6px;cursor:pointer}
.shot.on{border-color:#ff3b47;background:#3a151b}
.bar{height:6px;border-radius:3px;background:#2a2e38}.bar div{height:6px;border-radius:3px;background:#6b7280;width:0}
#auto{border-radius:999px;padding:12px 28px;font-weight:700;font-size:15px}
.i{display:inline-block;width:15px;height:15px;line-height:15px;text-align:center;border:1px solid #9aa1ae;border-radius:50%;font-size:11px;color:#9aa1ae;margin-left:6px;position:relative}
#tipbox{position:fixed;display:none;width:230px;background:#f4f5f7;color:#14161b;padding:10px 12px;border-radius:10px;font:12px/1.5 "Segoe UI",sans-serif;text-align:left;z-index:99;pointer-events:none}
input[type=range]{-webkit-appearance:none;width:100%;height:6px;border-radius:3px;margin:6px 0 0}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:12px;height:12px;border-radius:50%;background:#ff7a45}
</style></head><body>
<div id="main" class="col" style="gap:18px">
<div class="row"><h1 style="margin:0;font-size:22px">Auto <span style="color:#ff7a45">Director</span></h1><div class="row"><span class="mute" id="problem"></span><span id="tdev"></span><span id="tatem"></span><button onclick="show(true)" aria-label="Settings" style="width:44px;height:36px;font-size:18px">⚙</button></div></div>
<div class="card"><div class="row"><span class="mute">ON AIR</span><button id="auto" onclick="api.toggle()"></button></div><div class="row" id="shots" style="flex-wrap:wrap"></div></div>
<div id="mics" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px"></div></div>
<div id="settings" class="col" style="gap:18px" hidden>
<div class="row"><h1 style="margin:0;font-size:22px">⚙ Settings</h1><button onclick="show(false)" style="background:#ff7a45;color:#14161b;border-radius:999px;padding:10px 24px;font-weight:700">Done</button></div>
<div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px;align-items:start"><div class="col"><div class="card" id="conn"></div><div class="card" id="cam"></div></div><div class="card" id="people"></div><div class="col"><div class="card" id="groups"></div><div class="card" id="time"></div></div></div><div class="row" style="justify-content:flex-start"><button style="padding:6px 12px" onclick="api.save_as()">Save setup as</button><button style="padding:6px 12px" onclick="api.open_setup().then(()=>api.state()).then(x=>{s=x;build()})">Open setup</button></div></div>
<div style="display:flex;justify-content:center;align-items:center;gap:10px;margin-top:24px"><span class="mute">Find this helpful?</span><button onclick="api.support()" style="background:#ffdd00;color:#14161b;font-weight:600;font-size:13px;border-radius:999px;padding:8px 16px">☕ Buy me a coffee</button></div>
<script>
const $=id=>document.getElementById(id);
let api,s,o,ticks=0;const chips=[];
const mic=i=>s.cfg.mic_names[i]||MICS[i];
const auto_=n=>n==="WIDE"?"Wide":n.split("+").map(m=>mic(MICS.indexOf(m))).join(" + ");
const label=n=>s.cfg.labels[n]||auto_(n);
const fields=[];
function field(parent,get,set,hint){const f=el("input","chip");f.size=11;f.style.cssText="border:0;color:inherit;font-size:13px";parent.append(f);f.oninput=()=>set(f.value);fields.push({f,get,hint})}
const el=(tag,cls,html)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(html!=null)e.innerHTML=html;return e};
// a small tag that opens a dropdown; list() gives [value,label] pairs
function chip(parent,list,get,set,text){const w=el("span","chip"),t=el("span"),m=el("select");w.append(t,m);parent.append(w);
 w.onclick=e=>e.stopPropagation();m.onchange=()=>{set(m.value);m.blur()};chips.push({t,m,list,get,text,sig:""});return w}
function sync(){for(const x of fields){if(document.activeElement!==x.f)x.f.value=x.get();if(x.hint)x.f.placeholder=x.hint()}
 for(const c of chips){const cur=String(c.get()),items=c.list();
 if(document.activeElement!==c.m){const sig=JSON.stringify(items)+cur;if(sig!==c.sig){c.sig=sig;c.m.innerHTML="";if(!items.some(i=>String(i[0])===cur))c.m.add(new Option("Choose…",cur));for(const [v,l] of items)c.m.add(new Option(l,v));c.m.value=cur}}
 const hit=items.find(i=>String(i[0])===cur);c.t.textContent=c.text?c.text(hit):hit?hit[1]:"Choose"}}
const range=(a,b,step,f)=>{const r=[];for(let v=a;v<=b;v+=step)r.push([v,f(v)]);return r};
const inputs=()=>range(1,Math.max(s.count,8),1,v=>"Input "+v+(s.names[v]&&s.names[v]!=v?" · "+s.names[v]:""));
const short=n=>n.replace(/^Microphone \(/,"").replace(/\) \[(.*)\]$/," · $1");
const devs=()=>o.devices.map(d=>[d,short(d)]),atems=()=>o.atems.map(a=>[a[0],a[1]+" · "+a[0]]);
const put=(k,v)=>api.set(k,v);
const inputChip=(parent,k)=>chip(parent,inputs,()=>s.cfg.inputs[k],v=>put("inputs."+k,v),h=>"Input "+s.cfg.inputs[k]);
const chanChip=(parent,i)=>chip(parent,()=>range(1,16,1,v=>"USB "+v),()=>s.cfg.channels[i],v=>put("channels."+i,v));
const dbChip=(parent,i)=>chip(parent,()=>{const r=range(-70,-20,2,v=>v+" dB"),c=s.cfg.thresholds[i];if(!r.some(x=>x[0]===c))r.push([c,c+" dB"]);return r},()=>s.cfg.thresholds[i],v=>put("thresholds."+i,v));
const tipbox=document.body.appendChild(Object.assign(document.createElement("div"),{id:"tipbox"}));
document.addEventListener("mouseover",e=>{const i=e.target.closest(".i");if(!i){tipbox.style.display="none";return}
 tipbox.textContent=i.dataset.tip;tipbox.style.display="block";const r=i.getBoundingClientRect(),w=tipbox.offsetWidth,h=tipbox.offsetHeight,W=document.documentElement.clientWidth,H=document.documentElement.clientHeight;
 tipbox.style.left=Math.max(8,Math.min(r.left-w/2,W-w-8))+"px";tipbox.style.top=(r.bottom+8+h>H?Math.max(8,r.top-h-8):r.bottom+8)+"px"});
const tip=t=>t?'<span class="i" data-tip="'+t+'">i</span>':"";
function line(card,label,t){const r=el("div","row",'<span style="font-size:13px">'+label+tip(t)+'</span>'),right=el("span","row");right.style.gap="6px";r.append(right);card.append(r);return right}
const TIMES=[["min_shot","Shortest shot",1,10,.5,"How long a shot stays up before it can cut again. Raise it if switching feels busy."],["attack","Talk to count",.1,2,.1,"How long someone must talk before it counts. Raise it if coughs cause cuts."],["release","Pause to stop",.2,3,.1,"How long a pause means they stopped."],["overlap","Overlap",.5,4,.1,"How long two people talk over each other before a 2-shot or crosstalk cut."],["silence_wide","Quiet wait",2,20,.5,"How long nobody talks before the silence camera."]];
const sliders={};
function paint(k){const [r,b,lo,hi]=sliders[k],p=(r.value-lo)/(hi-lo)*100;b.textContent=(+r.value).toFixed(1)+" s";r.style.background="linear-gradient(90deg,#ff7a45 "+p+"%,#2a2e38 "+p+"%)"}
function buildTiming(){$("time").innerHTML="<b>Timing and pickup</b>";
 chip(line($("time"),"Bleed margin","A mic this far below the loudest counts as pickup from a neighbor."),()=>range(2,20,1,v=>v+" dB"),()=>s.cfg.bleed_db,v=>put("bleed_db",v));
 for(const [k,n,lo,hi,step,t] of TIMES){const d=el("div","",'<div class="row" style="font-size:13px"><span>'+n+tip(t)+'</span><b></b></div>'),r=el("input");r.type="range";r.min=lo;r.max=hi;r.step=step;r.value=s.cfg[k];r.oninput=()=>{paint(k);put(k,r.value)};d.append(r);$("time").append(d);sliders[k]=[r,d.querySelector("b"),lo,hi];paint(k)}
 const reset=el("span","mute","Reset to defaults");reset.style.cssText="cursor:pointer;align-self:flex-end";reset.onclick=()=>{for(const k in sliders){sliders[k][0].value=o.defaults[k];paint(k);put(k,o.defaults[k])}put("bleed_db",o.defaults.bleed_db)};$("time").append(reset)}
let sig="";
const camName=g=>g.name||g.members.map(i=>s.cfg.mics[i].name).join(" + ")||"Group shot";
const shots=()=>[...s.cfg.mics.map((m,i)=>({label:()=>s.cfg.mics[i].name,key:"mics."+i+".input",get:()=>s.cfg.mics[i].input})),
 ...s.cfg.groups.map((g,i)=>({label:()=>camName(s.cfg.groups[i]),key:"groups."+i+".input",get:()=>s.cfg.groups[i].input})),
 {label:()=>s.cfg.wide_name,key:"wide",get:()=>s.cfg.wide}];
const camChip=(p,key,get)=>chip(p,inputs,get,v=>put(key,v),()=>"Input "+get());
function tick(parent,on,set,label){const l=el("label","mute"),c=el("input");c.type="checkbox";c.checked=on;c.onchange=()=>set(c.checked);l.append(c," ",label);parent.append(l)}
function btn(parent,text,fn){const b=el("button","chip2",text);b.style.padding="5px 10px";b.onclick=fn;parent.append(b)}
const change=async p=>{await p;s=await api.state();build()};
function build(){
 chips.length=fields.length=0;for(const id of["tdev","tatem","shots","mics","conn","people","groups","cam","time"])$(id).innerHTML="";
 sig=s.cfg.mics.length+"/"+s.cfg.groups.length;
 chip($("tdev"),devs,()=>s.cfg.device,v=>put("device",v),h=>(s.sound?"● ":"○ ")+(h?h[1].replace(/ Multichannel.*| · .*/,""):"Choose sound"));
 chip($("tatem"),atems,()=>s.cfg.ip,v=>put("ip",v),()=>s.live?"● "+s.atem:"○ ATEM not connected");
 $("conn").innerHTML="<b>Connections</b>";
 chip(line($("conn"),"Sound device"),devs,()=>s.cfg.device,v=>put("device",v),h=>h?h[1].replace(/ Multichannel.*| · .*/,""):"Choose");
 chip(line($("conn"),"ATEM switcher"),atems,()=>s.cfg.ip,v=>put("ip",v),()=>s.live?s.atem.replace("ATEM ",""):"Choose");
 field(line($("conn"),"ATEM IP"),()=>s.cfg.ip,()=>{});const ip=fields[fields.length-1].f;ip.onchange=()=>put("ip",ip.value.trim());
 chip(line($("conn"),"ATEM model"),()=>o.models.map(m=>[m,m]),()=>s.cfg.model||o.models[0],v=>put("model",v),h=>h&&h[0]!==o.models[0]?h[1]:"Auto");
 for(const x of shots()){const b=el("div","shot",'<span class="nm"></span>');b.onclick=()=>api.source(x.get());camChip(b,x.key,x.get);$("shots").append(b)}
 $("people").innerHTML="<b>People and their cameras"+tip("One entry per mic. Give each person a name, their camera input, the USB channel of their mic and how loud they must be to count. Priority keeps that person on their own camera when others talk over them.")+"</b>";$("groups").innerHTML="<b>Group shots"+tip("A camera that shows more than one person. Tick who is in it and choose its input. When those people talk together, it cuts to that camera. The smallest group that includes everyone talking wins.")+"</b>";
 s.cfg.mics.forEach((m,i)=>{const k="mics."+i+".",get=()=>s.cfg.mics[i];
  const c=el("div","card",'<div class="row"><b></b><span class="mute state"></span></div><div class="bar"><div></div></div>'),f=el("div","row");c.append(f);
  const ch=p=>chip(p,()=>range(1,32,1,v=>"USB "+v),()=>get().channel,v=>put(k+"channel",v));
  const db=p=>chip(p,()=>range(-70,-20,2,v=>v+" dB"),()=>get().threshold,v=>put(k+"threshold",v),()=>get().threshold+" dB");
  ch(f);db(f);$("mics").append(c);
  const d=el("div","col"),a=el("div","row"),b=el("div","row");d.append(a,b);$("people").append(d);
  field(a,()=>get().name,v=>put(k+"name",v));camChip(a,k+"input",()=>get().input);
  ch(b);db(b);tick(b,m.priority,v=>put(k+"priority",v),"Priority");btn(b,"✕",()=>change(api.remove("mics",i)))});
 btn($("people"),"+ Add person",()=>change(api.add("mics")));
 s.cfg.groups.forEach((g,i)=>{const k="groups."+i+".",get=()=>s.cfg.groups[i];
  const d=el("div","col"),a=el("div","row"),w=el("div"),b=el("div","row");d.append(a,w,b);$("groups").append(d);
  field(a,()=>get().name||"",v=>put(k+"name",v),()=>camName({...get(),name:""}));camChip(a,k+"input",()=>get().input);
  s.cfg.mics.forEach((m,j)=>tick(w,g.members.includes(j),v=>put(k+"members",v?[...get().members,j]:get().members.filter(x=>x!==j)),m.name));
  const q=el("span");b.append(q);tick(q,g.trade,v=>put(k+"trade",v),"Also on quick turns");q.insertAdjacentHTML("beforeend",tip("Also use this shot when these people trade lines quickly, such as a fast question and answer, not only when they talk at the same time."));btn(b,"Delete",()=>change(api.remove("groups",i)))});
 btn($("groups"),"+ Add group shot",()=>change(api.add("groups")));
 $("cam").innerHTML="<b>Wide and silence</b>";
 const r=line($("cam"),"");field(r.parentElement.firstChild,()=>s.cfg.wide_name,v=>put("wide_name",v));camChip(r,"wide",()=>s.cfg.wide);r.parentElement.firstChild.insertAdjacentHTML("beforeend",tip("Your wide camera. Also used for crosstalk, when no group shot fits."));
 camChip(line($("cam"),"Silence","Used when nobody is talking."),"quiet",()=>s.cfg.quiet);
 buildTiming()}
function draw(){
 if(sig!==s.cfg.mics.length+"/"+s.cfg.groups.length)build();
 $("problem").textContent=s.problem;$("auto").textContent=s.auto?"AUTO  ·  space to pause":"PAUSED  ·  space to start";$("auto").style.background=s.auto?"#1f9d57":"#3a3f4b";
 const list=shots(),on=list.findIndex(x=>x.get()===s.program);
 list.forEach((x,i)=>{const b=$("shots").children[i];b.classList.toggle("on",i===on);b.querySelector(".nm").textContent=x.label()});
 s.cfg.mics.forEach((m,i)=>{const t=s.talking.includes(i),c=$("mics").children[i],f=c.querySelector(".bar div");c.querySelector("b").textContent=m.name;c.querySelector(".state").textContent=t?"Talking":"Quiet";f.style.width=Math.max(0,Math.min(100,(s.levels[i]+70)/.7))+"%";f.style.background=t?"#ff7a45":"#6b7280"});
 sync()}
function show(settings){$("settings").hidden=!settings;$("main").hidden=settings}
document.addEventListener("keydown",e=>{if(["INPUT","SELECT"].includes(e.target.tagName))return;if(e.code==="Space"){e.preventDefault();api.toggle()}});
async function start(){api=window.pywebview.api;s=await api.state();o=await api.options();build();
 (async function poll(){s=await api.state();if(++ticks%20===0)o=await api.options();draw();setTimeout(poll,100)})()}
window.addEventListener("pywebviewready",start);
</script></body></html>
"""


class Api:
    """Runs the switcher and answers the screen."""
    def __init__(self):
        self._cfg = json.loads(json.dumps(DEFAULTS))
        if os.path.exists(CFG):
            with open(CFG) as f:
                self._cfg.update(json.load(f))
        for k in ("CROSS", "QUIET"):
            self._cfg["inputs"].setdefault(k, self._cfg["inputs"]["WIDE"])
        self._cfg.setdefault("mic_names", list(MICS))
        self._cfg.setdefault("labels", {})
        self._lock = threading.RLock()
        self._levels, self._stream, self._atem, self._problem = [-90.0] * 4, None, None, ""
        self._director, self._finder = Director(), Finder()
        self._auto, self._shot, self._cut_at = False, "QUIET", 0
        self._pending = bool(self._cfg["device"])

    def _devices(self):
        apis = sd.query_hostapis()
        return {f"{d['name']} [{apis[d['hostapi']]['name']}]": i
                for i, d in enumerate(sd.query_devices()) if d["max_input_channels"] >= 4}

    def _audio(self):
        if self._stream:
            self._stream.close()
            self._stream = None
        devices = self._devices()
        best = [n for n in devices if "Multichannel" in n and "WDM-KS" in n]
        if self._cfg["device"] not in devices and best:
            self._cfg["device"] = best[0]
        try:
            dev = devices[self._cfg["device"]]

            def heard(data, frames, t, status):
                for i, ch in enumerate(self._cfg["channels"]):
                    if 1 <= ch <= data.shape[1]:
                        self._levels[i] = float(20 * np.log10(np.sqrt(np.mean(data[:, ch - 1] ** 2)) + 1e-9))

            self._stream = sd.InputStream(device=dev, channels=sd.query_devices(dev)["max_input_channels"],
                                          samplerate=48000, blocksize=2400, dtype="float32", callback=heard)
            self._stream.start()
            self._problem = ""
        except Exception as e:
            self._stream, self._levels = None, [-90.0] * 4
            self._problem = f"No sound: choose a device in Settings ({e})"

    def _link(self):
        found = list(self._finder.found)
        if len(found) == 1 and self._cfg["ip"] not in found:
            self._cfg["ip"] = found[0]
        if self._atem:
            self._atem.close()
        self._atem = ATEM(self._cfg["ip"])

    def _live(self):
        return bool(self._atem and self._atem.connected)

    def _cut(self, source):
        self._cut_at = time.monotonic()
        if self._live():
            self._atem.cut(source)

    def _run(self):
        time.sleep(3)                       # let the ATEM announce itself
        with self._lock:
            self._audio()
            self._link()
        last = time.monotonic()
        while True:
            time.sleep(0.05)
            with self._lock:
                now = time.monotonic()
                dt, last = min(now - last, 0.2), now
                c = self._cfg
                if self._pending and self._stream and self._live():
                    self.toggle()
                if not self._live() and len(self._finder.found) == 1 and c["ip"] not in self._finder.found:
                    self._link()
                program = self._atem.program if self._live() else None
                if self._auto and program is not None and now - self._cut_at > 1 \
                        and program != c["inputs"][self._shot]:
                    self._auto, self._problem = False, "Paused: someone switched by hand"
                want = self._director.update(self._levels, c, now, dt)
                if self._auto and want and want != self._shot and now - self._cut_at >= c["min_shot"]:
                    self._shot = want
                    self._cut(c["inputs"][want])

    # ---- called by the screen ----
    def support(self):
        webbrowser.open("https://buymeacoffee.com/happybandit")

    def state(self):
        with self._lock:
            a, live = self._atem, self._live()
            names = dict(a.inputs) if live else {}
            count = MODELS.get(self._cfg.get("model")) or len([s for s in names if 0 < s < 1000]) or 8
            return dict(auto=self._auto, shot=self._shot, levels=list(self._levels),
                        talking=list(self._director.talking), program=a.program if live else None,
                        live=live, atem=(a.model or "ATEM") if live else "ATEM not connected",
                        sound=bool(self._stream), count=count,
                        names={str(k): v for k, v in names.items()}, problem=self._problem, cfg=self._cfg)

    def options(self):
        return dict(devices=list(self._devices()), models=[AUTO] + list(MODELS),
                    atems=[[ip, self._finder.names.get(ip, "ATEM")] for ip in self._finder.found],
                    defaults=DEFAULTS)

    def set(self, key, value):
        with self._lock:
            name, _, part = key.partition(".")
            if name in ("channels", "thresholds"):
                self._cfg[name][int(part)] = int(value)
            elif name == "mic_names":
                self._cfg[name][int(part)] = str(value)
            elif name == "labels":
                self._cfg[name][part] = str(value)
            elif name == "inputs":
                self._cfg[name][part] = int(value)
            elif name in ("ip", "device", "model"):
                self._cfg[name] = value
            else:
                self._cfg[name] = float(value)
            if name == "device":
                self._audio()
            if name == "ip":
                self._auto = self._pending = False
                self._link()
            with open(CFG, "w") as f:
                json.dump(self._cfg, f, indent=2)

    def press(self, shot):
        with self._lock:
            self._auto = self._pending = False
            self._shot = shot
            self._cut(self._cfg["inputs"][shot])

    def source(self, number):
        with self._lock:
            self._auto = self._pending = False
            self._cut(int(number))

    def toggle(self):
        with self._lock:
            self._pending = False
            self._auto = not self._auto
            self._director, self._cut_at = Director(), 0
            if self._auto:
                self._problem = ""
                self._cut(self._cfg["inputs"][self._shot])


LAST = os.path.join(os.path.dirname(CFG), "auto_director_last.json")
PERSON = dict(threshold=-38, priority=False)


class DirectorApi(Api):
    def __init__(self):
        self._cfg = dict(DEFAULTS, ip="", device="", wide=1, quiet=1, wide_name="Wide", groups=[],
                         mics=[dict(PERSON, name=f"Person {n}", channel=n, input=n) for n in (1, 2)])
        if os.path.exists(LAST):
            self._load(LAST)
        self._lock = threading.RLock()
        self._raw, self._stream, self._atem, self._problem = [], None, None, ""
        self._brain, self._finder = Brain(), Finder()
        self._auto, self._sent, self._cut_at, self._window = False, None, 0, None

    def _load(self, path):
        with open(path) as f:
            self._cfg.update(json.load(f))

    def _save(self, path=LAST):
        with open(path, "w") as f:
            json.dump(self._cfg, f, indent=2)

    def _devices(self):
        apis = sd.query_hostapis()
        return {f"{d['name']} [{apis[d['hostapi']]['name']}]": i
                for i, d in enumerate(sd.query_devices()) if d["max_input_channels"]}

    def _audio(self):
        if self._stream:
            self._stream.close()
            self._stream, self._raw = None, []
        try:
            dev = self._devices()[self._cfg["device"]]

            def heard(data, frames, t, status):
                self._raw = [float(x) for x in 20 * np.log10(np.sqrt(np.mean(data ** 2, axis=0)) + 1e-9)]

            self._stream = sd.InputStream(device=dev, channels=sd.query_devices(dev)["max_input_channels"],
                                          samplerate=48000, blocksize=2400, dtype="float32", callback=heard)
            self._stream.start()
            self._problem = ""
        except Exception as e:
            self._stream = None
            self._problem = "Choose a sound device" if not self._cfg["device"] else f"No sound: {e}"

    def _link(self):
        if not self._cfg["ip"] and self._finder.found:
            self._cfg["ip"] = self._finder.found[0]
        if self._atem:
            self._atem.close()
        self._atem = ATEM(self._cfg["ip"]) if self._cfg["ip"] else None

    def _heard(self):
        return [self._raw[m["channel"] - 1] if 0 < m["channel"] <= len(self._raw) else -90
                for m in self._cfg["mics"]]

    def _run(self):
        time.sleep(3)
        with self._lock:
            self._audio()
            self._link()
        last = time.monotonic()
        while True:
            time.sleep(0.05)
            with self._lock:
                now = time.monotonic()
                dt, last = min(now - last, 0.2), now
                if not self._atem and self._finder.found:
                    self._link()
                program = self._atem.program if self._live() else None
                if self._auto and self._sent and program is not None and program != self._sent \
                        and now - self._cut_at > 1:
                    self._auto, self._problem = False, "Paused: someone switched by hand"
                want = self._brain.update(self._heard(), self._cfg, now, dt)
                if self._auto and want and want != self._sent and now - self._cut_at >= self._cfg["min_shot"]:
                    self._sent = want
                    self._cut(want)

    def state(self):
        with self._lock:
            a, live = self._atem, self._live()
            names = dict(a.inputs) if live else {}
            count = MODELS.get(self._cfg.get("model")) or len([s for s in names if 0 < s < 1000]) or 8
            return dict(auto=self._auto, levels=self._heard(), talking=list(self._brain.talking),
                        program=a.program if live else None, live=live, sound=bool(self._stream),
                        atem=(a.model or "ATEM") if live else "ATEM not connected", count=count,
                        names={str(k): v for k, v in names.items()}, problem=self._problem, cfg=self._cfg)

    def set(self, key, value):
        """key is a setting, or list.index.field for a person or group."""
        with self._lock:
            parts = key.split(".")
            if len(parts) == 3:
                row, field = self._cfg[parts[0]][int(parts[1])], parts[2]
                row[field] = value if field in ("name", "priority", "trade", "members") else int(value)
            elif key in ("ip", "device", "model", "wide_name"):
                self._cfg[key] = value
            elif key in ("wide", "quiet"):
                self._cfg[key] = int(value)
            else:
                self._cfg[key] = float(value)
            if key == "device":
                self._audio()
            if key == "ip":
                self._auto = False
                self._link()
            self._save()

    def add(self, kind):
        with self._lock:
            n = len(self._cfg["mics"]) + 1
            self._cfg[kind].append(dict(PERSON, name=f"Person {n}", channel=n, input=n) if kind == "mics"
                                   else dict(name="", members=[], input=1, trade=True))
            self._brain = Brain()
            self._save()

    def remove(self, kind, index):
        with self._lock:
            del self._cfg[kind][index]
            if kind == "mics":
                for g in self._cfg["groups"]:
                    g["members"] = [m - (m > index) for m in g["members"] if m != index]
            self._brain = Brain()
            self._save()

    def source(self, number):
        with self._lock:
            self._auto = False
            self._cut(int(number))

    def toggle(self):
        with self._lock:
            self._auto, self._brain = not self._auto, Brain()
            self._sent, self._cut_at = None, 0
            if self._auto:
                self._problem = ""

    def _dialog(self, kind, old, **extra):
        kind = getattr(webview.FileDialog, kind) if hasattr(webview, "FileDialog") else getattr(webview, old)
        path = self._window.create_file_dialog(kind, file_types=("Setup (*.json)",), **extra)
        return path[0] if isinstance(path, (list, tuple)) else path

    def save_as(self):
        path = self._dialog("SAVE", "SAVE_DIALOG", save_filename="setup.json")
        if path:
            self._save(path)

    def open_setup(self):
        path = self._dialog("OPEN", "OPEN_DIALOG")
        if path:
            with self._lock:
                self._load(path)
                self._auto, self._brain = False, Brain()
                self._audio()
                self._link()
                self._save()


if __name__ == "__main__":
    api = DirectorApi()
    api._window = webview.create_window("Auto Director", html=PAGE, js_api=api, width=1200, height=800,
                                        min_size=(900, 600), background_color="#0e0f13")
    threading.Thread(target=api._run, daemon=True).start()
    webview.start()
    api._save()
    api._finder.zc.close()
