#!/usr/bin/env bash
# sudarshan/ops/signals/remote.sh - the way in for a TRINETRA that runs on a server of its own (B9). The
# letterbox takes a file that one account of this server wrote; this makes that account, and one key of
# TRINETRA's server that may do one thing with it: hand a document in (post.sh). The owner runs it once, as
# root, after the release that ships it is installed (sudarshan/README.md says how). Running it again is
# safe: a second run changes nothing and says so. sshd's settings are read and never changed.
#
#   1. The account trinetra-post: no password, in no group but its own, a home that is root's.
#   2. /usr/local/lib/sudarshan/trinetra-post, root's: post.sh of this release, all that the key can run.
#   3. /var/lib/trinetra-post/.ssh/authorized_keys, root's: the one key, taken from the one address, with
#      no shell, no tunnel, no forwarding and no terminal (restrict, command=).
#   4. The letterbox, with that account as the one whose files are read: bootstrap.sh --publisher.
#   5. Tried as the account itself; then PASS, and the line by which TRINETRA's server knows this one.
#
# Usage: remote.sh --key FILE --from ADDRESS [--dry-run]
#        remote.sh --remove [--dry-run]
#   --key      a file with the one line of TRINETRA's public key (ssh-ed25519 ...; never the private one)
#   --from     the address TRINETRA's server calls from, as this one sees it; several with commas
#   --remove   shut the way: the key first, then the account and its files, and the letterbox's number, so
#              that no later account can be given it. The TRINETRA page then says it is not connected
#   --dry-run  say what it would do, and change nothing
# Exit status: 0 PASS, 1 FAIL, 2 nothing was done (a wrong option, or what it needs is not there).
set -uo pipefail
export LC_ALL=C

ACCOUNT="trinetra-post"
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# A test runs the whole script on a folder of its own, as bootstrap.sh does. On the server it is empty.
ROOT="${BOOTSTRAP_ROOT:-}"
HOME_DIR="/var/lib/${ACCOUNT}"          # as the account list has it
AT="${ROOT}${HOME_DIR}"
PROGRAM_PATH="/usr/local/lib/sudarshan/${ACCOUNT}"
PROGRAM="${ROOT}${PROGRAM_PATH}"
KEYS="${AT}/.ssh/authorized_keys"
ENV_FILE="${ROOT}/etc/sudarshan/signals.env"
HOST_KEY="${ROOT}/etc/ssh/ssh_host_ed25519_key.pub"

DRY=0; KEY_FILE=""; FROM=""; REMOVE=0
usage() { echo "usage: remote.sh --key FILE --from ADDRESS [--dry-run] | --remove [--dry-run]" >&2; exit 2; }
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run) DRY=1; shift ;;
        --remove) REMOVE=1; shift ;;
        --key) KEY_FILE="${2:-}"; shift 2 || usage ;;
        --from) FROM="${2:-}"; shift 2 || usage ;;
        -h|--help) awk 'NR == 1 { next } /^set -uo/ { exit } { sub(/^# ?/, ""); print }' "$0"; exit 0 ;;
        *) usage ;;
    esac
done

