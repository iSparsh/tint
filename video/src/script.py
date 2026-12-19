"""Narration: one entry per line. Inline Fish S3 tags: [emotion]/[break] cues and <emphasis>…</emphasis> scopes.

`gap` = silence after the line (seconds); the edit breathes here. Chapter boundaries get ~2 s for the title card.
`scene` = which visual scene the line belongs to (see film.py).

Structure (v2, for viewers who have never heard of tint):
  prologue   the problem, the flip, the name                     (open, places, flip)
  the idea   layers, autoshare, post-quantum locks, recap         (layers, share, pq, recap)
  one week   a team meets each problem and tint's answer          (team, setup, join, work, mailbox, prod, dag, agent)
  later      offboarding and the honest limit                     (offboard)
  close      research prototype, fork it, the thesis               (close)
"""

VOICE = "11ca1fa54de14f069b75cc63f2be035e"  # Fish voice library: "Curious Storyteller" (chosen by the user from 7 trials)
SPEED = 1.0
KEM = "M L <|phoneme_start|>K EH1 M<|phoneme_end|>"

LINES = [
    # ── prologue ────────────────────────────────────────────────────────────────
    ("open", "l01", "Every software team has a file like this. [break] A dot-env.", 0.35),
    ("open", "l02", "It holds the keys to everything. Your database. Your payments. [chuckling] Your AI bill.", 0.3),
    ("open", "l03", "And rule number one is: never, <emphasis>ever</emphasis> commit it.", 0.25),
    ("open", "l04", "[curious] But... why not? Git is the one place your whole team already shares.", 0.6),
    ("places", "l05", "So instead, secrets travel the long way round. Slack messages. Password managers. Vaults. CI settings.", 0.25),
    ("places", "l06", "And notice what actually keeps them safe: <emphasis>where</emphasis> they are.", 0.2),
    ("places", "l07", "Put one in the wrong place, and it's exposed.", 0.7),
    ("flip", "l08", "[curious] So we asked a slightly strange question. What if safety was a property of the secret itself, not of the place it's sitting?", 0.35),
    ("flip", "l09", "We built a little prototype to find out. It's called tint.", 0.7),
    # ── the idea ────────────────────────────────────────────────────────────────
    ("layers", "l10", "Every file in your project gets routed, by one tiny policy file, into a layer.", 0.15),
    ("layers", "l11", "Code goes here. Dot-env goes here. Production keys go here.", 0.2),
    ("layers", "l12", "And each layer is locked to exactly the people allowed to read it.", 0.6),
    ("share", "l13", "Then comes the weird part. Every computer on the team sends every locked layer to every other computer...", 0.1),
    ("share", "l14", "[surprised] even to the ones that can't open it!", 0.3),
    ("share", "l15", "Because a locked box is safe to hand to anyone. Only the keyholders can see inside.", 0.25),
    ("share", "l16", "It all runs over iroh, peer to peer. You dial a teammate by their key, not through a server.", 0.6),
    ("pq", "p17", f"And since those boxes end up everywhere, the locks have to last. Each one braids a post-quantum lattice, {KEM}, "
                  "with a classic elliptic curve, so an attacker would have to break both.", 0.2),
    ("pq", "l18", "So someone could record all of it today, and still not open it with a quantum computer tomorrow.", 0.25),
    ("pq", "p19", "Every change is signed, too. These are the algorithms from C N S A two point oh: the suite chosen for secrets that have to "
                  "outlast quantum computers.", 0.6),
    ("recap", "r01", "So that's the whole idea. Lock each layer. Hand the boxes to everyone. And let the keys decide who reads what.", 0.3),
    ("recap", "r02", "[curious] But ideas are cheap. So let's watch a real team live with it, for one week.", 2.1),
    # ── one week ────────────────────────────────────────────────────────────────
    ("team", "w01", "This is Alice. She runs a small team, and on Monday morning, she sets tint up for their repo.", 0.2),
    ("team", "w02", "Her team: Bob, who starts tomorrow. A C I runner that deploys. And an AI agent that helps write the code.", 0.5),
    ("setup", "s01", "Step one: tint init. Her laptop gets its own identity: post-quantum keys that never leave it, locked behind the "
                     "operating system's keychain.", 0.25),
    ("setup", "s02", "Step two: two groups. Dev, for the everyday keys. And prod, for the ones that could sink the company.", 0.2),
    ("setup", "s03", "And the prod group gets one extra rule: any change to who's inside needs <emphasis>two</emphasis> people to agree... "
                     "Remember that. It matters on Thursday.", 0.25),
    ("setup", "s04", "One snapshot later, her secrets are part of the repo's history. Locked.", 2.0),
    ("join", "j01", "Tuesday. Bob's first day. [sigh] Normally, this is where someone pastes the dot-env into a chat message... where it "
                    "lives forever.", 0.3),
    ("join", "j02", "Instead, Alice runs tint serve and sends Bob a ticket. His laptop dials hers directly.", 0.2),
    ("join", "j03", "Then both screens show the same eight digits. Alice reads hers out loud. Bob checks his.", 0.25),
    ("join", "j04", "If an attacker sat in the middle, swapping in their own keys, the numbers wouldn't match. [break] That's the whole trick.", 0.35),
    ("join", "j05", "Alice adds Bob to dev, and makes him an admin of prod. And everything that was gray on his laptop... lights up.", 0.3),
    ("join", "j06", "Working remotely? Bob can send his public card instead, and they compare a longer safety number on a call.", 0.5),
    ("work", "l21", "He runs the app, and the secrets flow straight into the program. Never onto his disk.", 0.35),
    ("work", "l22", "And if he pastes a live key into the code? [long-break] Refused. Not a guess: tint knows every secret Bob can read, so it "
                    "checks for the exact value.", 2.0),
    ("mailbox", "m01", "Wednesday. Alice is asleep, nine time zones away. And Bob needs the new API key she added last night.", 0.25),
    ("mailbox", "m02", "Peer to peer is great, but only when peers are awake. So tint also uses the one machine every team already has, "
                       "that never sleeps: the git remote.", 0.2),
    ("mailbox", "m03", "It parks the locked boxes on a hidden ref. Your git host stores them, but it can't open a single one.", 0.25),
    ("mailbox", "m04", "Bob pulls. The new key lights up. Nobody else had to be online.", 2.0),
    ("prod", "q01", "Thursday. Alice wants CI to deploy, so CI needs the production keys.", 0.2),
    ("prod", "q02", "But prod has that rule. So adding CI becomes a proposal, and it waits for a second approval.", 0.25),
    ("prod", "q03", "Why bother? Picture Alice's laptop getting stolen. The thief adds themselves to prod... [break] and nothing happens. "
                    "They'd need a second person.", 0.3),
    ("prod", "q04", "Bob is a prod admin. He approves. Two signatures, and CI is in.", 0.2),
    ("prod", "q05", "Now the C I runner can fetch the production keys from anyone, even while Alice's laptop is closed.", 0.6),
    ("dag", "d01", "[curious] But wait. There's no server here deciding who's in charge. So what if two admins change the team at the very "
                   "same moment, on two different laptops?", 0.3),
    ("dag", "d02", "Every change remembers what its author had already seen. So the changes grow into a little family tree...", 0.15),
    ("dag", "d03", "and every laptop sorts that tree in exactly the same order. Same changes in, same team out. Everywhere.", 0.3),
    ("dag", "d04", "And if one change removes the person who made another? ... The removal wins.", 2.0),
    ("agent", "a01", "Friday. The team's AI agent needs to run the tests against a real database.", 0.2),
    ("agent", "a02", "An agent gets a capability, not a secret.", 0.2),
    ("agent", "l24", "It can use the database. But anywhere the key would show up in its output, it only ever sees a placeholder. [chuckling] "
                     "Even if it gets tricked into printing it in base64.", 0.2),
    ("agent", "l25", "And when the grant runs out, so does the access.", 0.25),
    ("agent", "a03", "Agents also sit on the lowest tier. They can be given access, but they never get a vote.", 2.1),
    # ── later ───────────────────────────────────────────────────────────────────
    ("offboard", "o01", "Three months later, Bob moves on. Alice removes him from dev, and from prod.", 0.2),
    ("offboard", "o02", "The next time <emphasis>any</emphasis> teammate's laptop syncs, it notices that someone outside the group still holds "
                        "the key... and makes a fresh one, just for the people who remain.", 0.25),
    ("offboard", "o03", "And every teammate's laptop now refuses to sync with Bob. If he can still read the git repo, he still gets the boxes, "
                        "but they stay gray. So revoke his repo access too.", 0.5),
    ("offboard", "o04", "[break] But here's the honest part. [soft tone] You can't make someone forget a secret they've already seen.", 0.3),
    ("offboard", "l28", "So instead of pretending, tint tells you exactly which keys they saw, and keeps nagging until you rotate them.", 0.7),
    # ── close ───────────────────────────────────────────────────────────────────
    ("close", "l29", "No vault. No server. And if you use jj, it's one command away.", 0.4),
    ("close", "c01", "One more honest thing. tint is a research prototype. Please don't trust it with your production secrets yet.", 0.25),
    ("close", "c02", "But it's open source, and it's meant to be forked. Take it apart, and build the version your team needs.", 0.5),
    ("close", "l30", "Because maybe the fix was never a better place to hide secrets...", 0.25),
    ("close", "l31", "[confident] It was secrets that know who they belong to.", 2.2),
]
