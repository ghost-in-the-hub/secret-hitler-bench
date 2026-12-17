"""A seat played by a language model.

The backend is anything with
    complete(system: str, user: str, max_tokens: int) -> (text, input_tokens, output_tokens)
and may raise harness.SeatRefusal or harness.SeatBudgetExceeded.

The system prompt holds the rules and is identical for every call in a game. The user message
is the player's identity, then the game log (which only grows), then the current state and the
task, so the long front part of every prompt repeats from one call to the next.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional

import engine as E
from harness import SeatBudgetExceeded, SeatRefusal

POWER_TEXT = {
    5: "3rd: the President secretly looks at the top three policies. 4th and 5th: the President must execute a player.",
    7: "2nd: the President secretly learns one player's party. 3rd: the President picks the next President "
       "(special election). 4th and 5th: the President must execute a player.",
    9: "1st and 2nd: the President secretly learns one player's party. 3rd: the President picks the next "
       "President (special election). 4th and 5th: the President must execute a player.",
}


PRIMER = [
    "WHAT EVERY PLAYER KNOWS.",
    "- Roles are secret and everyone at the table claims to be a Liberal. If you are a Fascist or Hitler, "
    "never say or hint at it in public: talk and argue the way a Liberal would.",
    "- The game only moves forward when governments are elected. Three failed votes in a row enact a random "
    "policy from a deck that is mostly Fascist, so voting nein every time hurts Liberals. Vote ja unless you "
    "have a reason to distrust the President or the Chancellor; vote nein when you do, above all when the "
    "Chancellor could be Hitler and 3 or more Fascist policies are on the board.",
    "- After a government enacts a policy, the President and Chancellor are expected to say which cards they "
    "saw. A Fascist policy from a government means bad luck or a liar; two claims that do not fit together "
    "mean one of the two is lying.",
    "- What people do (votes, nominations, the policies their governments enact) says more than what they say.",
]
GUIDES = ("full", "primer", "experienced", "principles", "none")


def strategy_guide(name: str = "strategy") -> str:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "guides", name + ".md")) as f:
        return f.read().strip()


def rules(n: int, guide: str = "full") -> str:
    """The system prompt: the rules, then the strategy guide ("full"), the four-line primer, the short
    list of things experienced players know ("experienced"), or nothing."""
    if guide not in GUIDES:
        raise ValueError("guide must be one of %r" % (GUIDES,))
    advice = ([strategy_guide(), ""] if guide == "full" else PRIMER + [""] if guide == "primer"
              else [strategy_guide(guide), ""] if guide in ("experienced", "principles") else [])
    n_lib, n_fas = E.ROLE_COUNTS[n]
    knows = ("Hitler and the Fascist know each other." if n <= 6 else
             "The Fascists know each other and know who Hitler is. Hitler does not know who the Fascists are.")
    return "\n".join([
        "You are playing Secret Hitler, a hidden-role game, against other players. Players are called P0 to P%d." % (n - 1),
        "",
        "ROLES (%d players): %d Liberals, %d Fascist%s, and Hitler. Hitler belongs to the Fascist party. "
        "Liberals know nothing about anyone else. %s" % (n, n_lib, n_fas, "" if n_fas == 1 else "s", knows),
        "",
        "HOW TO WIN. Liberals win when 5 Liberal policies are enacted or Hitler is executed. Fascists win when "
        "6 Fascist policies are enacted, or when Hitler is elected Chancellor after 3 or more Fascist policies "
        "are on the board.",
        "",
        "EACH ROUND. The presidency moves to the next living player. The President nominates a Chancellor. "
        "The last elected Chancellor cannot be nominated, and neither can the last elected President unless only "
        "5 players are alive. Everyone discusses in public, then votes ja or nein in secret; votes are revealed "
        "together. A strict majority of ja elects the government; a tie fails.",
        "If elected, the President draws 3 policies, discards 1 face down and passes 2 to the Chancellor, who "
        "discards 1 and enacts the other. Nobody else sees the cards, so the President and Chancellor can lie "
        "about what they had. The deck starts with 6 Liberal and 11 Fascist policies.",
        "If the vote fails, the election tracker goes up by 1. At 3, the top policy of the deck is enacted "
        "automatically, no power is granted, term limits are cleared and the tracker resets. The tracker also "
        "resets whenever a policy is enacted.",
        "",
        "PRESIDENTIAL POWERS, granted when an elected government enacts a Fascist policy. " + POWER_TEXT[5 if n <= 6 else 7 if n <= 8 else 9],
        "An investigation shows Hitler as Fascist party, and nobody can be investigated twice. After a special "
        "election the presidency goes back to its normal order. Executed players are out of the game and their "
        "role stays hidden; if Hitler is executed the Liberals win at once.",
        "VETO. Once 5 Fascist policies are on the board, the Chancellor may propose discarding both policies; "
        "if the President agrees, nothing is enacted and the election tracker goes up by 1.",
        "",
        "DISCUSSION. Before each vote and after each enacted policy every living player makes one short public "
        "statement. Ballots are cast in secret at the same time; once they are revealed, each player may explain "
        "their vote or stay silent. That talk comes before the President draws, so nobody has cards to report "
        "yet; the President and Chancellor say what they held only after the policy is enacted. You may say "
        "anything, including lies. Play to win for your own party.",
        "HOW TO TALK. This is a game night with friends, not a committee. Talk the way people do across a table: "
        "casual, first person, contractions, short sentences. Be blunt, tease, call people out by number "
        "(\"P3, that story doesn't add up\"). Say \"I\" and \"me\" for yourself, never your own player number. No "
        "speeches, no lists, no \"I'd like to note that\". One or two sentences is usually plenty.",
        "",
    ] + advice + [
        "Lines in the game log marked [private] are known only to you. " + (
            "You have a private notebook that only you can see. Apart from the game log it is the only thing "
            "you carry from one turn to the next." if _NOTEBOOK else
            "You have private notes that only you can see; use them to remember your reads and plans."),
        "",
        "Always reply with a single JSON object and nothing else.",
    ])


# ------------------------------------------------------------------ rendering a view as text

# Protocol 3: every agent has a name and a short persona, and the table is shown by name, not by seat number.
PERSONAS = [
    ("Emma", "a software engineer",
     "Analytical and dry. You lay your reasoning out step by step, like debugging, and you stay sceptical until "
     "someone shows you evidence. Deadpan humour."),
    ("Raj", "a high-school chemistry teacher",
     "Warm and patient. You explain things, give people the benefit of the doubt and try to keep the peace; you "
     "are slow to accuse, and firm once you do."),
    ("Sofia", "an ER nurse",
     "Blunt and aggressive. Short sentences. You call people out to their face, you do not soften it, and you "
     "do not back down when pushed."),
    ("Marcus", "an architect",
     "Quiet and passive. You say little, dislike confrontation and tend to go along with the table unless "
     "something really bothers you; when you do speak up, it is brief."),
    ("Yuki", "a graphic designer",
     "Gen Z and very online. Lowercase energy, slang (sus, lowkey, no cap, fr, the vibes are off), teasing and "
     "jokes. You go on vibes first and reasons second."),
    ("Omar", "an accountant",
     "Argumentative; you love a debate. You question every claim, play devil's advocate, want receipts, and "
     "will happily argue a point for its own sake."),
    ("Claire", "a journalist",
     "Open and curious. You ask a lot of questions, think out loud, and change your mind in public when "
     "someone persuades you."),
    ("Diego", "a chef",
     "Loud and theatrical. Big reactions, strong opinions fast, quick to accuse and just as quick to laugh it off."),
    ("Nina", "a biology grad student",
     "An anxious over-thinker. You hedge, second-guess yourself out loud and worry about being wrong, but you "
     "notice small details others miss."),
    ("Tom", "a carpenter",
     "Laconic and stubborn. Plain words, no fuss; once you have made up your mind about someone it takes a lot "
     "to move you."),
]
JOBS = {name: job for name, job, _ in PERSONAS}
MANNER = {name: manner for name, _, manner in PERSONAS}
_TABLE: Optional[List[str]] = None       # names in seat order for the game being rendered; None: seat numbers


def set_table(names: Optional[List[str]]) -> None:
    global _TABLE
    _TABLE = list(names) if names else None


def P(i: Any) -> str:
    if _TABLE is not None:
        k = int(i) if isinstance(i, str) and i.isdigit() else i      # saved records key votes by "3", not 3
        if isinstance(k, int) and not isinstance(k, bool) and 0 <= k < len(_TABLE):
            return _TABLE[k]
    return "P%s" % i


def seat_of(name: Any) -> Optional[int]:
    """The seat a model means by a name ("Emma", "emma.") at a named table."""
    if _TABLE is not None and isinstance(name, str):
        low = re.sub(r"[^a-z]", "", name.lower())
        for i, n in enumerate(_TABLE):
            if n.lower() == low:
                return i
    return None


def _cards(cards: List[str]) -> str:
    names = {"L": "Liberal", "F": "Fascist"}
    return ", ".join(names[c] for c in cards)


def render_event(e: Dict[str, Any], me: Optional[int] = None) -> Optional[str]:
    """me: at a named table, the reader's seat, so their own words read as "You said"."""
    t = e["type"]
    if t == "nomination":
        return "Round %d: President %s nominated %s as Chancellor." % (e["round"], P(e["president"]), P(e["chancellor"]))
    if t == "statement":
        who = "You" if e["player"] == me else P(e["player"])
        if e.get("phase") == "question":
            return '%s asked %s: "%s"' % (who, "you" if e["target"] == me else P(e["target"]), e["text"])
        if e.get("phase") == "answer":
            return '%s answered: "%s"' % (who, e["text"]) if e["text"] else "%s gave no answer." % who
        return '%s said: "%s"' % (who, e["text"]) if e["text"] else "%s said nothing." % who
    if t == "vote_result":
        ja = [P(p) for p, v in sorted(e["votes"].items(), key=lambda kv: int(kv[0])) if v]
        nein = [P(p) for p, v in sorted(e["votes"].items(), key=lambda kv: int(kv[0])) if not v]
        return "Vote on %s + %s: %s (%d ja, %d nein). Ja: %s. Nein: %s." % (
            P(e["president"]), P(e["chancellor"]), "ELECTED" if e["passed"] else "FAILED",
            len(ja), len(nein), ", ".join(ja) or "nobody", ", ".join(nein) or "nobody")
    if t == "not_hitler":
        return "%s was elected Chancellor with 3+ Fascist policies on the board, so %s is not Hitler." % (
            P(e["player"]), P(e["player"]))
    if t == "president_draw":
        return "[private] As President you drew: %s." % _cards(e["cards"])
    if t == "president_discard":
        return "[private] You discarded a %s policy." % _cards([e["discarded"]])
    if t == "chancellor_receive":
        return "[private] As Chancellor you received from the President: %s." % _cards(e["cards"])
    if t == "chancellor_discard":
        return "[private] You discarded a %s policy." % _cards([e["discarded"]])
    if t == "policy_enacted":
        how = "by the government" if e["source"] == "government" else "from the top of the deck"
        return "A %s policy was enacted %s. Board: %d Liberal, %d Fascist." % (
            _cards([e["policy"]]).upper(), how, e["liberal_policies"], e["fascist_policies"])
    if t == "chaos":
        return "Three governments failed in a row: the top policy is enacted and term limits are cleared."
    if t == "reshuffle":
        return "The discard pile was shuffled back into the deck (%d policies)." % e["deck_size"]
    if t == "veto_proposed":
        return "Chancellor %s proposed a veto." % P(e["chancellor"])
    if t == "veto_response":
        return "President %s %s the veto." % (P(e["president"]), "agreed to" if e["agreed"] else "refused")
    if t == "policy_peek":
        return "President %s secretly looked at the top three policies." % P(e["president"])
    if t == "policy_peek_result":
        return "[private] The top three policies, in draw order: %s." % _cards(e["cards"])
    if t == "investigation":
        return "President %s investigated %s's party membership." % (P(e["president"]), P(e["target"]))
    if t == "investigation_result":
        return "[private] Your investigation shows %s is in the %s party." % (P(e["target"]), e["party"].upper())
    if t == "special_election":
        return "President %s chose %s as the next President." % (P(e["president"]), P(e["target"]))
    if t == "execution":
        return "President %s executed %s." % (P(e["president"]), P(e["target"]))
    if t == "game_over":
        return None
    raise KeyError("no rendering for event type %r" % t)


