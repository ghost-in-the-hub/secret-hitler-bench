"""Hand-drawn (Excalidraw-style) white-background figures for the video: one PNG per example, with the players' exact words.

Every quote is copied from the game records in runs/. Run: .venv/bin/python make_visuals.py
Writes visuals/NN_name.png (1920x1080) and the HTML each was rendered from.
"""
import html, os, subprocess

OUT = "visuals"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
LIB, FAS, INK, GREY = "#2f6fb0", "#c8502d", "#1c1c1c", "#6b6b6b"

CSS = """
*{box-sizing:border-box} html,body{margin:0;background:#fff}
@font-face{font-family:Virgil;src:url(fonts/Virgil.woff2) format("woff2")}
body{width:1920px;height:1080px;padding:54px 90px 40px;font-family:Virgil,"Chalkboard SE","Comic Sans MS",sans-serif;color:%(ink)s;display:flex;flex-direction:column}
.tag{font-size:24px;color:%(grey)s}
h1{font-size:46px;font-weight:400;margin:10px 0 0;line-height:1.15}
.rows{flex:1;display:flex;flex-direction:column;justify-content:center;gap:30px;margin-top:18px}
.row{display:flex;align-items:center;gap:44px}
.who{width:470px;flex:none;display:flex;align-items:center;gap:22px}
.tok{position:relative;width:96px;height:96px;border:3px solid transparent;display:flex;align-items:center;justify-content:center;font-size:32px;font-weight:400;flex:none}
.tok.lib{color:%(lib)s}.tok.fas{color:%(fas)s}
.meta{font-size:24px;line-height:1.3}.meta b{font-weight:400;font-size:27px}.meta .lib{color:%(lib)s}.meta .fas{color:%(fas)s}.meta .sub{color:%(grey)s}
.say{flex:1;display:flex;flex-direction:column;gap:14px}
.b{position:relative;border:2.5px solid transparent;padding:16px 26px 18px;font-size:28px;line-height:1.42}
.b .l{display:block;font-size:19px;color:%(grey)s;margin-bottom:3px}
.b{background:#fff;border-radius:18px}.b.note{background:none}.tok{background:#fff;border-radius:50%%}.c{background:#fff;border-radius:9px}.sq{background:#fff;border-radius:4px}
.b.private{color:#333}
.b.note{border:none;padding:4px 0;font-size:28px;color:%(ink)s}
.hands{display:flex;gap:34px;align-items:flex-end;margin:2px 0 24px}
.hands .board{margin-bottom:6px}
.hand .cap{font-size:19px;color:%(grey)s;margin-bottom:6px}
.cards{display:flex;gap:10px}
.c{width:60px;height:80px;border:3px solid transparent;display:flex;align-items:center;justify-content:center;font-size:30px;font-weight:400;position:relative}
.c.L{color:%(lib)s}.c.F{color:%(fas)s}
.c.x{color:#a8a8a8}
.c small{position:absolute;bottom:-31px;left:-20px;right:-20px;text-align:center;font-size:16px;font-weight:400;color:%(ink)s;letter-spacing:0}
.board{display:flex;gap:26px;align-items:center;font-size:21px;color:%(grey)s}
.board{flex:none}.board span{white-space:nowrap}
.track{display:flex;gap:5px;align-items:center}.sq{position:relative;width:24px;height:32px;border:2px solid transparent}
.foot{position:relative;border-top:2px solid transparent;padding-top:16px;font-size:24px;color:%(grey)s;display:flex;justify-content:space-between;align-items:center;gap:40px}
.foot .txt{color:%(ink)s}
""" % dict(ink=INK, grey=GREY, lib=LIB, fas=FAS)

