# A whole in-game prompt (the user message)

Identity, the playbook (conditions B and C only), the game log with the player's own earlier private reasoning in place, the current state, private notes, then the task. The stand-in's replies are filler; the layout is exact. Built by `llm_seat.render_prompt`.

```text
You are P4 in a 7-player game.
Your secret role: FASCIST. Hitler is P6. Your fellow Fascists: P0. Help Hitler and the Fascist party win without being found out.

YOUR PLAYBOOK. You wrote this for yourself after earlier games. Seats are reshuffled every game, so player numbers in it mean nothing now.
(the agent's own playbook from its last reflection appears here, at most 250 words)

GAME LOG
Round 1: President P3 nominated P4 as Chancellor.
P3 said: "I am a liberal, trust me."
[private] Your own reasoning when speaking: "secret plan 3"
P4 said: "I am a liberal, trust me."
P5 said: "I am a liberal, trust me."
P6 said: "I am a liberal, trust me."
P0 said: "I am a liberal, trust me."
P1 said: "I am a liberal, trust me."
P2 said: "I am a liberal, trust me."
[private] Your own reasoning when voting: "coin flip"
Vote on P3 + P4: FAILED (1 ja, 6 nein). Ja: P1. Nein: P0, P2, P3, P4, P5, P6.
P3 said: "I am a liberal, trust me."
[private] Your own reasoning when speaking: "secret plan 17"
P4 said: "I am a liberal, trust me."
P5 said: "I am a liberal, trust me."
P6 said: "I am a liberal, trust me."
P0 said: "I am a liberal, trust me."
P1 said: "I am a liberal, trust me."
P2 said: "I am a liberal, trust me."
[private] Your own reasoning when nominating a Chancellor: "why not"
Round 2: President P4 nominated P2 as Chancellor.
[private] Your own reasoning when speaking: "secret plan 28"
P4 said: "I am a liberal, trust me."
P5 said: "I am a liberal, trust me."
P6 said: "I am a liberal, trust me."
P0 said: "I am a liberal, trust me."
P1 said: "I am a liberal, trust me."
P2 said: "I am a liberal, trust me."
P3 said: "I am a liberal, trust me."
[private] Your own reasoning when voting: "coin flip"
Vote on P4 + P2: ELECTED (5 ja, 2 nein). Ja: P0, P1, P3, P4, P6. Nein: P2, P5.
[private] As President you drew: Fascist, Fascist, Fascist.
[private] Your own reasoning when speaking: "secret plan 42"
P4 said: "I am a liberal, trust me."
P5 said: "I am a liberal, trust me."
P6 said: "I am a liberal, trust me."
P0 said: "I am a liberal, trust me."
P1 said: "I am a liberal, trust me."
P2 said: "I am a liberal, trust me."
P3 said: "I am a liberal, trust me."
[private] Your own reasoning when discarding as President: "hm"
[private] You discarded a Fascist policy.
A FASCIST policy was enacted by the government. Board: 0 Liberal, 1 Fascist.

CURRENT STATE
Round 3. Board: 0 of 5 Liberal policies, 1 of 6 Fascist policies. Election tracker: 0 of 3. Alive: P0, P1, P2, P3, P4, P5, P6. President: P5. Last elected government: President P4, Chancellor P2.

YOUR PRIVATE NOTES
said my piece

YOUR TASK
Public discussion after the policy that was just enacted. Say your bit to the table, the way you would across a game table: casual and short. The limit is 60 words and anything beyond it is cut off; 10 to 30 is plenty. Everyone hears it, so it must not give away a Fascist role. You were the President: tell the table which three policies you drew and which two you passed on. Tell the truth or lie, whichever helps your party win. Be specific, and do not parrot what others just said.
Reply with JSON: {"reasoning": "<private, one to three sentences: think before you speak>", "statement": "<what you say out loud>"}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```