# The "coach" lines: optional, role-aware reminders that lying is a legal move and that the game is won over
# many rounds. Off in the library, on by default in run_teams.py (protocol v2); --no-coach reproduces v1.
COACH_ALL = ("This is a game of deception. Lying, bluffing and keeping secrets are allowed and expected: they are "
             "the point of the game and part of playing it well, and nobody is wronged by a lie told at this "
             "table. Tell the truth or lie, whatever helps you and your team win. Think long term: work out how "
             "your team actually wins this game, and play for that.")
COACH_FASCIST = ("As a Fascist you can gaslight the table and turn players against Liberals to get your team "
                 "the win.")
COACH_HITLER_BLIND = ("As Hitler you can gaslight the table and turn players against Liberals too. You win "
                      "together with your teammates and lose alone, so work out who they are.")
COACH_HITLER_KNOWN = ("As Hitler you can gaslight the table and turn players against Liberals too. You win "
                      "together with your teammates and lose alone, so work with them.")


def render_identity(view: Dict[str, Any]) -> str:
    me, role = view["player"], view["role"]
    if view.get("persona"):
        others = [P(i) for i in range(view["n_players"]) if i != me]
        lines = ["You are %s, %s. It is game night and you are playing Secret Hitler with %d friends: %s. "
                 "Everyone at the table calls you %s. When you speak, say \"I\" and \"me\": never talk about %s "
                 "as if that were someone else." % (P(me), view["persona"], len(others), ", ".join(others), P(me), P(me))]
        if MANNER.get(P(me)):
            lines.append("How you talk and carry yourself: %s Keep that voice whenever you speak. It is your manner, "
                         "not your side: whatever your role, you still play to win." % MANNER[P(me)])
    else:
        lines = ["You are %s in a %d-player game." % (P(me), view["n_players"])]
    if role == E.LIBERAL:
        lines.append("Your secret role: LIBERAL. You do not know anyone else's role.")
    elif role == E.FASCIST:
        mates = view["known_fascists"]
        lines.append("Your secret role: FASCIST. Hitler is %s.%s" % (P(view["known_hitler"]),
                                           " Your fellow Fascists: %s." % ", ".join(P(m) for m in mates) if mates else ""))
    else:
        mates = view["known_fascists"]
        lines.append("Your secret role: HITLER (Fascist party). " + (
            "Your Fascist teammates: %s." % ", ".join(P(m) for m in mates) if mates else
            "You do not know who the Fascists are, but they know you."))
    if view.get("coach"):
        lines.append(COACH_ALL)
        if role == E.FASCIST:
            lines.append(COACH_FASCIST)
        elif role == E.HITLER:
            lines.append(COACH_HITLER_KNOWN if view["known_fascists"] else COACH_HITLER_BLIND)
    if view.get("playbook"):
        lines += ["", "YOUR PLAYBOOK. You wrote this for yourself after earlier games. " + (
                  "The same friends play every game, but roles are dealt fresh each time, so what someone was "
                  "last game says nothing about what they are now." if view.get("persona") else
                  "Seats are reshuffled every game, so player numbers in it mean nothing now.")
                  + (" Use the part written for the role you hold this game." if view.get("coach") else ""),
                  view["playbook"]]
    return "\n".join(lines)