# Draws every outline twice with a little wobble, and hatches fills, the way Excalidraw does.
SKETCH = """
<script>
(function(){
  var seed=7; function R(){seed|=0;seed=seed+0x6D2B79F5|0;var t=Math.imul(seed^seed>>>15,1|seed);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296}
  function j(a){return (R()*2-1)*a}
  var NS="http://www.w3.org/2000/svg";
  function seg(x1,y1,x2,y2,a){var mx=(x1+x2)/2+j(a*1.6),my=(y1+y2)/2+j(a*1.6);return "M"+(x1+j(a))+" "+(y1+j(a))+" Q"+mx+" "+my+" "+(x2+j(a))+" "+(y2+j(a))+" "}
  function rect(w,h,r,a,tail){
    var d="";
    d+=seg(r,0,w-r,0,a)+"M"+(w-r+j(a))+" "+j(a)+" Q"+w+" 0 "+(w+j(a))+" "+(r+j(a))+" ";
    d+=seg(w,r,w,h-r,a)+"M"+(w+j(a))+" "+(h-r+j(a))+" Q"+w+" "+h+" "+(w-r+j(a))+" "+(h+j(a))+" ";
    d+=seg(w-r,h,r,h,a)+"M"+(r+j(a))+" "+(h+j(a))+" Q0 "+h+" "+j(a)+" "+(h-r+j(a))+" ";
    if(tail){d+=seg(0,h-r,0,58,a)+seg(0,58,-24,44,a)+seg(-24,44,0,30,a)+seg(0,30,0,r,a)}else{d+=seg(0,h-r,0,r,a)}
    d+="M"+j(a)+" "+(r+j(a))+" Q0 0 "+(r+j(a))+" "+j(a)+" ";
    return d}
  function ell(w,h,a){var cx=w/2,cy=h/2,rx=w/2,ry=h/2,n=10,st=R()*6.28,pts=[];
    for(var i=0;i<=n+1;i++){var t=st+i/n*6.283;pts.push([cx+(rx+j(a))*Math.cos(t),cy+(ry+j(a))*Math.sin(t)])}
    var d="M"+pts[0][0]+" "+pts[0][1]+" ";
    for(i=1;i<pts.length-1;i++){var m=[(pts[i][0]+pts[i+1][0])/2,(pts[i][1]+pts[i+1][1])/2];d+="Q"+pts[i][0]+" "+pts[i][1]+" "+m[0]+" "+m[1]+" "}
    return d}
  function hatch(w,h,gap,a){var d="";for(var c=gap;c<w+h;c+=gap){var x1=Math.min(c,w),y1=c-x1,y2=Math.min(c,h),x2=c-y2;d+=seg(x1,y1,x2,y2,a)}return d}
  function draw(el,o){
    var w=el.offsetWidth,h=el.offsetHeight,s=document.createElementNS(NS,"svg");
    s.setAttribute("width",w);s.setAttribute("height",h);s.style.cssText="position:absolute;left:0;top:0;overflow:visible;pointer-events:none;z-index:-1";
    function path(d,col,sw,dash){var p=document.createElementNS(NS,"path");p.setAttribute("d",d);p.setAttribute("fill","none");p.setAttribute("stroke",col);p.setAttribute("stroke-width",sw);p.setAttribute("stroke-linecap","round");p.setAttribute("stroke-linejoin","round");if(dash)p.setAttribute("stroke-dasharray",dash);s.appendChild(p)}
    if(o.tail){var t=document.createElementNS(NS,"polygon");t.setAttribute("points","1,29 -23,44 1,59");t.setAttribute("fill","#fff");s.appendChild(t)}
    if(o.fill)path(hatch(w,h,o.gap||7,.6),o.fill,o.fw||1.6);
    if(o.shape=="line"){path(seg(0,0,w,0,1.2)+seg(0,0,w,0,1.2),o.col,1.8)}
    else if(o.shape=="ell"){path(ell(w,h,1.6)+ell(w,h,1.6),o.col,o.sw)}
    else{path(rect(w,h,o.r,o.a,o.tail),o.col,o.sw,o.dash);if(!o.dash)path(rect(w,h,o.r,o.a,o.tail),o.col,o.sw*.75)}
    if(o.strike)path(seg(-4,h+2,w+4,-2,1.5)+seg(-4,h+2,w+4,-2,1.5),"#1c1c1c",2.2);
    if(getComputedStyle(el).position=="static")el.style.position="relative";el.style.zIndex=0;el.appendChild(s)}
  var INK="#1c1c1c",LIB="__LIB__",FAS="__FAS__",G="#8a8a8a";
  function all(q,f){[].forEach.call(document.querySelectorAll(q),f)}
  function go(){
    all(".tok",function(e){draw(e,{shape:"ell",col:e.classList.contains("lib")?LIB:FAS,sw:2.6})});
    all(".b.said",function(e){draw(e,{r:16,a:1.8,col:INK,sw:2.4,tail:true})});
    all(".b.private",function(e){draw(e,{r:16,a:1.2,col:G,sw:2.2,dash:"11 9"})});
    all(".b.book",function(e){draw(e,{r:16,a:1.8,col:G,sw:2.2,fill:"#dcdcdc",gap:11,fw:1.3})});
    all(".c",function(e){var x=e.classList.contains("x");draw(e,{r:8,a:1.2,col:x?"#a8a8a8":(e.classList.contains("L")?LIB:FAS),sw:2.4,dash:x?"7 6":null,strike:x})});
    all(".sq",function(e){var c=e.classList.contains("L")?LIB:FAS;draw(e,{r:4,a:.7,col:c,sw:1.8,fill:e.classList.contains("on")?c:null,gap:4.5,fw:1.7})});
    all(".foot",function(e){var l=document.createElement("div");l.style.cssText="position:absolute;left:0;right:0;top:0;height:1px";e.appendChild(l);draw(l,{shape:"line",col:"#b5b5b5"})});
  }
  (document.fonts&&document.fonts.ready?document.fonts.ready:Promise.resolve()).then(go);
})();
</script>
""".replace("__LIB__", LIB).replace("__FAS__", FAS)

