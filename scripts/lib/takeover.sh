#!/usr/bin/env bash
# shellcheck shell=bash
#
# The product's names (lib/names, the one table) and its variables under
# them, for a shell: sourced by lib/common.sh, which everything else
# sources, and by lib/host-env.sh, which reads an env file before that.
#
# A copy of this file with no table beside it (a script carried off alone)
# takes nothing over and says its lines under its own name.
# shellcheck source=lib/names
[ -r "${BASH_SOURCE[0]%/*}/names" ] && . "${BASH_SOURCE[0]%/*}/names"

# A variable set under a prefix the product had before is taken over under
# today's, where today's is not set: an .env, a unit file or a profile
# written before still names the earlier one, and everything from here on
# reads today's. No fork: this runs before every verb.
product_takeover() {
    local p v n pair
    for p in ${PRODUCT_EARLIER_PREFIXES:-}; do
        eval 'for v in "${!'"$p"'_@}"; do
            n="${v#"$p"_}"
            for pair in ${PRODUCT_RENAMED_VARIABLES:-}; do [ "${pair%%=*}" = "$v" ] && n="${pair#*=}"; done
            n="${PRODUCT_PREFIX}_$n"
            [ -n "${!n+x}" ] || export "$n=${!v}"
        done'
    done
}
[ -z "${PRODUCT_PREFIX:-}" ] || product_takeover

# product_forget: every variable under an earlier prefix unset, once it has
# been taken over: for a test run, whose world is to hold today's names
# alone, so that a test that takes one out under today's name has taken it
# out (the session the run is started from may be one an agent from before
# started, which set the earlier ones).
product_forget() {
    # shellcheck disable=SC2034  # v is the eval'd loop's
    local p v
    for p in ${PRODUCT_EARLIER_PREFIXES:-}; do
        eval 'for v in "${!'"$p"'_@}"; do unset "$v"; done'
    done
}

# product_found DIR PATTERN: in REPLY, the path of a file of that kind in DIR
# (PATTERN with {slug} in it, as "{slug}.log"): under today's name where it
# is there or where none is, under an earlier one where only that is. A
# machine set up before keeps the names it has; a new one gets today's.
product_found() {
    local s n first=""
    for s in "${PRODUCT_SLUG:-}" ${PRODUCT_EARLIER_SLUGS:-}; do
        [ -n "$s" ] || continue
        n="$1/${2//\{slug\}/$s}"
        [ -n "$first" ] || first="$n"
        if [ -e "$n" ] || [ -L "$n" ]; then REPLY="$n"; return 0; fi
    done
    REPLY="$first"
}

# product_today NAME: today's whole name of a variable, in REPLY: of one
# under an earlier prefix its name now, of any other the name itself. For
# what sorts variables by name (which are one account's, which a pack may
# set) and must sort an earlier name as it sorts today's. No fork.
product_today() {
    local p pair
    REPLY="$1"
    for pair in ${PRODUCT_RENAMED_VARIABLES:-}; do
        [ "${pair%%=*}" != "$1" ] || { REPLY="${PRODUCT_PREFIX}_${pair#*=}"; return 0; }
    done
    for p in ${PRODUCT_EARLIER_PREFIXES:-}; do
        case "$1" in "$p"_*) REPLY="${PRODUCT_PREFIX}_${1#"$p"_}"; return 0 ;; esac
    done
}

# product_unset NAME...: each (without its prefix) unset under every name it
# has had. Unset under today's alone, a takeover in what this starts would
# bring it back from an earlier one.
product_unset() {
    local name p pair
    for name in "$@"; do
        unset "${PRODUCT_PREFIX}_$name"
        for p in ${PRODUCT_EARLIER_PREFIXES:-}; do unset "${p}_$name"; done
        for pair in ${PRODUCT_RENAMED_VARIABLES:-}; do [ "${pair#*=}" != "$name" ] || unset "${pair%%=*}"; done
    done
}

# product_mirror: what is set under today's name and is handed on under an
# earlier one (the table's handed list) exported under that as well, where
# it is not: before starting what may hold a script written then (a coding
# agent, a pack's install step, a build).
product_mirror() {
    local old p n pair
    for old in ${PRODUCT_HANDED_VARIABLES:-}; do
        n=""
        for p in ${PRODUCT_EARLIER_PREFIXES:-}; do
            case "$old" in "$p"_*) n="${old#"$p"_}" ;; esac
        done
        for pair in ${PRODUCT_RENAMED_VARIABLES:-}; do [ "${pair%%=*}" != "$old" ] || n="${pair#*=}"; done
        [ -n "$n" ] || continue
        n="${PRODUCT_PREFIX}_$n"
        [ -z "${!n+x}" ] || [ -n "${!old+x}" ] || export "$old=${!n}"
    done
}
