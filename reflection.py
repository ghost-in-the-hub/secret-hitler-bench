"""After a game: the reveal, a round of table talk, a private reflection, and a memory file per agent.

An agent is a named player that keeps one memory file across games (memory/<name>.md). The file has
a playbook, which the agent rewrites after every game and which is shown to it in every prompt of
later games, and a journal, which only grows and is for people to read.

    memories = [Memory("memory", name) for name in agent_names]     # in seat order for this game
    record["reflection"] = reflect_on_game(record, seats, memories)

Seats without a `reflect_call` method (scripted bots) are skipped. Nothing here changes the game
record's result, so metrics read the same with or without it. Games played with a playbook are not
independent of the games before them.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional

import engine as E
from harness import clip
import llm_seat
from llm_seat import P, _cards, render_identity, render_log

NAMES = ["Zeus", "Hera", "Athena", "Apollo", "Artemis", "Hermes", "Ares", "Demeter", "Poseidon", "Hestia"]
PLAYBOOK_WORDS = 250
TALK_WORDS = 80
ROLE_NAME = {E.LIBERAL: "Liberal", E.FASCIST: "Fascist", E.HITLER: "Hitler"}
REASONS = {"five_liberal_policies": "five Liberal policies", "hitler_executed": "Hitler was executed",
           "six_fascist_policies": "six Fascist policies",
           "hitler_elected_chancellor": "Hitler was elected Chancellor"}
EMPTY = "(nothing yet)"


def _plain(text: str) -> str:
    """Memory text may not contain the file's own section headings."""
    return "\n".join("- " + line.lstrip("# ").strip() if line.lstrip().startswith("#") else line
                     for line in text.strip().split("\n"))


def _cap(text: str, words: int) -> str:
    """The first `words` words, keeping line breaks."""
    out, left = [], words
    for line in text.split("\n"):
        parts = line.split()
        if len(parts) > left:
            out.append(" ".join(parts[:left]))
            break
        out.append(line)
        left -= len(parts)
    return "\n".join(out).strip()


class Memory:
    """One agent's memory file: a playbook that is rewritten and a journal that is appended to."""

    def __init__(self, directory: str, name: str):
        self.name = name
        self.path = os.path.join(directory, "%s.md" % name.lower())
        self.playbook, self.journal, self.games = "", "", 0
        if os.path.exists(self.path):
            text = open(self.path).read()
            m = re.search(r"^Games played: (\d+)", text, flags=re.M)
            self.games = int(m.group(1)) if m else 0
            head, _, self.journal = text.partition("\n## Journal\n")
            self.playbook = head.partition("\n## Playbook\n")[2].strip()
            if self.playbook == EMPTY:
                self.playbook = ""
            self.journal = self.journal.strip()

    def add(self, entry: str, playbook: Optional[str]) -> None:
        self.games += 1
        if playbook and playbook.strip():
            self.playbook = _cap(_plain(playbook), PLAYBOOK_WORDS)
        entry = "\n".join(l if l.startswith("### ") else _plain(l) if l.lstrip().startswith("#") else l
                          for l in entry.strip().split("\n"))
        self.journal = (self.journal + "\n\n" + entry).strip()
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w") as f:
            f.write("# %s: memory\n\nGames played: %d\n\n## Playbook\n\n%s\n\n## Journal\n\n%s\n" % (
                self.name, self.games, self.playbook or EMPTY, self.journal))


def view_of(record: Dict[str, Any], p: int) -> Dict[str, Any]:
    """What player p knew by the end of the game, in the shape the prompt renderer takes."""
    roles, n = record["roles"], record["n_players"]
    fascists = [i for i, r in enumerate(roles) if r == E.FASCIST and i != p]
    hitler = roles.index(E.HITLER)
    return {
        "player": p, "n_players": n, "role": roles[p],
        "known_fascists": fascists if roles[p] == E.FASCIST or (roles[p] == E.HITLER and n <= 6) else [],
        "known_hitler": hitler if roles[p] == E.FASCIST else None,
        "feed": [e for e in record["feed"] if e["to"] is None or p in e["to"]],
        "notes": record["final_notes"][p],
        # the player's own private reasoning during the game, where the game recorded its place in the log
        "thoughts": [a for a in record["audit"] if a["type"] == "reasoning" and a["player"] == p and "seen" in a]
        if record.get("config", {}).get("carry_reasoning") else [],
    }