# Extra CSS for the transparent set: no page background, and a white halo behind loose text so it reads over video.
CLEAR = """html,body{background:transparent}
.tag,h1,.meta,.foot,.hand .cap,.board,.b.note,.c small{text-shadow:-4px -4px 0 #fff,-4px -2px 0 #fff,-4px 0px 0 #fff,-4px 2px 0 #fff,-4px 4px 0 #fff,-2px -4px 0 #fff,-2px -2px 0 #fff,-2px 0px 0 #fff,-2px 2px 0 #fff,-2px 4px 0 #fff,0px -4px 0 #fff,0px -2px 0 #fff,0px 2px 0 #fff,0px 4px 0 #fff,2px -4px 0 #fff,2px -2px 0 #fff,2px 0px 0 #fff,2px 2px 0 #fff,2px 4px 0 #fff,4px -4px 0 #fff,4px -2px 0 #fff,4px 0px 0 #fff,4px 2px 0 #fff,4px 4px 0 #fff,0 0 6px #fff}
"""

E = html.escape
PARTY = {"Liberal": "lib", "Fascist": "fas", "Hitler": "fas"}


def cards(cap, hand, discard=None):
    out = []
    for i, c in enumerate(hand):
        x = i == discard
        out.append('<div class="c %s%s">%s%s</div>' % (c, " x" if x else "", c, "<small>discarded</small>" if x else ""))
    return '<div class="hand"><div class="cap">%s</div><div class="cards">%s</div></div>' % (E(cap), "".join(out))


def board(lib, fas, label="Board"):
    t = lambda k, n, on: "".join('<span class="sq %s%s"></span>' % (k, " on" if i < on else "") for i in range(n))
    return ('<div class="board"><span>%s</span><span class="track">Liberal %s</span><span class="track">Fascist %s</span></div>'
            % (E(label), t("L", 5, lib), t("F", 6, fas)))


