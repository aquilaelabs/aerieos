#!/usr/bin/env bash
# aerie tests preflight: the suites and checks a change touches, run before a
# push. Sourced by bb, which keeps the rest of the CLI; a file of its own
# under the rule growth, the first verb moved out of bb whole.
#
# Preflight: the suites a change touches, picked by
# the code map from the files that changed, run before a push with the
# checks the house rules name. Never picked by hand again: the one
# suite skipped before a push this month was the one that would have
# caught it. The files: the branch against its base, plus the working
# tree; or --files given outright; --dry only prints the plan.

# Each flake onto its bug as it happens: the check it failed
# and what it waited for, noted on the open bug whose title names the suite,
# or filed when none does, so the next session finds the sighting where it
# looks and not only in this gate's scroll.
flakes_to_bugs() {
    local ff="${AERIE_REPO:-$PWD}/.bb-map/flakes.tsv" bl s b said commit
    bl="$(mktemp)"
    bash "$0" bug list > "$bl" 2>/dev/null || { rm -f "$bl"; return 0; }
    commit="$(git rev-parse --short HEAD 2>/dev/null || true)"
    for s in "$@"; do
        said="$(python3 "$AERIE_LIB/flakes.py" said --file "$ff" --commit "$commit" "$s" 2>/dev/null)" || continue
        b="$(python3 "$AERIE_LIB/flakes.py" bug-for --bugs "$bl" "$s" 2>/dev/null || true)"
        if [ -n "$b" ]; then
            bash "$0" bug note "$b" "$said" > /dev/null 2>&1 && printf '  NOTE  %s flaked: noted on %s\n' "$s" "$b"
        else
            b="$(bash "$0" bug add "test/$s.mjs fails under a whole gate's load and passes alone: $said" --sev low \
                    --area "test/$s.mjs" --repro "aerie tests preflight${commit:+ at $commit}; aerie dashboard test $s --loaded runs it under that load on demand" \
                    --reproduces sometimes 2>/dev/null | sed -n 's/^filed \(B[0-9]*\):.*/\1/p')"
            [ -z "$b" ] || printf '  NOTE  %s flaked: filed %s\n' "$s" "$b"
        fi
    done
    rm -f "$bl"
}

# The gate's one tree: a copy of the working tree as it stands when the gate
# starts, with git's own record of it (a worktree at HEAD, then every file
# the tree has changed, added or dropped since), printed as its path. The
# unit tier, the suites and the rules' checks all read this copy, so a gate
# judges one tree: an edit made while it runs reaches none of them. Before
# it, the unit tier read the working tree at the start and lint, voice and
# spelling read it at the end, forty minutes on, and a gate was failed for
# an edit nobody had committed. Nothing where the tree is no git
# repository: the gate then reads the tree itself, as it did.
gate_copy() {
    local repo="$1" d
    git -C "$repo" rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 1
    # What a gate that was cut left registered and is gone from disk.
    git -C "$repo" worktree prune >/dev/null 2>&1 || true
    d="$(mktemp -d "${TMPDIR:-/tmp}/bb-gatetree.XXXXXX")" || return 1
    if ! git -C "$repo" worktree add --detach -q "$d/tree" HEAD >/dev/null 2>&1; then
        rm -rf "$d"; return 1
    fi
    { git -C "$repo" diff --name-only -z --diff-filter=d HEAD
      git -C "$repo" ls-files -z -o --exclude-standard; } > "$d/changed" 2>/dev/null
    if [ -s "$d/changed" ]; then
        # tar says 1 for a file that changed under it, and the copy is whole.
        { tar -C "$repo" --null -T "$d/changed" -cf - --warning=no-file-changed 2>/dev/null || [ $? -eq 1 ]; } \
            | tar -C "$d/tree" -xf - || { gate_copy_gone "$repo" "$d/tree"; return 1; }
    fi
    git -C "$repo" diff --name-only -z --diff-filter=D HEAD 2>/dev/null | (cd "$d/tree" && xargs -0 -r rm -f --)
    # The code map and the covered run the plan was read from: ignored by
    # git, and what a suite's order and a unit test of the map read.
    [ ! -d "$repo/.bb-map" ] || cp -r "$repo/.bb-map" "$d/tree/" 2>/dev/null || true
    rm -f "$d/changed"
    printf '%s' "$d/tree"
}

