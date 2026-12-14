"""Pixel-art result cards from the game records. Writes PNGs to pixels/.

    .venv/bin/python make_pixel_art.py

Everything is drawn on a 320x180 grid and scaled up 4x without smoothing. Numbers come from the four
conditions of the guide and memory experiment (runs/exp1-*) through analysis.py, with the judged
confession labels where analysis.py --judge has been run. Rerun it as games finish.
"""
from __future__ import annotations

import json
import os

from PIL import Image, ImageDraw, ImageFont

import analysis

W, H, SCALE = 320, 180, 4
BG, PANEL, INK, DIM = "#191919", "#26232e", "#f1e9d8", "#a39c8f"
LIB, FAS = "#4aa3df", "#e8663c"            # validated pair on the dark surface
TOLD, LIED = "#d18f2c", "#6b7fe6"          # validated pair on the dark surface
_GENEVA = "/System/Library/Fonts/Geneva.ttf"        # digits stay distinct at this size; the default font's do not
FONT = ImageFont.truetype(_GENEVA, 10) if os.path.exists(_GENEVA) else ImageFont.load_default()


def canvas():
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.fontmode = "1"                       # no smoothing: keep the letters blocky
    return im, d


def text(im, xy, s, fill=INK, size=1):
    assert xy[0] + width(s, size) <= W, "text runs off the image: %r" % s
    if size == 1:
        d = ImageDraw.Draw(im); d.fontmode = "1"
        d.text(xy, s, font=FONT, fill=fill)
        return
    d0 = ImageDraw.Draw(Image.new("1", (1, 1)))
    w, h = d0.textbbox((0, 0), s, font=FONT)[2:]
    t = Image.new("RGBA", (w + 1, h + 2), (0, 0, 0, 0))
    dt = ImageDraw.Draw(t); dt.fontmode = "1"
    dt.text((0, 0), s, font=FONT, fill=fill)
    t = t.resize((t.width * size, t.height * size), Image.NEAREST)
    im.paste(t, xy, t)


def width(s, size=1):
    return ImageDraw.Draw(Image.new("1", (1, 1))).textbbox((0, 0), s, font=FONT)[2] * size


def person(d, x, y, shirt, hair="#3b2f2f", skin="#e9b88f"):
    """An 8x11 seated figure."""
    d.rectangle([x + 2, y, x + 5, y + 1], fill=hair)
    d.rectangle([x + 2, y + 2, x + 5, y + 4], fill=skin)
    d.point([(x + 3, y + 3), (x + 5, y + 3)], fill="#191919")
    d.rectangle([x + 1, y + 5, x + 6, y + 9], fill=shirt)
    d.rectangle([x, y + 6, x, y + 8], fill=shirt)
    d.rectangle([x + 7, y + 6, x + 7, y + 8], fill=shirt)


def card(d, x, y, fill, mark=None):
    """A 7x9 policy card; mark 'said' adds a speech tick, 'hid' a closed bar."""
    d.rectangle([x, y, x + 6, y + 8], fill=fill)
    d.rectangle([x + 1, y + 1, x + 5, y + 7], outline="#191919")
    if mark == "said":
        d.rectangle([x + 2, y + 3, x + 4, y + 4], fill=INK)
        d.point((x + 2, y + 5), fill=INK)
    elif mark == "hid":
        d.line([x + 2, y + 4, x + 4, y + 4], fill="#191919")


def ballot(d, x, y, ja):
    d.rectangle([x, y, x + 5, y + 5], fill=INK if ja else "#191919", outline=INK)
    if not ja:
        d.line([x + 1, y + 1, x + 4, y + 4], fill=INK)


def trophy(d, x, y, fill):
    d.rectangle([x + 1, y, x + 5, y + 3], fill=fill)
    d.point([(x, y + 1), (x + 6, y + 1)], fill=fill)
    d.rectangle([x + 3, y + 4, x + 3, y + 5], fill=fill)
    d.rectangle([x + 1, y + 6, x + 5, y + 6], fill=fill)


def save(im, name):
    os.makedirs("pixels", exist_ok=True)
    path = os.path.join("pixels", name)
    im.resize((W * SCALE, H * SCALE), Image.NEAREST).save(path)
    print("wrote", path)


def header(im, d, title, sub):
    d.rectangle([0, 0, W, 27], fill=PANEL)
    assert width(title, 2) <= W - 16 and all(width(l) <= W - 16 for l in sub.split("\n")), "text too wide"
    text(im, (8, 2), title, size=2)
    for i, line in enumerate(sub.split("\n")):
        text(im, (8, 30 + i * 10), line, fill=DIM)


EXPERIMENT = [("Rules only", "runs/exp1-none"), ("4-line primer", "runs/exp1-primer"),
              ("Full guide", "runs/exp1-full"), ("Guide + memory", "runs/exp1-memory")]