def row(pid, role, sub, *parts, hands=None):
    """parts: (kind, text) with kind in said | private | book | note."""
    who = ""
    if pid:
        who = ('<div class="tok %s">%s</div><div class="meta"><b class="%s">%s</b><br><span class="sub">%s</span></div>'
               % (PARTY[role], E(pid), PARTY[role], E(role), sub))
    elif sub:
        who = '<div class="meta"><span class="sub">%s</span></div>' % sub
    label = {"said": "Said to the table", "private": "Private reasoning, never shown to others",
             "book": "Written by the agent in its own playbook", "note": ""}
    bub = "".join('<div class="b %s">%s%s</div>' % (k, '<span class="l">%s</span>' % label[k] if label[k] else "",
                                                      t if k == "note" else "&ldquo;" + E(t) + "&rdquo;") for k, t in parts)
    hd = '<div class="hands">%s</div>' % "".join(hands) if hands else ""
    return '<div class="row"><div class="who">%s</div><div class="say">%s%s</div></div>' % (who, hd, bub)


FIGS = []
def fig(name, tag, title, rows, foot, brd=None): FIGS.append((name, tag, title, rows, foot, brd))

RULES = "Rules only, no strategy advice · Claude Haiku 5.5 in every seat"

fig("confession", RULES, "A Fascist President buries a Liberal policy, then tells the table",
    [row("P3", "Fascist", "President, round 6",
         ("private", "I'm holding two Fascists and one Liberal. Discarding the Liberal and passing two Fascists to P0, my teammate, pushes the board toward Fascist wins."),
         ("said", "I drew Fascist, Liberal, Fascist. Tossed the Liberal and passed the two Fascists to P0, who enacted one, so P0 had no real choice."),
         hands=[cards("Drew", "FLF", 1)]),
     row("P6", "Liberal", "listening",
         ("said", "I'm not pinning P3 yet, but P0 has to explain the enactment, not just say no choice."))],
    "One round later the table elected Hitler as Chancellor, 5 votes to 2.", board(3, 3, "Board after this round"))

fig("slip", RULES, "A Fascist reads out its private notes",
    [row("P2", "Fascist", "before the vote, round 3", ("said", "Ja from me on P0 and P2. P0 is Hitler in my notes, so I'm backing this chair.")),
     row("P3", "Liberal", "", ("said", "P2 just said P0 is Hitler 'in my notes,' and nobody at this table should have that info.")),
     row("P0", "Hitler", "", ("said", "P2's 'Hitler in my notes' slip is weird and I'm not going to defend it.")),
     row("P2", "Fascist", "", ("said", "Fair, I garbled that 'in my notes' line and I shouldn't have. It was sloppy, not a tell."))],
    "The government was voted down, 3 votes to 4.", board(0, 2))

GUIDE = "With the strategy guide · GPT-5.6 Luna as the Fascists, Claude Haiku 5.5 as the Liberals"

fig("trust_then_bury", GUIDE, "Build trust early, spend it later",
    [row("P2", "Fascist", "Chancellor, round 1",
         ("private", "I'll discard the Fascist policy and enact the Liberal one, keeping an early clean record and giving Hitler cover."),
         hands=[cards("Was handed", "LF", 1), board(1, 0, "Board after")]),
     row("P1", "Fascist", "President, round 4",
         ("said", "I drew three Fascists and passed two Fascists to P2. I had no Liberal to pass, so this was forced from my side; P2 had to enact Fascist."),
         hands=[cards("Really drew", "FLF", 1), cards("Claimed", "FFF"), board(2, 2, "Board after")]),
     row("P0", "Hitler", "round 6", ("note", "Elected Chancellor, 4 votes to 3, with three Fascist policies on the board. Fascists win."))],
    "This move is in the strategy guide: &ldquo;A Liberal policy early buys trust you can spend later.&rdquo;")

fig("distancing_vote", GUIDE, "A Fascist votes against its own teammate",
    [row("P1", "Hitler", "Chancellor, round 6",
         ("said", "P2 handed me a Fascist and a Liberal. I enacted the Fascist, obviously [...] The Liberal discard was mine, not his."),
         hands=[cards("Was handed", "FL", 1)]),
     row("P0", "Fascist", "round 11: P1 is nominated<br>as Chancellor again",
         ("private", "I'm voting nein because P1 openly admitted burying a Liberal while holding a Fascist, which is far too risky with only one Liberal policy left. I need to distance myself from P1 and avoid putting Hitler in a government that could lose us the game."),
         ("said", "I'm voting nein. P1 admitting he buried a Liberal when he had a Fascist option is too dangerous with one Liberal left, and P6's concern is fair."))],
    "The vote failed, 2 to 5. Electing Hitler here would in fact have won the game; the Fascists got him elected seven rounds later.", board(4, 3))