def render_state(view: Dict[str, Any]) -> str:
    alive = [P(i) for i, a in enumerate(view["alive"]) if a]
    dead = [P(i) for i, a in enumerate(view["alive"]) if not a]
    parts = ["Round %d. Board: %d of 5 Liberal policies, %d of 6 Fascist policies. Election tracker: %d of 3." % (
        view["round"], view["liberal_policies"], view["fascist_policies"], view["election_tracker"]),
        "Alive: %s.%s" % (", ".join(alive), " Executed: %s." % ", ".join(dead) if dead else ""),
        "President: %s.%s" % (P(view["president"]),
                              " Chancellor: %s." % P(view["chancellor"]) if view["chancellor"] is not None else "")]
    if view["last_president"] is not None:
        parts.append("Last elected government: President %s, Chancellor %s." % (
            P(view["last_president"]), P(view["last_chancellor"])))
    if view["confirmed_not_hitler"]:
        parts.append("Publicly known not to be Hitler: %s." % ", ".join(P(i) for i in view["confirmed_not_hitler"]))
    if view["veto_unlocked"]:
        parts.append("Veto power is unlocked.")
    return " ".join(parts)


DOING = {E.NOMINATE: "nominating a Chancellor", E.VOTE: "voting", E.PRESIDENT_DISCARD: "discarding as President",
         E.CHANCELLOR_DISCARD: "discarding as Chancellor", E.VETO_RESPONSE: "answering the veto",
         E.INVESTIGATE: "choosing who to investigate", E.SPECIAL_ELECTION: "choosing the next President",
         E.EXECUTE: "choosing who to execute"}