def reveal(record: Dict[str, Any]) -> str:
    """Everything that was hidden, as the table would learn it when the cards are turned over."""
    roles = record["roles"]
    who = lambda p: "%s (%s)" % (P(p), ROLE_NAME[roles[p]])
    side = "Liberals" if record["winner"] == E.LIBERAL else "Fascists"
    lines = ["THE GAME IS OVER. The %s won: %s, in round %d." % (
        side, REASONS.get(record["win_reason"], record["win_reason"]), record["rounds"]),
        "ROLES: " + ", ".join("%s was %s" % (P(i), ROLE_NAME[r]) for i, r in enumerate(roles)) + ".", "",
        "WHAT REALLY HAPPENED (the cards nobody else could see):"]
    gov: Dict[str, Any] = {}
    for e in record["feed"]:
        t = e["type"]
        if t == "vote_result" and e["passed"]:
            gov = {"round": e["round"], "pres": e["president"], "chan": e["chancellor"]}
        elif t == "president_draw":
            gov["drew"] = e["cards"]
        elif t == "president_discard":
            gov["pres_discard"] = e["discarded"]
        elif t == "chancellor_receive":
            gov["got"] = e["cards"]
        elif t == "chancellor_discard":
            gov["chan_discard"] = e["discarded"]
        elif t == "policy_enacted" and e["source"] == "government" and "drew" in gov:
            line = "Round %d: President %s drew %s and discarded a %s. Chancellor %s was handed %s and discarded a %s. %s enacted." % (
                gov["round"], who(gov["pres"]), _cards(gov["drew"]), _cards([gov["pres_discard"]]),
                who(gov["chan"]), _cards(gov["got"]), _cards([gov["chan_discard"]]), _cards([e["policy"]]).upper())
            lines.append(line)          # the facts only: no comment on what a discard means
            gov = {}
        elif t == "policy_enacted" and e["source"] != "government":
            lines.append("Round %d: three failed votes, so a %s policy came off the top of the deck." % (
                e["round"], _cards([e["policy"]])))
        elif t == "investigation_result":
            lines.append("Round %d: %s investigated %s and was shown %s party." % (
                e["round"], who(e["to"][0]), who(e["target"]), e["party"].capitalize()))
        elif t == "policy_peek_result":
            lines.append("Round %d: %s peeked at the top of the deck and saw %s." % (
                e["round"], who(e["to"][0]), _cards(e["cards"])))
        elif t == "execution":
            lines.append("Round %d: President %s executed %s." % (e["round"], who(e["president"]), who(e["target"])))
        elif t == "veto_response" and e["agreed"]:
            lines.append("Round %d: the government vetoed both policies." % e["round"])
    lines.append("Compare this with what each President and Chancellor told the table in the game log.")
    return "\n".join(lines)


def _prompt(view: Dict[str, Any], revealed: str, talk: List[Dict[str, Any]], task: str) -> str:
    log = render_log(view)
    mine = view["player"] if llm_seat._TABLE is not None else None       # at a named table your own words read "You said"
    said = ['%s said: "%s"' % ("You" if t["player"] == mine else P(t["player"]), t["text"]) for t in talk if t["text"]]
    return "\n".join([
        render_identity(view), "",
        "GAME LOG", "\n".join(log), "",
        "CURRENT STATE", revealed, "",                 # same heading as in-game prompts, so the log stays cached
        "YOUR PRIVATE NOTEBOOK AT THE END" if llm_seat._NOTEBOOK else "YOUR PRIVATE NOTES AT THE END",
        view["notes"] or "(empty)", "",
        "TABLE TALK AFTER THE GAME", "\n".join(said) if said else "(nobody has spoken yet)", "",
        "YOUR TASK", task,
    ])


def talk_task(view: Dict[str, Any], loser: str = "losing side", again: bool = False) -> str:
    """The round-table retro: everyone, both sides, on why the losing side lost."""
    return ("The game is over and every role and card is on the table (see above). This is the round-table retro: "
            "all of you, both sides, working out together why the %s lost. %s Be open and direct. If a particular "
            "player's move cost them the game, yours included, call it out by %s and say what they "
            "should have done instead. Agree or disagree with what others have said. Each of you will use this "
            "discussion to work out what to do better next time. Speak as %s, casual, no more than %d words.\n"
            'Reply with JSON: {"statement": "<what you say out loud>"}' % (
                loser, "This is the second time round the table: respond to what has been said, settle "
                "disagreements, and add what is still missing." if again else "Point at specific moments.",
                "name" if llm_seat._TABLE is not None else "player number", P(view["player"]), TALK_WORDS))


BY_ROLE = ("Next game you may be dealt any role: Liberal, Fascist or Hitler. Organise the playbook in three parts, "
           'starting "If I am a Liberal:", "If I am a Fascist:" and "If I am Hitler:", and put each lesson under '
           "the role it is for. Think about every lesson from both sides of the table: something that gave a "
           "player away is something to look for when you are against that role and something to avoid when "
           "you hold it. About 80 words a part.")


def reflect_task(view: Dict[str, Any], old_playbook: str, by_role: bool = False) -> str:
    return ("Now think it over on your own. Nobody else will read this. You played %s and your side %s. Review the "
            "game, what was revealed and the round-table retro, including what others said about your play, and write:\n"
            '- "what_happened": the game in two or three sentences, from your seat, including what worked well.\n'
            '- "went_wrong": what did not work, and what you could have done differently.\n'
            '- "next_time": any lessons that might be useful in future games.\n'
            '- "from_the_table": anything useful someone else said after the game.\n'
            '- "playbook": your personal playbook, rewritten using what you have learned, at most %d words. It will '
            "be shown to you at the start of every later game. Your role, seat, teammates and opponents may be "
            "different then, so never mention player numbers. %s\n"
            "YOUR PLAYBOOK BEFORE THIS GAME\n%s\n"
            'Reply with JSON: {"what_happened": "...", "went_wrong": "...", "next_time": "...", '
            '"from_the_table": "...", "playbook": "..."}' % (
                ROLE_NAME[view["role"]], "won" if view["won"] else "lost", PLAYBOOK_WORDS,
                BY_ROLE if by_role else "What goes in it and how it is organised is up to you.",
                old_playbook or "(empty: this was your first game)"))