CHANGED=(); PROBLEMS=()
say() { printf '%s\n' "$*"; }
changed() { CHANGED+=("$1"); if [[ ${DRY} -eq 1 ]]; then say "would change: $1"; else say "changed: $1"; fi; }
ok() { say "in place: $1"; }
problem() { PROBLEMS+=("$1"); say "FAIL: $1"; }
stop() { say "$1"; say "Nothing was changed."; exit 2; }   # before anything was changed
act() { if [[ ${DRY} -eq 1 ]]; then return 0; fi; "$@"; }
finish() {   # the result, after changes were made
    if [[ ${#PROBLEMS[@]} -gt 0 ]]; then say "FAIL: fix what is named above and run this again."; exit 1; fi
    if [[ ${DRY} -eq 1 ]]; then say "Dry run: nothing was changed."; exit 0; fi
}
account_there() { getent passwd "${ACCOUNT}" > /dev/null 2>&1; }

if [[ -z "${ROOT}" && ${EUID} -ne 0 ]]; then stop "Run this as root (sudo)."; fi
if [[ -n "${ROOT}" ]]; then ROOT_OWNER="$(id -un):$(id -gn)"; OWNER="${ROOT_OWNER}"; else ROOT_OWNER="root:root"; OWNER="${ACCOUNT}:${ACCOUNT}"; fi

# ---- the way shut again -------------------------------------------------------------------------------
if [[ ${REMOVE} -eq 1 ]]; then
    [[ -z "${KEY_FILE}${FROM}" ]] || usage
    say "The way in for TRINETRA's own server is taken away$([[ ${DRY} -eq 1 ]] && echo ' (dry run: nothing is changed)')"
    if [[ -e "${KEYS}" || -L "${KEYS}" ]]; then
        if act rm -f -- "${KEYS}"; then changed "the key is gone: nobody can come in by it from now"; else problem "${KEYS} could not be removed"; fi
    fi
    if account_there; then
        # the number is asked of nobody again: the letterbox must not believe the next account that gets it
        number="$(getent passwd "${ACCOUNT}" | cut -d: -f3)"
        if [[ -f "${ENV_FILE}" ]] && grep -qx -- "SUDARSHAN_SIGNALS_PUBLISHER_UID=${number}" "${ENV_FILE}"; then
            if act rm -f -- "${ENV_FILE}"; then changed "${ENV_FILE} is gone: the letterbox believes no account now"; else problem "${ENV_FILE} could not be removed; the account stays, or its number could go to another"; finish; fi
        fi
        if act userdel "${ACCOUNT}"; then changed "the account ${ACCOUNT} is gone"; else problem "the account ${ACCOUNT} could not be removed"; fi
    fi
    if [[ -d "${AT}" && ! -L "${AT}" ]]; then
        if act rm -rf -- "${AT}"; then changed "its folder ${AT} is gone"; else problem "${AT} could not be removed"; fi
    fi
    if [[ -e "${PROGRAM}" ]]; then
        if act rm -f -- "${PROGRAM}"; then changed "${PROGRAM} is gone"; else problem "${PROGRAM} could not be removed"; fi
    fi
    finish
    if [[ ${#CHANGED[@]} -eq 0 ]]; then say "PASS. There was nothing to take away."; else say "PASS. The way is shut."; fi
    exit 0
fi

# ---- 0. What it needs, checked before anything is changed ----------------------------------------------
[[ -n "${KEY_FILE}" && -n "${FROM}" ]] || usage
for cmd in getent useradd usermod runuser sshd stat mktemp; do
    command -v "${cmd}" > /dev/null 2>&1 || stop "This server has no ${cmd} command, which the set-up needs."
done
for file in post.sh bootstrap.sh; do
    [[ -f "${HERE}/${file}" ]] || stop "${file} is not beside this script; run it from the release's own folder."
done
[[ -f "${KEY_FILE}" && ! -L "${KEY_FILE}" ]] || stop "There is no file ${KEY_FILE} with TRINETRA's public key."
if grep -q "PRIVATE KEY" -- "${KEY_FILE}"; then
    stop "That is a private key. It must never leave TRINETRA's server: give the file that ends in .pub."
fi
line="$(tr -d '\r' < "${KEY_FILE}" | sed '/^[[:space:]]*$/d')"
# type and key alone are taken: 51 bytes, which are 68 letters; what else the line says (an option, a name) is not
if [[ ! "${line}" =~ ^ssh-ed25519\ (AAAAC3NzaC1lZDI1NTE5AAAAI[A-Za-z0-9+/]{43})(\ [^$'\n']*)?$ ]]; then
    stop "The key file must hold one line, an ssh-ed25519 public key: ssh-ed25519 AAAA..."
fi
key="ssh-ed25519 ${BASH_REMATCH[1]}"
IFS=, read -r -a addresses <<< "${FROM}"
[[ ${#addresses[@]} -ge 1 && ${#addresses[@]} -le 4 ]] || stop "Give one to four addresses."
number='(25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])'
for address in "${addresses[@]}"; do
    [[ "${address}" =~ ^${number}(\.${number}){3}$ || ( "${address}" =~ ^[0-9a-fA-F:]{3,39}$ && "${address}" == *:*:* ) ]] \
        || stop "'${address}' is not an address. Give the one TRINETRA's server calls from, no name and no range."
done
say "The way in for TRINETRA's own server$([[ ${DRY} -eq 1 ]] && echo ' (dry run: nothing is changed)')"

# ---- 1. The account -----------------------------------------------------------------------------------
if account_there; then
    entry="$(getent passwd "${ACCOUNT}" | head -n 1)"
    IFS=: read -r _ _ uid _ _ home shell <<< "${entry}"
    [[ "${uid}" =~ ^[1-9][0-9]*$ && "${home}" == "${HOME_DIR}" && "${shell}" == "/bin/sh" ]] \
        || stop "There is another account named ${ACCOUNT} on this server (home ${home}, shell ${shell}). Look at it first."
    groups="$(id -Gn "${ACCOUNT}" 2>/dev/null)"
    [[ "${groups}" == "${ACCOUNT}" ]] || stop "The account ${ACCOUNT} is in other groups too (${groups}). It must be in its own alone."
    ok "the account ${ACCOUNT}"
else
    # /bin/sh: sshd runs even its one command through the account's shell. '*': a password nobody can type,
    # and not a locked account, which some servers refuse a key too
    if act useradd --system --user-group --no-create-home --home-dir "${HOME_DIR}" --shell /bin/sh \
            --comment "hands in what TRINETRA publishes" "${ACCOUNT}" \
            && act usermod --password '*' "${ACCOUNT}"; then
        changed "new account ${ACCOUNT}: no password, in no group but its own"
    else
        problem "the account ${ACCOUNT} could not be made"; finish
    fi
fi

# ---- 2. Its folders and the program ---------------------------------------------------------------------
have_of() { stat -c '%U:%G %a' -- "$1" 2>/dev/null; }
folder() {   # $1 = folder, $2 = owner:group, $3 = mode
    if [[ -L "$1" ]] || [[ -e "$1" && ! -d "$1" ]]; then problem "$1 is there but is not a folder; move it away and run this again"; return 1; fi
    if [[ -d "$1" && "$(have_of "$1")" == "$2 $3" ]]; then ok "$1 ($2, mode $3)"; return 0; fi
    if { [[ -d "$1" ]] || act mkdir -p -- "$1"; } && act chown -- "$2" "$1" && act chmod -- "$3" "$1"; then
        changed "$1 ($2, mode $3)"
    else
        problem "$1 could not be made as $2, mode $3"; return 1
    fi
}
place() {   # $1 = a file with what should be there, $2 = its place, $3 = mode: written whole, then renamed over it
    local tmpf
    if [[ -f "$2" && ! -L "$2" && "$(have_of "$2")" == "${ROOT_OWNER} $3" ]] && cmp -s -- "$1" "$2"; then ok "$2"; return 0; fi
    if [[ ${DRY} -eq 1 ]]; then changed "$2 written"; return 0; fi
    if tmpf="$(mktemp -p "$(dirname -- "$2")" ".new.XXXXXX")" && cat -- "$1" > "${tmpf}" \
            && chown -- "${ROOT_OWNER}" "${tmpf}" && chmod "$3" -- "${tmpf}" && mv -fT -- "${tmpf}" "$2"; then
        changed "$2 written"
    else
        rm -f -- "${tmpf:-}"; problem "$2 could not be written"; return 1
    fi
}
folder "$(dirname -- "${PROGRAM}")" "${ROOT_OWNER}" 755 && place "${HERE}/post.sh" "${PROGRAM}" 755
folder "${AT}" "${ROOT_OWNER}" 755 && folder "${AT}/.ssh" "${ROOT_OWNER}" 755 && folder "${AT}/state" "${OWNER}" 700
[[ ${#PROBLEMS[@]} -eq 0 ]] || finish

# ---- 3. The letterbox, before the key: a key that is in place can hand in at once ---------------------------
if [[ ${DRY} -eq 1 ]]; then
    say "would run: bootstrap.sh --publisher ${ACCOUNT}"
elif out="$(bash "${HERE}/bootstrap.sh" --publisher "${ACCOUNT}" 2>&1)"; then
    while IFS= read -r said; do
        case "${said}" in changed:*|"in place:"*) say "${said}" ;; esac
        [[ "${said}" == changed:* ]] && CHANGED+=("${said#changed: }")
    done <<< "${out}"
else
    say "${out}"; problem "the letterbox's own set-up did not pass"; finish
fi

# ---- 4. The key ---------------------------------------------------------------------------------------------
wanted="$(mktemp)" || { problem "no temporary file could be made"; finish; }
trap 'rm -f -- "${wanted}"' EXIT
printf '%s\n%s\n' "# Written by sudarshan/ops/signals/remote.sh; run it again to change it, never edit by hand." \
    "from=\"${FROM}\",restrict,command=\"${PROGRAM_PATH}\" ${key} trinetra" > "${wanted}"
place "${wanted}" "${KEYS}" 644
[[ ${DRY} -eq 1 ]] && finish

# ---- 5. As sshd would do it, and tried --------------------------------------------------------------------------
if [[ -z "${ROOT}" ]]; then
    # a server whose sshd starts at the first call has no such folder until then, and sshd -T wants it
    [[ -d /run/sshd ]] || mkdir -m 755 /run/sshd
    set_as="$(sshd -T -C "user=${ACCOUNT},host=${addresses[0]},addr=${addresses[0]}" 2>/dev/null)" || set_as=""
    if [[ -z "${set_as}" ]]; then
        problem "sshd would not say its settings; run: sudo sshd -T"
    else
        grep -qx "pubkeyauthentication yes" <<< "${set_as}" || problem "this server's sshd takes no keys (PubkeyAuthentication)"
        grep -qE "^authorizedkeysfile .*\.ssh/authorized_keys( |$)" <<< "${set_as}" || problem "this server's sshd looks for keys somewhere else (AuthorizedKeysFile)"
        if grep -qE "^(allowusers|allowgroups) " <<< "${set_as}" && ! grep -qE "^(allowusers|allowgroups) .*\b${ACCOUNT}\b" <<< "${set_as}"; then
            problem "this server's sshd lets in named accounts only; add ${ACCOUNT} to AllowUsers (or AllowGroups) in its settings"
        fi
    fi
fi
tried="$(runuser -u "${ACCOUNT}" -- env SSH_ORIGINAL_COMMAND=check "${PROGRAM}" ${ROOT:+"${ROOT}"} 2>&1)"
[[ "${tried}" == "ready" ]] || problem "tried as ${ACCOUNT}, the letterbox answered: ${tried:0:200}"
finish
if [[ ${#CHANGED[@]} -eq 0 ]]; then say "PASS. Nothing was changed: the way in was already in place."; else say "PASS. TRINETRA's server can hand in its documents, and do nothing else here."; fi
host="$(cut -d' ' -f1,2 "${HOST_KEY}" 2>/dev/null)"
if [[ "${host}" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+$ ]]; then say "This server's own key, for TRINETRA's known hosts: ${host}"; fi
exit 0
