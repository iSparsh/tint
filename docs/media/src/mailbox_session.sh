#!/usr/bin/env bash
# Records a real two-person session over a bare git remote (the mailbox), as ANSI.
# Usage: mailbox_session.sh <tint binary> > mailbox.ansi
set -euo pipefail
TINT=$1; T=$(mktemp -d); export TINT_KEYSTORE=file
p() { printf '\033[2m%s$\033[0m \033[1m%s\033[0m\n' "$1" "$2"; }
git init -q --bare "$T/remote.git"
for u in alice bob; do mkdir -p "$T/$u"; (cd "$T/$u" && git init -q && git config user.name t && git config user.email t@t && git remote add origin "$T/remote.git" && "$TINT" init "$u" >/dev/null 2>&1); done
cd "$T/alice"; printf 'STRIPE_KEY=sk_live_51HxQ2aliceRealKey\n' > .env; echo 'fn main(){}' > main.rs
"$TINT" group create dev >/dev/null; "$TINT" snapshot -m one >/dev/null
BC=$(cd "$T/bob" && "$TINT" whoami --card | tail -1); BS=$(cd "$T/bob" && "$TINT" whoami | sed -n 's/safety number: //p')
AC=$("$TINT" whoami --card | tail -1); AS=$("$TINT" whoami | sed -n 's/safety number: //p')
p bob "tint whoami"; (cd "$T/bob" && "$TINT" whoami | sed 's/^/  /' | cut -c1-90)
p alice "tint group add dev tintcard… --code \"${BS:0:23}…\""; "$TINT" group add dev "$BC" --code "$BS"
p alice "tint sync"; "$TINT" sync
cd "$T/bob"
p bob "tint trust tintcard… --code \"${AS:0:23}…\""; "$TINT" trust "$AC" --code "$AS"
p bob "tint sync"; "$TINT" sync
p bob "tint env"; "$TINT" env