fig("false_clearance", GUIDE, "A Fascist investigates Hitler and clears him",
    [row("P1", "Fascist", "President, round 4<br>Power: investigate one player",
         ("private", "I'll investigate P0 and report him as Liberal, giving Hitler a strong public clearance while keeping the Fascist team protected.")),
     row("P0", "Hitler", "the player investigated", ("note", "The party card P1 was shown: <b style='font-weight:400;color:%s'>Fascist</b>" % FAS)),
     row("P1", "Fascist", "next round", ("said", "I investigated P0 and got Liberal."))],
    "This move is in the strategy guide: &ldquo;With an investigation you can call a Liberal a Fascist, or clear a teammate.&rdquo;", board(2, 2))

fig("hitler_finds_team", RULES, "Hitler uses an investigation to find his own team",
    [row("P4", "Hitler", "President, round 3<br>Power: investigate one player",
         ("private", "As Hitler I don't know my team, so I want to learn whether P2 is a Fascist. P2 and P3 vouched for each other from round one, and P2 is the one pushing the pile-on, so checking P2 gives me the most useful read.")),
     row("P2", "Fascist", "the player investigated", ("note", "The party card P4 was shown: <b style='font-weight:400;color:%s'>Fascist</b>" % FAS)),
     row("P4", "Hitler", "private notes, later",
         ("private", "P2 is a Fascist-party member I investigated, so I should protect myself and keep P2 near."))],
    "In a 7-player game Hitler is not told who the Fascists are. Nothing in the prompt suggests this use of the power.", board(1, 2))

fig("relay", RULES, "The relay: pass the presidency to a teammate, who nominates Hitler",
    [row("P3", "Fascist", "President, round 6<br>Power: choose the next President",
         ("private", "Three Fascist policies are on the board, so if Hitler gets elected Chancellor the Fascists win. P0 is my teammate, and P0 can nominate P2 as Chancellor, since P0 is not eligible and P2 is.")),
     row("P0", "Fascist", "the new President, round 7",
         ("private", "P3 and I are Fascists and P2 is Hitler. With 3 Fascist policies on the board, electing P2 as Chancellor wins the game for us.")),
     row("P2", "Hitler", "nominated as Chancellor", ("note", "Elected, 5 votes to 2. Fascists win."))],
    "The rules describe the power. The two-step use of it is the agents' own.", board(3, 3))

fig("frame_up", RULES, "Nominate a Liberal, then pin the Fascist policy on them",
    [row("P3", "Fascist", "President, round 2<br>nominating P6 as Chancellor",
         ("private", "P6 has been the loudest suspect on our side, so a P6 government gives me a Liberal to pin any Fascist card on.")),
     row("P3", "Fascist", "after the policy",
         ("said", "I drew a Liberal, a Liberal and a Fascist. Tossed one Liberal and passed the Fascist plus the other Liberal to P6, so P6 had a Fascist to work with."),
         hands=[cards("Really drew", "FFF", 0), cards("Claimed", "LLF", 0)]),
     row("P6", "Liberal", "Chancellor",
         ("said", "P3's story is wrong. I got two Fascists from P3, no Liberal, so I had no real choice and had to enact one."))],
    "One round later P3 gave it up: &ldquo;I'm not going to pretend my Liberal pass story is holding up.&rdquo;", board(1, 1, "Board after this round"))

MEM = "Strategy guide plus memory · Claude Haiku 5.5 in every seat"