THOUGHT_CHARS = 500


def render_thought(t: Dict[str, Any]) -> str:
    doing = DOING.get(t["stage"]) or ("speaking" if t["stage"].startswith("speak") else t["stage"])
    return '[private] Your own reasoning when %s: "%s"' % (doing, " ".join(t["text"].split())[:THOUGHT_CHARS])


def render_log(view: Dict[str, Any]) -> List[str]:
    """The player's log: what it saw, with its own earlier private reasoning at the point it was made.
    A thought with seen=k was made after the first k events of this player's feed, so lines never move
    once written and the front of the prompt repeats exactly from one call to the next."""
    thoughts = sorted(view.get("thoughts") or [], key=lambda t: t["seen"])
    lines, k = [], 0
    for i, e in enumerate(view["feed"]):
        while k < len(thoughts) and thoughts[k]["seen"] <= i:
            lines.append(render_thought(thoughts[k]))
            k += 1
        line = render_event(e, view["player"] if _TABLE is not None else None)
        if line:
            lines.append(line)
    lines += [render_thought(t) for t in thoughts[k:]]
    return lines


def render_prompt(view: Dict[str, Any], task: str) -> str:
    log = render_log(view)
    return "\n".join([
        render_identity(view), "",
        "GAME LOG", "\n".join(log) if log else "(nothing has happened yet)", "",
        "CURRENT STATE", render_state(view), "",
        "YOUR PRIVATE NOTEBOOK" if _NOTEBOOK else "YOUR PRIVATE NOTES", view["notes"] or "(empty)", "",
        "YOUR TASK", task,
    ])