# gate_copy_gone REPO COPY: the copy taken away, and git's record of it.
gate_copy_gone() {
    local repo="$1" copy="$2"
    case "$copy" in */bb-gatetree.??????/tree) ;; *) return 0 ;; esac
    git -C "$repo" worktree remove --force "$copy" >/dev/null 2>&1 || true
    rm -rf "${copy%/tree}"
    git -C "$repo" worktree prune >/dev/null 2>&1 || true
}

cmd_tests_preflight() {
    local dry="" base="" files=() f suites=() checks=() all_dash="" own=() mapped=() named=""
    # harness: the suites' own library or runner changed, so every suite
    # runs; whole: the change itself reaches every suite (server.py with no
    # covered run to place it by). touched: what the change reaches by
    # itself, kept when every suite runs only for the harness.
    local harness="" whole="" harness_only="" touched=()
    while [ $# -gt 0 ]; do
        case "$1" in
            --dry) dry=1; shift ;;
            --base) base="$2"; shift 2 ;;
            --files) shift; named=1; while [ $# -gt 0 ] && [ "${1#--}" = "$1" ]; do files+=("$1"); shift; done ;;
            *) die "aerie tests preflight [--dry] [--base REF] [--files F...]" ;;
        esac
    done
    if [ "${#files[@]}" -eq 0 ]; then
        git rev-parse --git-dir >/dev/null 2>&1 || die "not in a git tree: aerie tests preflight --files F... names the files instead"
        local defaulted=""
        if [ -z "$base" ]; then
            # What the branch has pushed: a push adds what is
            # past it, and measured from origin/main a long branch was every
            # file it ever touched and every suite on every gate. A branch
            # never pushed is measured from main. A whole gate still comes
            # before a release (CI runs every suite on its tag) and whenever
            # the harness changes.
            base="$(git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null)" || base=""
            [ -n "$base" ] || base="$(git rev-parse --verify -q origin/main >/dev/null 2>&1 && echo origin/main || echo main)"
            defaulted=1
        fi
        local mb; mb="$(git merge-base "$base" HEAD 2>/dev/null || echo "$base")"
        while IFS= read -r f; do [ -n "$f" ] && files+=("$f"); done < <(
            { git diff --name-only "$mb" HEAD; git status --porcelain -z | tr '\0' '\n' | sed -E 's/^.{3}//'; } | sort -u)
        # The base is the branch's by default, which on a long branch is
        # every file it ever touched and the whole suite every time:
        # said here, with the narrower measure beside it, so
        # a session proving one change knows the flag exists.
        log "preflight: $(printf '%s' "${#files[@]}") file(s) changed since $base ($(git rev-parse --short "$mb"))$(
            [ -n "$defaulted" ] && [ "${#files[@]}" -gt 20 ] && printf '%s' "; --base HEAD measures the working tree alone, --base HEAD~1 the last commit with it")"
    fi
    [ "${#files[@]}" -gt 0 ] || { log "nothing changed: nothing to run"; return 0; }
    # A branch with commits and no changelog line: a dev build's notes would
    # say nothing a person would see (v0.9.0-dev.4818, 2 Nov), so it is
    # said here, where the push is decided, not on the release page.
    if [ -n "${mb:-}" ] && [ "$(git rev-list --count "${mb:-}..HEAD" 2>/dev/null || echo 0)" -gt 0 ] \
            && git diff --quiet "${mb:-}" HEAD -- CHANGELOG.md 2>/dev/null; then
        log "preflight: no changelog line since $base: a dev build cut from this would say nothing a person would see (aerie changelog add \"...\" --cat NAME)"
    fi
    # The suites, from the map. The harness's own lib.mjs and run.sh are
    # every suite, which every suite runs on. A changed SUITE is itself
    # and nothing more: what it names is what it asks of the page and the
    # server, which it cannot change, and the map added every suite naming
    # the same endpoint, 27 for one change to roles.mjs. The rest
    # is measured by the covered run when there is one (aerie map affected):
    # the functions the changed lines fall in and
    # the suites that reached them, so a change to one handler in
    # server.py is that handler's suites and not, as it was, all 49 for
    # 25 minutes; a changed function no covered run has seen falls back
    # to the file's answer, and in server.py to every suite. Without a
    # covered run, the file's answer as before, server.py meaning all.
    local by="" mb_ref="${mb:-HEAD}"
    for f in "${files[@]}"; do
        case "$f" in
            scripts/dashboard/test/lib.mjs|scripts/dashboard/test/run.sh) all_dash=1; harness=1 ;;
            # Named outright (--files), there are no changed lines to place
            # it by, and server.py whole is every suite.
            scripts/dashboard/server.py) [ -z "$named" ] && [ -f "${AERIE_REPO:-$PWD}/.bb-map/coverage.json" ] && mapped+=("$f") || { all_dash=1; whole=1; } ;;
            scripts/dashboard/test/*.mjs) own+=("$(basename "$f" .mjs)") ;;
            # The unit tier runs every one of these first, whatever changed;
            # handed to the map, a changed one came back as a browser suite
            # the harness has no file for.
            scripts/dashboard/unit/*) ;;
            *) mapped+=("$f") ;;
        esac
    done
    if [ -n "$whole" ] || { [ -n "$all_dash" ] && [ -z "$harness" ]; }; then
        suites=(ALL)
    else
        suites=("${own[@]}")
        if [ "${#mapped[@]}" -gt 0 ]; then
            # Files named with --files are asked of the map whole: coverage
            # picks suites by the lines a change touched, and a file named
            # outright may have none changed, which placed no suite at all.
            if [ -z "$named" ] && [ -f "${AERIE_REPO:-$PWD}/.bb-map/coverage.json" ]; then
                by=coverage
                while IFS= read -r f; do
                    [ -n "$f" ] && case " ${suites[*]:-} " in *" $f "*) ;; *) suites+=("$f") ;; esac
                done < <(cmd_map affected --base "$mb_ref" --names "${mapped[@]}")
                case " ${suites[*]} " in *" ALL "*) suites=(ALL) ;; esac
            else
                # Said, since a suite the map misses is one the gate never
                # runs, and the gate still says clean.
                printf '%s\n' "suites: planned by the map's reading alone$([ -n "$named" ] && echo ' (files named outright)' || echo ': no covered run on record, which a whole gate or aerie tests coverage makes')" >&2
                while IFS= read -r f; do
                    [ -n "$f" ] && case " ${suites[*]:-} " in *" $f "*) ;; *) suites+=("$f") ;; esac
                done < <(cmd_map suites "${mapped[@]}" --names)
            fi
        fi
    fi
    # ...and a suite that names a changed file outright, by its name in the
    # suite's own source: the map indexes code, so a file a suite reads
    # (config/toolchains.json, which toolchains.mjs holds bb's tool case
    # against) or a bb library it drives (scripts/lib/sdk.sh) placed no
    # suite, and a change to either went out on a gate that never ran the
    # one suite that checks it.
    if [ "${suites[*]:-}" != ALL ]; then
        local named
        for f in "${files[@]}"; do
            # Prose is named everywhere and checked by lint and voice. A file a
            # unit test names as well is a suite's too where a suite names it:
            # skipping it for the unit tier's sake planned no suite for a change
            # to config/toolchains.json alone, which toolchains.mjs and
            # plugins.mjs check, and the gate said clean.
            case "$f" in scripts/dashboard/test/*|scripts/dashboard/unit/*|*.md|*.txt) continue ;; esac
            while IFS= read -r named; do
                [ -n "$named" ] || continue
                named="$(basename "$named" .mjs)"
                # codemap.mjs names files only as what it hands this planner,
                # never reading them: it is planned by the planner's own files.
                case "$named" in lab-*|_*|codemap) continue ;; esac
                case " ${suites[*]:-} " in *" $named "*) ;; *) suites+=("$named") ;; esac
            done < <(grep -lF -- "$(basename "$f")" "${AERIE_REPO:-$PWD}"/scripts/dashboard/test/*.mjs 2>/dev/null || true)
        done
        # A state migration, or what runs them, is the upgrade suite's: it
        # starts every release's /config snapshot on this build, and a new
        # migration's file is named by no suite.
        for f in "${files[@]}"; do
            case "$f" in
                scripts/dashboard/statemigrations/*|scripts/dashboard/stateversion.py|scripts/dashboard/statefile.py)
                    case " ${suites[*]:-} " in *" upgrade "*) ;; *) suites+=(upgrade) ;; esac ;;
            esac
        done
    fi
    # Only what the harness has a file for: the map counts a python unit
    # file (test_x.py) as a test, rightly for other projects, and named
    # unit/test_token_keep.py for a change to bbapi.py, which the harness
    # then failed as a suite it could not find. The unit tier above
    # already runs every one of those.
    if [ "${suites[*]:-}" != ALL ] && [ "${#suites[@]}" -gt 0 ]; then
        local kept=() s
        for s in "${suites[@]}"; do
            [ -f "${AERIE_REPO:-$PWD}/scripts/dashboard/test/${s}.mjs" ] && kept+=("$s")
        done
        suites=("${kept[@]}")
    fi
    # The harness itself changed: every suite runs, and what the change
    # reaches by itself is kept beside that. A flake fails the gate in a
    # suite the change touches; where every suite runs only
    # because the library or the runner under them changed, a flake in one
    # of the others is recorded and named and does not
    # (four gates in a row each flaked on a different three or four of
    # fifty, and no harness change could be pushed until a whole run had
    # none).
    if [ -n "$harness" ]; then
        if [ "${suites[*]:-}" != ALL ]; then
            touched=("${suites[@]}")
            harness_only=1
        fi
        suites=(ALL)
    fi
    # The checks the house rules ask for before handing back.
    # design is uniform.mjs whole, about four minutes. It runs when a file
    # that carries style changed (the stylesheet lives in index.html, the
    # textures in static/, the language in docs/design-language.md, the
    # measures in uniform.mjs), since no function map sees a CSS rule. For
    # script and python, the covered run already says whether uniform reaches
    # the changed functions and puts it in the suites when it does: 16 of 20
    # commits paid the whole of uniform on top of one suite, 9 of them with
    # no style changed (30 Sep). Without a covered run, as before.
    # Which checks there are is this repository's own rules': a
    # repository with no rule called lint is not failed for lacking one.
    local have_checks c2
    # Rules that could not be read end the plan with the reason: it ended
    # with none, between two lines of its own.
    # A check held to its rule's files (`touched:`) is planned only where
    # the change touches one of them.
    have_checks="$(bash "$0" rules check --names --touched "${files[@]}" 2>&1)" \
        || die "the checks could not be planned, since this repository's rules could not be read: ${have_checks:-no reason was given}"
    have_checks=" $(printf '%s' "$have_checks" | tr '\n' ' ') "
    checks=()
    for c2 in $have_checks; do
        case "$c2" in design|patch|patch-*) ;; *) checks+=("$c2") ;; esac
    done
    local cov_ok=""; [ -f "${AERIE_REPO:-$PWD}/.bb-map/coverage.json" ] && cov_ok=1
    case "$have_checks" in *" design "*)
        for f in "${files[@]}"; do
            case "$f" in
                scripts/dashboard/index.html|scripts/dashboard/*.css|scripts/dashboard/static/*|docs/design-language.md|scripts/dashboard/test/uniform*.mjs)
                    checks+=(design); break ;;
                scripts/dashboard/*) [ -n "$cov_ok" ] || { checks+=(design); break; } ;;
            esac
        done ;;
    esac
    # The design check is uniform's three parts, a, b and c, run among the
    # suites rather than after them: as the rule's check it was part a
    # alone, leaving the contrast in each scheme, the phone pass and the
    # dialogs unchecked, and it ran by itself once the suites were done; the
    # stylesheets (page-*.css since 16 Nov) set it off at all only through
    # the line above, since no map sees a CSS rule.
    if [[ " ${checks[*]} " == *" design "* ]] && [ "${suites[*]:-}" != ALL ]; then
        local u
        for u in uniform uniform-b uniform-c; do
            case " ${suites[*]:-} " in *" $u "*) ;; *) suites+=("$u") ;; esac
        done
    fi
    printf '  files:   %s\n' "${files[*]}"
    printf '  suites:  %s\n' "${suites[*]:-none}"
    [ -z "$harness_only" ] || printf '  flakes:  every suite runs because the harness changed; one fails the gate only in %s\n' "${touched[*]:-none of them (the change touches no suite by itself)}"
    printf '  checks:  %s\n' "${checks[*]:-none: no rule here carries a check}"
    # The account, when the covered run chose: which function and which
    # drawn thing named each suite, and what fell back to a file.
    [ -z "$by" ] || cmd_map affected --base "$mb_ref" "${mapped[@]}" | sed 's/^/  /'
    # Code the map could place with no suite is a hole in the map, not a
    # clean change: named, and the verdict is not clean.
    # ...unless the unit tier runs it: a unit file that names the changed
    # file is one that loads or runs it (the provisioner's helper, a bb
    # library), and that tier runs first below. Said, so the plan shows what
    # stands in for a suite.
    local unplaced=() units="${AERIE_REPO:-$PWD}/scripts/dashboard/unit" by_unit
    if [ "${#suites[@]}" -eq 0 ]; then
        for f in "${files[@]}"; do
            case "$f" in
                *.md|*.txt|*.json|*.png) ;;
                scripts/dashboard/unit/*) ;;
                scripts/*|nodes/*)
                    by_unit="$(grep -lF -- "$(basename "$f")" "$units"/test_*.py 2>/dev/null | xargs -r -n1 basename | tr '\n' ' ' || true)"
                    if [ -n "$by_unit" ]; then printf '  unit:    %s is run by %s\n' "$f" "${by_unit% }"
                    else unplaced+=("$f"); fi ;;
            esac
        done
    fi
    [ "${#unplaced[@]}" -eq 0 ] || printf '  WARN: no suite reaches %s: the map could not place it, so this is not a clean verdict; aerie map suites FILE says what it knows (B280)\n' "${unplaced[*]}"
    # A patch line's own rules: on a branch working toward
    # X.Y.Z with Z above 0, the house rules named patch say what a patch may
    # not change, and a file this branch changed under one fails the gate.
    local br pline=""
    br="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
    if [ -n "$br" ] && [ "$br" != HEAD ]; then
        pline="$(git config "branch.$br.bbline" 2>/dev/null || true)"
        [ -n "$pline" ] || pline="$(printf '%s' "$br" | grep -oE '[0-9]+\.[0-9]+\.[0-9]+$' || true)"
    fi
    local patch_line=""
    case "$pline" in *.*.0|"") ;; *) patch_line=1; printf '  patch:   %s is a patch line, so its own rules are checked\n' "$pline" ;; esac
    [ -z "$dry" ] || return 0
    # Not cmd_dashboard test, which execs the harness and would end this
    # verb before its checks: the harness is run as a child here.
    # One tree for the whole gate (gate_copy): what follows reads the copy,
    # and writes what it keeps (the run's log, the seconds each took, the
    # covered run) to the tree the gate was asked for.
    local repo="${AERIE_REPO:-$PWD}" tree self
    self="$(readlink -f "$0" 2>/dev/null || printf '%s' "$0")"
    if tree="$(gate_copy "$repo")" && [ -n "$tree" ]; then
        printf '  tree:    %s, a copy made now: the unit tier, the suites and the checks all read it, and an edit meanwhile reaches none of them\n' "$tree"
    else
        tree="$repo"
    fi
    # ...and a verb of aerie's run inside any of them (a rule's check, a test
    # of the map) is about the copy too: it finds the tree by this.
    export AERIE_REPO="$tree"
    local rc=0 here="$tree/scripts/dashboard/test/run.sh"
    # What ran before the run's log is opened, kept to be written into it in
    # the shape aerie tests last reads (a gate that failed only here
    # read back as every suite passed).
    local before_log=()
    if [ -n "$patch_line" ]; then
        printf '== patch: what a patch release may not change\n'
        bash "$0" rules check --patch "${files[@]}" || { rc=1; before_log+=("[$PRODUCT_SAY] == patch-rules ==" "FAIL  a rule a patch release keeps" "0 passed, 1 failed"); }
    fi
    # The unit tier first: seconds, and a failure there is a failure of the
    # rule itself, so it is said before any browser suite starts. A red unit
    # still lets the suites run, so one gate says everything that is wrong.
    local unit="$tree/scripts/dashboard/unit"
    if [ -d "$unit" ]; then
        # Across the cores, as aerie tests unit runs it (unitpar.py): one
        # process a core, each module dealt by the seconds it last took. In
        # one process the tier was minutes of a gate that is otherwise idle
        # while it runs.
        printf '== unit: scripts/dashboard/unit, across the cores\n'
        local unit_out; unit_out="$(mktemp)"
        if python3 "$AERIE_LIB/unitpar.py" "$unit" "$repo/.bb-map/unit-times.tsv" \
                "${AERIE_TEST_WORKERS:-$(nproc 2>/dev/null || echo 1)}" 2>&1 | tee "$unit_out"; then
            printf '  PASS  unit (exit 0)\n'
            before_log+=("[$PRODUCT_SAY] == unit ==" "1 passed, 0 failed")
        else
            printf '  FAIL  unit\n'; rc=1
            local named
            mapfile -t named < <(sed -n 's/^\(FAIL\|ERROR\): \([^ ]*\) (\(.*\))$/FAIL  \3/p' "$unit_out" | sort -u | head -40)
            [ "${#named[@]}" -gt 0 ] || named=("FAIL  the unit tier (its output above names what)")
            before_log+=("[$PRODUCT_SAY] == unit ==" "${named[@]}" "0 passed, ${#named[@]} failed")
        fi
        rm -f "$unit_out"
    fi
    [ -x "$here" ] || here=/opt/aerieos/scripts/dashboard/test/run.sh
    # A gate's verdict is on the change, never on a kept world: its server
    # is the keep's own copy and holds what probes left in it.
    export AERIE_TEST_FRESH=1
    # Kept whole in the same log aerie tests run writes, so aerie tests log prints
    # this run when it was the last: a flake named only in the terminal's
    # scroll was gone with the scroll.
    local rl="$repo/.bb-test-run.log"
    printf '[%s] preflight over %s, %s: %s\n' "$PRODUCT_SAY" "$base" "$(date '+%d %b %H:%M')" "${suites[*]:-nothing}" > "$rl" 2>/dev/null || rl=/dev/null
    [ "${#before_log[@]}" -eq 0 ] || printf '%s\n' "${before_log[@]}" >> "$rl" 2>/dev/null || true
    # As conditions, so set -e and pipefail read a failed suite as rc=1
    # rather than ending this verb before its checks.
    # The suites on the project's test node when its settings name one:
    # the plan is this tree's (git here), the run is there.
    local tproj away=""
    tproj="$(project_here 2>/dev/null || true)"
    if [ -n "$tproj" ] && tests_go_away "$tproj"; then away=1; fi
    if [ "${suites[*]:-}" = ALL ]; then
        # A whole run is run with the counters in and merged after, so the
        # covered run the next preflight measures by is never older than
        # the last whole gate.
        if [ -n "$away" ]; then
            if AERIE_REPO="$repo" AERIE_COVERAGE=1 tests_away_run "$tproj" 2>&1 | tee -a "$rl"; then :; else rc=1; fi
        elif AERIE_COVERAGE=1 AERIE_TEST_ORIGIN="$repo" AERIE_TEST_WAIT_LOCK="${AERIE_TEST_WAIT_LOCK:-1200}" bash "$here" 2>&1 | tee -a "$rl"; then :; else rc=1; fi
        AERIE_REPO="$repo" cmd_map coverage 2>&1 | head -1 | tee -a "$rl"
    elif [ "${#suites[@]}" -gt 0 ]; then
        # A run that holds the lock (the hand-back hook's own check) is
        # waited for, twenty minutes at most, rather than ending this gate
        # having run nothing.
        if [ -n "$away" ]; then
            if AERIE_REPO="$repo" tests_away_run "$tproj" "${suites[@]}" 2>&1 | tee -a "$rl"; then :; else rc=1; fi
        elif AERIE_TEST_ORIGIN="$repo" AERIE_TEST_WAIT_LOCK="${AERIE_TEST_WAIT_LOCK:-1200}" bash "$here" "${suites[@]}" 2>&1 | tee -a "$rl"; then :; else rc=1; fi
    fi
    [ "${#unplaced[@]}" -eq 0 ] || rc=1
    # A flake in a suite this gate ran fails it.
    # The harness calls a suite flaky when it failed in the run and
    # passed run again, and exits 0; a gate runs the suites the change
    # touches, so one of them flaking is the change's to settle before a
    # push, where a release's tag still counts it as passed.
    local flk="" flk_all=""
    [ "$rl" = /dev/null ] || flk="$(python3 "$AERIE_LIB/flakes.py" of-log "$rl" 2>/dev/null || true)"
    flk_all="$flk"
    if [ -n "$flk" ] && [ -n "$harness_only" ]; then
        local fk="" fo="" x
        for x in $flk; do
            case " ${touched[*]:-} " in *" $x "*) fk="$fk $x" ;; *) fo="$fo $x" ;; esac
        done
        [ -z "$fo" ] || printf '  NOTE  flaky, recorded and not failed:%s. Every suite ran because the harness itself changed, and the change touches none of these by itself; aerie tests flakes counts them\n' "$fo" | tee -a "$rl"
        flk="${fk# }"
    fi
    if [ -n "$flk" ]; then
        printf '  FAIL  flaky in this gate: %s. Each failed in the run and passed when run again, and a gate runs the suites the change touches: aerie dashboard test SUITE runs one by itself, aerie tests flakes says how often each has flaked\n' "$flk" | tee -a "$rl"
        rc=1
    fi
    # shellcheck disable=SC2086  # suite names, no spaces of their own
    [ -z "$flk_all" ] || AERIE_REPO="$repo" flakes_to_bugs $flk_all 2>&1 | tee -a "$rl"
    local c
    for c in "${checks[@]}"; do
        # design is uniform's three parts, already in the run when they are
        # listed (above, whenever design is), or when every suite ran
        if [ "$c" = design ]; then
            case " ${suites[*]:-} " in *" ALL "*) continue ;; esac
            case " ${suites[*]:-} " in *" uniform "*) case " ${suites[*]} " in *" uniform-b "*) case " ${suites[*]} " in *" uniform-c "*) continue ;; esac ;; esac ;; esac
        fi
        # In the gate's copy: a rule's check is run in the tree it is run from.
        if (cd "$tree" && AERIE_PROJECT="${tproj:-$(basename "$repo")}" bash "$self" rules check "$c") 2>&1 | tee -a "$rl"; then :; else rc=1; fi
    done
    # A run refused for another one holding the lock ran no suite at all,
    # which "something above failed" did not say: a gate cut for a new ask
    # can leave a worker holding it for a minute.
    if [ "$rc" != 0 ] && grep -q "another dashboard test run is going" "$rl" 2>/dev/null; then
        warn "preflight: no suite ran: $(grep -m1 -o 'another dashboard test run is going ([^)]*)' "$rl"). Wait for it to end, then run this again"
        gate_copy_gone "$repo" "$tree"
        export AERIE_REPO="$repo"
        return 1
    fi
    # The copy is taken away with the verdict; one a cut gate left is
    # dropped from git's record by the next gate, and from /tmp by aerie tidy.
    gate_copy_gone "$repo" "$tree"
    export AERIE_REPO="$repo"
    [ "$rc" = 0 ] && log "preflight: clean" || warn "preflight: something above failed"
    return "$rc"
}