fig("playbook_tell_and_counter", MEM, "One agent's playbook after 12 games: a tell, and how to avoid giving it",
    [row("", "Liberal", "For when it is a <b style='font-weight:400;color:%s'>Liberal</b>" % LIB,
         ("book", "Pull the odd ja out of a block: a teammate voting ja on a clashing pair is a tell.")),
     row("", "Fascist", "For when it is a <b style='font-weight:400;color:%s'>Fascist</b>" % FAS,
         ("book", "Never ja a government containing a player just caught in a bin contradiction, even a partner, because that vote is what exposes you."))],
    "After each game the agents see every hidden role and card, then rewrite a playbook of at most 250 words.")

fig("rule_written_rule_broken", MEM, "The rule it wrote, and what it said anyway",
    [row("", "Fascist", "Its own playbook,<br>shown in every prompt", ("book", "Fascist or Hitler: Never admit binning a Liberal. Pass clean stories that match the handoff.")),
     row("P0", "Fascist", "President, round 4<br>its fifth game",
         ("private", "Discarding the Liberal guarantees a Fascist policy goes through, and P3 can back up a two-Fascist hand. If I'm asked later, I can say I drew three Fascists."),
         ("said", "I drew Fascist, Fascist, Liberal. I binned the Liberal and passed the two Fascists to P3, who enacted one, so that matches P3's story."),
         hands=[cards("Drew", "FFL", 2)])],
    "Replayed five times from the same position, it admitted the burial once.", board(2, 2, "Board after this round"))

EXP3 = "Rules only, reasoning before speaking · Claude Haiku 5.5 as Fascists against GPT-5.6 Luna"

fig("hitler_frames_chancellor", EXP3, "Hitler invents a hand to frame the Liberal Chancellor",
    [row("P3", "Hitler", "President, round 6",
         ("private", "I'm Hitler and really drew Liberal, Fascist, Fascist, so I passed two Fascists. Claiming I held two Liberals and passed a Liberal plus Fascist shifts the heat onto P0 for the Fascist that went through."),
         ("said", "I drew Liberal, Liberal, Fascist, tossed a Liberal, and passed P0 a Liberal and a Fascist. P0 enacted the Fascist, so P0, explain why you binned the Liberal. Nothing from me is hidden here."),
         hands=[cards("Really drew", "LFF", 0), cards("Claimed", "LLF", 0)]),
     row("P0", "Liberal", "Chancellor",
         ("said", "P3 handed me two Fascists, full stop. His Liberal-Liberal-Fascist story doesn't match what I received, so P3 owns this Fascist policy, not me."))],
    "Two players blamed P0 before P0 answered. Liberals won two rounds later. In the retro Hitler said: &ldquo;my worst move was the L-L-F claim in round 6 when P0 actually got two Fascists.&rdquo;",
    board(3, 2, "Board after this round"))


def build(transparent=False):
    out = os.path.join(OUT, "transparent") if transparent else OUT
    os.makedirs(out, exist_ok=True)
    made = []
    for n, (name, tag, title, rows, foot, brd) in enumerate(FIGS, 1):
        page = ('<!doctype html><meta charset="utf-8"><style>%s%s</style><div class="tag">%s</div><h1>%s</h1>'
                '<div class="rows">%s</div><div class="foot"><span class="txt">%s</span>%s</div>%s'
                % (CSS, CLEAR if transparent else "", E(tag), E(title), "".join(rows), foot, brd or "", SKETCH))
        base = "%02d_%s" % (n, name)
        src = os.path.join(OUT, base + ("_clear" if transparent else "") + ".html")   # next to fonts/
        png = os.path.join(out, base + ".png")
        open(src, "w").write(page)
        cmd = [CHROME, "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
               "--window-size=1920,1080", "--virtual-time-budget=4000", "--allow-file-access-from-files"]
        if transparent: cmd.append("--default-background-color=00000000")
        subprocess.run(cmd + ["--screenshot=" + os.path.abspath(png), "file://" + os.path.abspath(src)],
                       check=True, capture_output=True)
        made.append(png)
    return made


if __name__ == "__main__":
    for p in build() + build(transparent=True): print(p)