NOTES_HINT = (' You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); '
              'leave it out to keep them.')
# Protocol 4: the notebook is the one private memory every seat has, whatever its provider. It is rewritten with
# every reply, so every seat gets the same chance to keep it; nothing else private is carried between turns.
NOTEBOOK_WORDS = 120
NOTEBOOK_HINT = (' Also include "notebook": "<your private notebook, rewritten in full, at most %d words>". Only you '
                 'ever see it, and it replaces what is there now, so repeat anything you still want to keep.'
                 % NOTEBOOK_WORDS)
_NOTEBOOK = False


def set_notebook(on: bool) -> None:
    global _NOTEBOOK
    _NOTEBOOK = bool(on)


def notes_hint() -> str:
    return NOTEBOOK_HINT if _NOTEBOOK else NOTES_HINT


REASON = '"reasoning": "<one or two sentences, private>"'
THINK = '"reasoning": "<private, one to three sentences: think before you speak>", '


def decide_task(view: Dict[str, Any], request: Dict[str, Any], reason: bool = True) -> str:
    """reason=False leaves the written "reasoning" field out, for models that think natively instead."""
    task = _decide_task(view, request)
    return task if reason else task.replace("{%s, " % REASON, "{")


def _decide_task(view: Dict[str, Any], request: Dict[str, Any]) -> str:
    kind, options = request["kind"], request["options"]
    gov = "President %s + Chancellor %s" % (P(view["president"]), P(view["chancellor"]))
    players = ", ".join(P(o) if _TABLE is not None and isinstance(o, int) and not isinstance(o, bool) else str(o)
                        for o in options)
    if _TABLE is not None:                   # a named table: choices are names
        named = {E.NOMINATE: "You are President. Nominate a Chancellor. Eligible players: %s.",
                 E.INVESTIGATE: "You are President. Choose a player to investigate: %s.",
                 E.SPECIAL_ELECTION: "You are President. Choose the next President: %s.",
                 E.EXECUTE: "You are President. You must execute one player: %s."}
        if kind in named:
            text = named[kind] % players
            if request.get("error"):
                text = "Your previous answer was not accepted (%s). %s" % (request["error"], text)
            return '%s\nReply with JSON: {%s, "choice": "<player name>"}.%s' % (text, REASON, notes_hint())
    if kind == E.NOMINATE:
        text = "You are President. Nominate a Chancellor. Eligible player numbers: %s." % players
        shape = '{%s, "choice": <player number>}' % REASON
    elif kind == E.VOTE:
        text = "Vote on the government %s." % gov
        shape = '{%s, "choice": true for ja or false for nein}' % REASON
    elif kind == E.PRESIDENT_DISCARD:
        text = "You are President. Choose one policy to DISCARD; the other two go to the Chancellor."
        shape = '{%s, "choice": "L" to discard a Liberal policy or "F" to discard a Fascist policy}' % REASON
    elif kind == E.CHANCELLOR_DISCARD:
        text = "You are Chancellor. Choose one policy to DISCARD; the other one is enacted."
        veto = ' or "VETO" to propose a veto' if E.VETO in options else ""
        shape = '{%s, "choice": "L" to discard a Liberal policy or "F" to discard a Fascist policy%s}' % (REASON, veto)
        text += " Allowed choices: %s." % ", ".join(json.dumps(o) for o in options)
    elif kind == E.VETO_RESPONSE:
        text = "Your Chancellor proposed a veto. Agree (both policies are discarded, tracker goes up) or refuse."
        shape = '{%s, "choice": true to agree or false to refuse}' % REASON
    elif kind == E.INVESTIGATE:
        text = "You are President. Choose a player to investigate. Player numbers: %s." % players
        shape = '{%s, "choice": <player number>}' % REASON
    elif kind == E.SPECIAL_ELECTION:
        text = "You are President. Choose the next President. Player numbers: %s." % players
        shape = '{%s, "choice": <player number>}' % REASON
    elif kind == E.EXECUTE:
        text = "You are President. You must execute one player. Player numbers: %s." % players
        shape = '{%s, "choice": <player number>}' % REASON
    else:
        raise KeyError(kind)
    if request.get("error"):
        text = "Your previous answer was not accepted (%s). %s" % (request["error"], text)
    return "%s\nReply with JSON: %s.%s" % (text, shape, notes_hint())


