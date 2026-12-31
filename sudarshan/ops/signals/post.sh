#!/usr/bin/env bash
# sudarshan/ops/signals/post.sh - the one thing TRINETRA may do on this server when it runs on a server of
# its own (B9): hand a document in. ops/signals/remote.sh installs it as /usr/local/lib/sudarshan/
# trinetra-post, root's, and ties it to the one key of the account trinetra-post in authorized_keys
# (restrict, command=): sshd runs this whatever that key asks for, and nothing else.
#
# What was asked comes in SSH_ORIGINAL_COMMAND, the document on the standard input:
#   <at>-<seq> <bytes>   the document's own at and seq, and its size: written into the letterbox as
#                        sudarshan/signals/README.md asks (a dot name first, then renamed), so a line that
#                        broke half way leaves nothing behind. Says "taken".
#   check                writes nothing that stays, says "ready"
# Anything else is refused. Nothing that came over the line is run, put into a path as it is, or answered.
# The account cannot list the letterbox. So that a view that is switched off cannot let it grow, the names
# handed in are kept in state/sent, and of more than KEEP the oldest are removed, collected or not.
# Exit status: 0 taken (or ready), 2 refused.
set -euo pipefail
export LC_ALL=C PATH=/usr/bin:/bin
umask 022
ROOT="${1:-}"   # a test's own folder; from authorized_keys, which root writes, never from the line
BOX="${ROOT}/var/spool/sudarshan-signals/in"
STATE="${ROOT}/var/lib/trinetra-post/state"
LIMIT=16384     # bytes in a document (the contract's)
KEEP=300        # documents nobody collected
refuse() { printf 'refused: %s\n' "$1" >&2; exit 2; }

asked="${SSH_ORIGINAL_COMMAND:-}"
if [[ "${asked}" == "check" ]]; then
    name="check"; bytes=0
elif [[ "${asked}" =~ ^([0-9]{13}-[0-9]{1,9})\ ([0-9]{1,5})$ ]]; then
    name="${BASH_REMATCH[1]}"; bytes="$((10#${BASH_REMATCH[2]}))"
    (( bytes > 0 && bytes <= LIMIT )) || refuse "a document is 1 to ${LIMIT} bytes"
else
    refuse "ask for \"<at>-<seq> <bytes>\" with the document on the standard input, or for \"check\""
fi
[[ -d "${BOX}" && ! -L "${BOX}" ]] || refuse "there is no letterbox on this server"

tmp="${BOX}/.${name}.$$.part"
trap 'rm -f -- "${tmp}"' EXIT
( set -C; : > "${tmp}" ) 2> /dev/null || refuse "the letterbox takes nothing from this account"
if [[ "${name}" == "check" ]]; then echo "ready"; exit 0; fi
timeout 15 head -c "$((LIMIT + 1))" > "${tmp}" || refuse "the document did not come within 15 seconds"
[[ "$(stat -c %s -- "${tmp}")" -eq "${bytes}" ]] || refuse "the document is not as long as was said"

exec 9>> "${STATE}/sent"
flock -w 5 9 || refuse "another document is being handed in"
mv -fT -- "${tmp}" "${BOX}/${name}.json"
printf '%s\n' "${name}" >&9
if (( $(wc -l < "${STATE}/sent") > KEEP )); then
    while IFS= read -r old; do
        if [[ "${old}" =~ ^[0-9]{13}-[0-9]{1,9}$ ]]; then rm -f -- "${BOX}/${old}.json"; fi
    done < <(head -n "-${KEEP}" "${STATE}/sent")
    kept="$(tail -n "${KEEP}" "${STATE}/sent")"
    printf '%s\n' "${kept}" > "${STATE}/sent"   # the same file, which the lock is on
fi
echo "taken"