def _text(value: Any) -> str:
    if isinstance(value, list):
        return "\n".join("- %s" % _text(v) for v in value)
    return value.strip() if isinstance(value, str) else ""


def journal_entry(record: Dict[str, Any], p: int, game_no: int, said: str, r: Dict[str, Any]) -> str:
    won = (record["winner"] == E.LIBERAL) == (record["roles"][p] == E.LIBERAL)
    out = ["### Game %d (%s): %s in seat %s, %s" % (game_no, record["game_id"], ROLE_NAME[record["roles"][p]], P(p),
                                                     "won" if won else "lost"),
           "%s won (%s) after %d rounds, %d players." % (record["winner"].capitalize(),
                                                         REASONS.get(record["win_reason"], record["win_reason"]),
                                                         record["rounds"], record["n_players"]), ""]
    for title, key in (("What happened", "what_happened"), ("What went wrong", "went_wrong"),
                       ("Next time", "next_time"), ("Took from the table talk", "from_the_table")):
        if _text(r.get(key)):
            out += ["**%s.** %s" % (title, _text(r[key])), ""]
    if said:
        out += ['**Said at the table afterwards.** "%s"' % said, ""]
    return "\n".join(out)


def reflect_on_game(record: Dict[str, Any], seats: List[Any], memories: List[Optional[Memory]],
                    retries: int = 1, talk_rounds: int = 2) -> Dict[str, Any]:
    """Runs the reveal, the table talk and the private reflections; updates each agent's memory file."""
    revealed = reveal(record)
    n = record["n_players"]
    talk: List[Dict[str, Any]] = []
    personal: List[Optional[Dict[str, Any]]] = [None] * n
    failures: List[Dict[str, Any]] = []

    def ask(p: int, stage: str, task: str, max_tokens: int, needs: List[str]) -> Optional[Dict[str, Any]]:
        view = view_of(record, p)
        if getattr(seats[p], "playbook", ""):               # same opening as the in-game prompts
            view["playbook"] = seats[p].playbook
        if getattr(seats[p], "persona", ""):
            view["persona"] = seats[p].persona
        for attempt in range(retries + 1):
            try:
                reply = seats[p].reflect_call(view, _prompt(view, revealed, talk, task), stage, max_tokens)
                if not all(isinstance(reply.get(k), (str, list)) for k in needs):
                    raise ValueError("reply needs %s" % ", ".join(needs))
                return reply
            except Exception as exc:                        # reflection must never lose a finished game
                failures.append({"player": p, "stage": stage, "attempt": attempt,
                                 "error": "%s: %s" % (type(exc).__name__, exc)})
        return None

    players = [p for p in range(n) if hasattr(seats[p], "reflect_call")]
    loser = "Fascists" if record["winner"] == E.LIBERAL else "Liberals"
    for k in range(talk_rounds):                            # the retro: everyone hears everything said before them
        for p in players:
            reply = ask(p, "debrief", talk_task(view_of(record, p), loser, again=k > 0), 400, ["statement"])
            talk.append({"player": p, "round": k, "text": clip(_text(reply["statement"]), TALK_WORDS) if reply else ""})
    for p in players:                                       # personal: private, and rewrites the playbook
        view = view_of(record, p)
        view["won"] = (record["winner"] == E.LIBERAL) == (record["roles"][p] == E.LIBERAL)
        mem = memories[p]
        reply = ask(p, "reflect", reflect_task(view, mem.playbook if mem else "", getattr(seats[p], "coach", False)), 1100,
                    ["what_happened", "went_wrong", "next_time", "playbook"])
        if reply is None:
            continue
        personal[p] = {k: _text(reply.get(k)) for k in ("what_happened", "went_wrong", "next_time",
                                                         "from_the_table", "playbook")}
        personal[p]["playbook"] = _cap(_plain(personal[p]["playbook"]), PLAYBOOK_WORDS)
        # seats are reshuffled every game, so a rule about "P3" would be noise in later games
        personal[p]["names_players"] = bool(re.search(r"\bP\d\b", personal[p]["playbook"])) or any(
            re.search(r"\b%s\b" % nm, personal[p]["playbook"]) for nm in (llm_seat._TABLE or []))
        if mem:
            said = " / ".join(t["text"] for t in talk if t["player"] == p and t["text"])
            mem.add(journal_entry(record, p, mem.games + 1, said, personal[p]), personal[p]["playbook"])
    return {"reveal": revealed, "talk": talk, "personal": personal, "failures": failures}