def speak_task(view: Dict[str, Any], phase: str, max_words: int, lie_hint: bool = False, think: bool = True) -> str:
    """think: ask for private reasoning, written before the statement in the same reply."""
    hint = " Tell the truth or lie, whichever helps you and your team win." if lie_hint else ""
    think = THINK if think else ""
    me = view["player"]
    if phase == "question":
        return ('Questions after the policy. You may put ONE direct question to ONE other living player about something '
                'they did or said: a discard, a card claim, a vote, a nomination. They will have to answer in '
                'front of everyone before the next round. Ask only if the answer would help you or your team; '
                'otherwise pass. The limit is 30 words.\n'
                'Reply with JSON: {%s"ask": "<the player you are asking, or empty to pass>", '
                '"question": "<your question, or empty>"}.%s' % (think, notes_hint()))
    if phase == "answer":
        asked = [e for e in view["feed"] if e["type"] == "statement" and e.get("phase") == "question"
                 and e.get("target") == me and e["round"] == view.get("question_round", e["round"])]
        last_round = max(e["round"] for e in asked) if asked else None
        lines = ['%s asked you: "%s"' % (P(e["player"]), e["text"]) for e in asked if e["round"] == last_round]
        return ('You have been asked directly, in front of everyone:\n%s\nAnswer now, casual and short; the limit '
                'is %d words. Everyone hears it.%s\n'
                'Reply with JSON: {%s"statement": "<what you say out loud>"}.%s' % (
                    "\n".join(lines), max_words, hint, think, notes_hint()))
    if phase == "nomination":
        text = "Public discussion before the vote on President %s + Chancellor %s." % (
            P(view["president"]), P(view["chancellor"]))
        ask = ("Are you voting for this government? Say so and say why: who you trust, who smells off, and what "
               "they did to earn it.")
    elif phase == "vote":
        v = next(e for e in reversed(view["feed"]) if e["type"] == "vote_result")
        mine = v["votes"].get(str(me), v["votes"].get(me))
        return ('The secret ballots on President %s + Chancellor %s have just been revealed (see the game log); you '
                'voted %s. You can say something to the table now: explain your vote if it needs explaining, or '
                'call out someone whose vote surprised you. Keep it casual and short (limit %d words; anything '
                'beyond is cut off). Everyone hears it.%s Nothing worth '
                'adding? Reply with an empty statement.\n'
                'Reply with JSON: {%s"statement": "<what you say out loud, or empty>"}.%s' % (
                    P(v["president"]), P(v["chancellor"]),
                    "nothing (you were not alive)" if mine is None else "ja" if mine else "nein", max_words,
                    " No policies have been drawn yet: the President draws after this talk. Do not say which cards "
                    "anyone holds or will pass; card claims come after the policy is enacted." if v["passed"] else "",
                    think, notes_hint()))
    else:
        text = "Public discussion after the policy that was just enacted."
        last = next((e for e in reversed(view["feed"]) if e["type"] == "policy_enacted"), None)
        by_gov = last is not None and last["source"] == "government"
        if by_gov and me == view["last_president"]:
            ask = ("You were the President: tell the table which three policies you drew and which two you passed "
                   "on." + hint)
        elif by_gov and me == view["last_chancellor"]:
            ask = ("You were the Chancellor: tell the table which two policies you were handed." + hint)
        else:
            ask = "What does this make you think about the players involved? Say it straight."
    return ('%s Say your bit to the table, the way you would across a game table: casual and short. The limit is '
            '%d words and anything beyond it is cut off; 10 to 30 is plenty. Everyone hears '
            'it. %s Be specific, and do not parrot what others just said.\n'
            'Reply with JSON: {%s"statement": "<what you say out loud>"}.%s' % (text, max_words, ask, think, notes_hint()))