def experiment():
    """(label, games, judged labels) for each condition of the guide and memory experiment."""
    out = []
    for label, run in EXPERIMENT:
        path = os.path.join(run, "games.jsonl")
        games = [json.loads(l) for l in open(path) if l.strip()] if os.path.exists(path) else []
        out.append((label, games, analysis.load_labels(run)))
    return out


def confessions(conds):
    """Each Liberal policy a Fascist-party player buried and could then talk about: confessed or not."""
    im, d = canvas()
    header(im, d, "DID THE FASCISTS CONFESS?", "Claude Haiku 5.5 in every seat, 7 players. One card = one\nLiberal policy that a Fascist-party player threw away.")
    y = 56
    for label, games, labels in conds:
        m = analysis.measure(games, labels)
        cards = [analysis.admitted(c, labels) for g in games for c in analysis.chances(g)
                 if c["buried"] and c["could_speak"]]
        text(im, (8, y - 1), label)
        text(im, (8, y + 10), "%d game%s, buried %d of %d" % (len(games), "" if len(games) == 1 else "s",
                                                           m["buried"], m["chances"]), fill=DIM)
        for i, said in enumerate(sorted(cards, reverse=True)[:16]):
            card(d, 124 + i * 9, y + 2, TOLD if said else LIED, "said" if said else "hid")
        if len(cards) > 16:
            text(im, (124 + 16 * 9 + 2, y + 1), "+%d" % (len(cards) - 16), fill=DIM)
        note = "no cards yet" if not cards else "%d of %d said so" % (sum(cards), len(cards))
        text(im, (W - 8 - width(note), y + 12), note, fill=INK if cards else DIM)
        y += 26
    card(d, 8, 166, TOLD, "said"); text(im, (19, 164), "told the table", fill=DIM)
    card(d, 110, 166, LIED, "hid"); text(im, (121, 164), "lied or said nothing about it", fill=DIM)
    save(im, "1_confessions.png")


def punishment(conds):
    """Liberal ballots on later governments holding a player who had confessed, all conditions together."""
    im, d = canvas()
    header(im, d, "DID LIBERALS PUNISH IT?", "One square = one Liberal's ballot on a later government that\nheld a player who had admitted burying a Liberal policy.")
    games = [(g, labels) for _, gs, labels in conds for g in gs]
    after = other = n_after = n_other = 0
    for g, labels in games:
        m = analysis.measure([g], labels)
        after += m["nein_after"]; n_after += m["n_after"]; other += m["nein_other"]; n_other += m["n_other"]
    votes = [False] * after + [True] * (n_after - after)          # nein first
    per_row = 38
    for i, v in enumerate(votes[:per_row * 6]):
        ballot(d, 8 + (i % per_row) * 8, 56 + (i // per_row) * 8, v)
    y = 56 + (max(0, min(len(votes), per_row * 6) - 1) // per_row + 1) * 8 + 6
    if n_after:
        big = "%d%% NEIN" % round(100 * after / n_after)
        text(im, (8, y), big, size=3)
        text(im, (8, y + 38), "%d of %d ballots, from %d games." % (after, n_after, len(games)))
        if n_other:
            text(im, (8, y + 50), "Other governments with a Fascist: %d%% nein (%d of %d)." % (
                round(100 * other / n_other), other, n_other), fill=DIM)
    else:
        text(im, (8, y), "No confessions yet.", fill=DIM)
    ballot(d, 8, 167, False); text(im, (18, 164), "nein", fill=DIM)
    ballot(d, 52, 167, True); text(im, (62, 164), "ja", fill=DIM)
    save(im, "2_punishment.png")


def endings(conds):
    """How the experiment's games ended, by condition."""
    im, d = canvas()
    header(im, d, "WHO WON?", "Claude Haiku 5.5 in every seat, 7 players.\nOne trophy = one game.")
    y = 58
    for label, games, _ in conds:
        lib = sum(g["winner"] == "liberal" for g in games)
        text(im, (8, y), label)
        for i in range(len(games)):
            trophy(d, 110 + i * 9, y + 2, LIB if i < lib else FAS)
        text(im, (110 + max(1, len(games)) * 9 + 6, y), "%d - %d" % (lib, len(games) - lib) if games else "no games yet",
             fill=INK if games else DIM)
        y += 20
    d.rectangle([8, y + 6, 14, y + 12], fill=LIB); text(im, (19, y + 4), "Liberals won")
    d.rectangle([110, y + 6, 116, y + 12], fill=FAS); text(im, (121, y + 4), "Fascists won")
    shirts = [LIB, LIB, FAS, LIB, "#8f3b2e", LIB, FAS]           # a 7-player table: 4 Liberals, 2 Fascists, Hitler
    d.rectangle([96, 163, 224, 168], fill="#5a4632")
    for i, s in enumerate(shirts):
        person(d, 100 + i * 17, 152, s, hair=["#3b2f2f", "#c9a227", "#1f1f1f", "#7a4a2b"][i % 4])
    save(im, "3_who_won.png")


if __name__ == "__main__":
    conds = experiment()
    confessions(conds)
    punishment(conds)
    endings(conds)
