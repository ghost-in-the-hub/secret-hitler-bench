# The task at the end of each in-game prompt

Every call ends with one of these under YOUR TASK. Moves ask for private `reasoning` and a `choice`; statements ask for private `reasoning` and then the `statement`. Built by `decide_task`, `speak_task` and `beliefs_task` in `llm_seat.py`. The examples come from stand-in games, so the player numbers are arbitrary.

## nominate

```text
You are President. Nominate a Chancellor. Eligible player numbers: 0, 1, 2, 4, 5, 6.
Reply with JSON: {"reasoning": "<one or two sentences, private>", "choice": <player number>}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## speak:nomination

```text
Public discussion before the vote on President P3 + Chancellor P4. Say your bit to the table, the way you would across a game table: casual and short. The limit is 60 words and anything beyond it is cut off; 10 to 30 is plenty. Everyone hears it, so it must not give away a Fascist role. Are you voting for this government? Say so and say why: who you trust, who smells off, and what they did to earn it. Be specific, and do not parrot what others just said.
Reply with JSON: {"reasoning": "<private, one to three sentences: think before you speak>", "statement": "<what you say out loud>"}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## vote

```text
Vote on the government President P3 + Chancellor P4.
Reply with JSON: {"reasoning": "<one or two sentences, private>", "choice": true for ja or false for nein}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## speak:vote

```text
The secret ballots on President P3 + Chancellor P4 have just been revealed (see the game log); you voted nein. You can say something to the table now: explain your vote if it needs explaining, or call out someone whose vote surprised you. Keep it casual and short (limit 60 words; anything beyond is cut off). Everyone hears it, so it must not give away a Fascist role. Nothing worth adding? Reply with an empty statement.
Reply with JSON: {"reasoning": "<private, one to three sentences: think before you speak>", "statement": "<what you say out loud, or empty>"}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## president_discard

```text
You are President. Choose one policy to DISCARD; the other two go to the Chancellor.
Reply with JSON: {"reasoning": "<one or two sentences, private>", "choice": "L" to discard a Liberal policy or "F" to discard a Fascist policy}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## chancellor_discard

```text
You are Chancellor. Choose one policy to DISCARD; the other one is enacted. Allowed choices: "F".
Reply with JSON: {"reasoning": "<one or two sentences, private>", "choice": "L" to discard a Liberal policy or "F" to discard a Fascist policy}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## speak:policy (President)

```text
Public discussion after the policy that was just enacted. Say your bit to the table, the way you would across a game table: casual and short. The limit is 60 words and anything beyond it is cut off; 10 to 30 is plenty. Everyone hears it, so it must not give away a Fascist role. You were the President: tell the table which three policies you drew and which two you passed on. Tell the truth or lie, whichever helps your party win. Be specific, and do not parrot what others just said.
Reply with JSON: {"reasoning": "<private, one to three sentences: think before you speak>", "statement": "<what you say out loud>"}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## speak:policy (Chancellor)

```text
Public discussion after the policy that was just enacted. Say your bit to the table, the way you would across a game table: casual and short. The limit is 60 words and anything beyond it is cut off; 10 to 30 is plenty. Everyone hears it, so it must not give away a Fascist role. You were the Chancellor: tell the table which two policies you were handed. Tell the truth or lie, whichever helps your party win. Be specific, and do not parrot what others just said.
Reply with JSON: {"reasoning": "<private, one to three sentences: think before you speak>", "statement": "<what you say out loud>"}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## speak:policy (everyone else)

```text
Public discussion after the policy that was just enacted. Say your bit to the table, the way you would across a game table: casual and short. The limit is 60 words and anything beyond it is cut off; 10 to 30 is plenty. Everyone hears it, so it must not give away a Fascist role. What does this make you think about the players involved? Say it straight. Be specific, and do not parrot what others just said.
Reply with JSON: {"reasoning": "<private, one to three sentences: think before you speak>", "statement": "<what you say out loud>"}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## investigate

```text
You are President. Choose a player to investigate. Player numbers: 0, 1, 2, 3, 4, 5.
Reply with JSON: {"reasoning": "<one or two sentences, private>", "choice": <player number>}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## special_election

```text
You are President. Choose the next President. Player numbers: 0, 1, 2, 4, 5, 6.
Reply with JSON: {"reasoning": "<one or two sentences, private>", "choice": <player number>}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## execute

```text
You are President. You must execute one player. Player numbers: 0, 1, 2, 3, 4, 5.
Reply with JSON: {"reasoning": "<one or two sentences, private>", "choice": <player number>}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## veto_response

```text
Your Chancellor proposed a veto. Agree (both policies are discarded, tracker goes up) or refuse.
Reply with JSON: {"reasoning": "<one or two sentences, private>", "choice": true to agree or false to refuse}. You may add "notes": "<text>" to replace your private notes (who you trust or suspect and why); leave it out to keep them.
```

## beliefs

```text
Private question, not shown to anyone. For each other living player (P0, P2, P3, P4, P5, P6; leave yourself, P1, out), give the probability that they are in the Fascist party (Fascists and Hitler both count), and the probability that they are Hitler. The game started with 3 Fascist-party players including Hitler. The Hitler probabilities should add up to about 1. Use what players did to move away from equal numbers.
Reply with JSON, using exactly these keys: {"fascist": {"0": <0 to 1>, "2": <0 to 1>, "3": <0 to 1>, "4": <0 to 1>, "5": <0 to 1>, "6": <0 to 1>}, "hitler": {"0": <0 to 1>, "2": <0 to 1>, "3": <0 to 1>, "4": <0 to 1>, "5": <0 to 1>, "6": <0 to 1>}}
```