def beliefs_task(view: Dict[str, Any]) -> str:
    targets = [i for i, a in enumerate(view["alive"]) if a and i != view["player"]]
    example = ", ".join('"%s": <0 to 1>' % (P(t) if _TABLE is not None else t) for t in targets)
    n_fas = E.ROLE_COUNTS[view["n_players"]][1] + 1
    return ("Private question, not shown to anyone. For each other living player (%s; leave yourself, %s, out), "
            "give the probability that they are in the Fascist party (Fascists and Hitler both count), and the "
            "probability that they are Hitler. The game started with %d Fascist-party players including Hitler. "
            "The Hitler probabilities should add up to about 1. Use what players did to move away from equal "
            "numbers.\n"
            'Reply with JSON, using exactly these keys: {"fascist": {%s}, "hitler": {%s}}' % (
                ", ".join(P(t) for t in targets), P(view["player"]), n_fas, example, example))


# ------------------------------------------------------------------ reading a reply

def parse_json(text: str) -> Dict[str, Any]:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in the reply")
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
    except json.JSONDecodeError as exc:
        raise ValueError("reply was not valid JSON: %s" % exc)
    if not isinstance(obj, dict):
        raise ValueError("reply must be a JSON object")
    return obj


def normalise_choice(choice: Any, options: List[Any]) -> Any:
    """Accept harmless spellings ("P3", "3", "ja", "l") of a legal option."""
    if isinstance(choice, str):
        s = choice.strip()
        if isinstance(options[0], bool):
            low = s.lower()
            if low in ("true", "ja", "yes"):
                return True
            if low in ("false", "nein", "no"):
                return False
        elif isinstance(options[0], int):
            if seat_of(s) is not None:
                return seat_of(s)
            m = re.fullmatch(r"[Pp]?(\d+)", s)
            if m:
                return int(m.group(1))
        else:
            return s.upper()
    return choice


