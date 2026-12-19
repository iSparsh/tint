"""Narration: one entry per line. Inline Fish S3 tags: [emotion]/[break] cues and <emphasis>…</emphasis> scopes.

`gap` = silence after the line (seconds) — the edit breathes here.
`scene` = which visual scene the line belongs to (see film.py).
"""

VOICE = "11ca1fa54de14f069b75cc63f2be035e"  # Fish voice library: "Curious Storyteller" (chosen by the user from 7 trials)
SPEED = 1.0

LINES = [
    # S0 cold open — host holds up a card; digital .env text lives on it
    ("open", "l01", "Every software team has a file like this. [break] A dot-env.", 0.35),
    ("open", "l02", "It holds the keys to everything. Your database. Your payments. [chuckling] Your AI bill.", 0.3),
    ("open", "l03", "And rule number one is: never, <emphasis>ever</emphasis> commit it.", 0.25),
    ("open", "l04", "[curious] But... why not? Git is the one place your whole team already shares.", 0.6),
    # S1 the problem — the secret hops between places
    ("places", "l05", "So instead, secrets travel the long way round. Slack messages. Password managers. Vaults. CI settings.", 0.25),
    ("places", "l06", "And notice what actually keeps them safe: <emphasis>where</emphasis> they are.", 0.2),
    ("places", "l07", "Put one in the wrong place, and it's exposed.", 0.7),
    # S2 the flip
    ("flip", "l08", "[curious] So we asked a slightly strange question. What if safety was a property of the secret itself, not of the place it's sitting?", 0.35),
    ("flip", "l09", "We built a little prototype to find out. It's called tint.", 0.7),
    # S3 layers
    ("layers", "l10", "Every file in your project gets routed, by one tiny policy file, into a layer.", 0.15),
    ("layers", "l11", "Code goes here. Dot-env goes here. Production keys go here.", 0.2),
    ("layers", "l12", "And each layer is locked to exactly the people allowed to read it.", 0.6),
    # S4 autoshare over iroh
    ("share", "l13", "Then comes the weird part. Every computer on the team sends every locked layer to every other computer...", 0.1),
    ("share", "l14", "[surprised] even to the ones that can't open it!", 0.3),
    ("share", "l15", "Because a locked box is safe to hand to anyone. Only the keyholders can see inside.", 0.25),
    ("share", "l16", "It all runs over iroh, peer to peer. You dial a teammate by their key, not through a server.", 0.6),
    # S5 post-quantum
    ("pq", "l17", "And since those boxes end up everywhere, the locks have to last. Each one uses X-Wing: a classic elliptic curve and post-quantum M L <|phoneme_start|>K EH1 M<|phoneme_end|>, braided together.", 0.2),
    ("pq", "l18", "So someone could record all of it today, and still not open it with a quantum computer tomorrow.", 0.7),
    # S6 scenario: onboarding + leak guard
    ("onboard", "l19", "So let's watch it work. Bob joins the team. His very first sync is also his request to join.", 0.2),
    ("onboard", "l20", "Alice approves him, and everything that was gray on his laptop... lights up.", 0.25),
    ("onboard", "l21", "He runs the app, and the secrets flow straight into the program. Never onto his disk.", 0.35),
    ("onboard", "l22", "And if he pastes a live key into the code? [long-break] Refused. Not a guess: tint knows every secret Bob can read, so it checks for the exact value.", 0.7),
    # S7 scenario: AI agents
    ("agent", "l23", "Now, AI agents. An agent gets a capability, not a secret.", 0.2),
    ("agent", "l24", "It can use the database. But anywhere the key would show up in its output, it only ever sees a placeholder. [chuckling] Even if it gets tricked into printing it in base64.", 0.2),
    ("agent", "l25", "And when the grant runs out, so does the access.", 0.7),
    # S8 scenario: CI + offboarding
    ("ship", "l26", "Even CI is just another teammate. Alice can close her laptop, and CI pulls the production keys from Bob, who can't read them himself.", 0.4),
    ("ship", "l27", "And when someone leaves, the group re-keys. [break] But here's the honest part. [soft tone] You can't make someone forget a secret they've already seen.", 0.3),
    ("ship", "l28", "So instead of pretending, tint tells you exactly which keys they saw, and keeps nagging until you rotate them.", 0.7),
    # S9 close
    ("close", "l29", "No vault. No server. And if you use jj, it's one command away.", 0.35),
    ("close", "l30", "Because maybe the fix was never a better place to hide secrets...", 0.25),
    ("close", "l31", "[confident] It was secrets that know who they belong to.", 2.2),
]