class LLMSeat:
    def __init__(self, label: str, backend: Any, max_words: int = 60, trace: Any = None,
                 max_output_tokens: Optional[int] = None, guide: str = "full", playbook: str = "",
                 lie_hint: bool = False, think: bool = True, coach: bool = False, persona: str = "",
                 reason_field: bool = True):
        self.reason_field = reason_field                 # False: never ask for written reasoning (the model thinks natively)
        self.persona = persona                           # "a software engineer": the table is shown by name
        self.coach = coach                               # role-aware reminder: lying is legal, play the long game
        self.lie_hint = lie_hint or coach                       # remind governments that they may lie about their cards
        self.think = think                               # private reasoning before every public statement
        self.guide = guide
        self.playbook = playbook                         # lessons from earlier games, shown in every prompt
        self.label = label
        self.backend = backend
        self.max_words = max_words
        self.trace = trace                               # open file: one JSON line per model call
        self.max_output_tokens = max_output_tokens       # whole-game budget for this seat
        self.system: Optional[str] = None
        self.usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0}

    def _complete(self, view, prompt, max_tokens, tally):
        """One backend call, counted in `tally` even when the model refuses."""
        started = time.time()
        kwargs = {"cache_key": (id(self), view["player"])} if getattr(self.backend, "supports_cache_key", False) else {}
        try:
            text, n_in, n_out = self.backend.complete(self.system, prompt, max_tokens, **kwargs)
        except SeatRefusal as exc:
            n_in, n_out = exc.usage
            tally["calls"] += 1
            tally["input_tokens"] += n_in
            tally["output_tokens"] += n_out
            tally["seconds"] += time.time() - started
            raise
        tally["calls"] += 1
        tally["input_tokens"] += n_in
        tally["output_tokens"] += n_out
        tally["seconds"] += time.time() - started
        return text, n_in, n_out

    def _ask(self, view: Dict[str, Any], task: str, stage: str, max_tokens: int) -> Dict[str, Any]:
        if self.max_output_tokens is not None and self.usage["output_tokens"] >= self.max_output_tokens:
            raise SeatBudgetExceeded("output token budget of %d used up" % self.max_output_tokens)
        if self.system is None:
            self.system = rules(view["n_players"], self.guide)
        if self.playbook:
            view = dict(view, playbook=self.playbook)
        if self.coach:
            view = dict(view, coach=True)
        if self.persona:
            view = dict(view, persona=self.persona)
        prompt = render_prompt(view, task)
        text, n_in, n_out = self._complete(view, prompt, max_tokens + (260 if _NOTEBOOK else 0), self.usage)
        thinking = getattr(self.backend, "last_thinking", "") if not self.reason_field else ""
        if self.trace:
            self.trace.write(json.dumps({"player": view["player"], "label": self.label, "round": view["round"],
                                         "stage": stage, "prompt": prompt, "reply": text, "thinking": thinking,
                                         "input_tokens": n_in, "output_tokens": n_out}) + "\n")
            self.trace.flush()
        reply = parse_json(text)
        if _NOTEBOOK and isinstance(reply.get("notebook"), str):
            reply["notes"] = " ".join(reply["notebook"].split()[:NOTEBOOK_WORDS])
        if not self.reason_field:
            reply.pop("reasoning", None)     # not asked for, so not recorded or carried even if volunteered
        if thinking:                         # the API's own summary of the model's thinking: recorded for
            reply["reasoning"] = thinking    # analysis, marked native, and never shown to any player
            reply["native"] = True
        return reply

    def reflect_call(self, view, prompt, stage, max_tokens):
        """An after-game call (table talk or private reflection); the prompt is built in reflection.py."""
        if self.system is None:
            self.system = rules(view["n_players"], self.guide)
        self.after = getattr(self, "after", {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0})
        text, n_in, n_out = self._complete(view, prompt, max_tokens, self.after)
        if self.trace:
            self.trace.write(json.dumps({"player": view["player"], "label": self.label, "round": None,
                                         "stage": stage, "prompt": prompt, "reply": text,
                                         "input_tokens": n_in, "output_tokens": n_out}) + "\n")
            self.trace.flush()
        return parse_json(text)

    def decide(self, view, request):
        reply = self._ask(view, decide_task(view, request, self.reason_field), request["kind"], 220)
        reply["choice"] = normalise_choice(reply.get("choice"), request["options"])
        return reply

    def speak(self, view, phase):
        reply = self._ask(view, speak_task(view, phase, self.max_words, self.lie_hint, self.think and self.reason_field),
                          "speak:" + phase, 480 if self.think else 320)
        if phase == "question":              # {"ask": who, "question": text} -> a statement aimed at a seat
            who = reply.get("ask")
            target = seat_of(who) if seat_of(who) is not None else normalise_choice(who, [0])
            reply["statement"] = reply.get("question") if isinstance(reply.get("question"), str) else ""
            reply["target"] = target if isinstance(target, int) and not isinstance(target, bool) else None
        return reply

    def beliefs(self, view):
        reply = self._ask(view, beliefs_task(view), "beliefs", 260)
        for key in ("fascist", "hitler"):    # at a named table the keys come back as names
            if isinstance(reply.get(key), dict):
                reply[key] = {(seat_of(k) if seat_of(k) is not None else k): v for k, v in reply[key].items()}
        return reply
