# The scanners

AerieOS runs its own static analysis stack on each node that holds
spaces, from the **Scanners** page. The Scanners are a service: Install on
their card under Services in the Library puts them on a node, and Open on
their row under Services on the Installed page opens the page, as Configure
on a node's scanners row in the Containers page's System section does.
Nothing is scanned on the controller and nothing of the controller's is
mounted on a node: each node runs the scanners over the spaces whose node
it is and sends what they found up to the controller over the agent's own
API, where the Analysis page, each space's Analysis view and `aerie findings`
read it ([building.md](building.md#static-analysis-reports)).

| Scanner | What it finds |
|---|---|
| Semgrep | bugs and risky patterns in the code, from the registry's curated rules |
| Trivy | vulnerable dependencies in lock files, secrets committed to a tree, misconfigured Dockerfiles and compose files |
| mobsfscan | the Android and iOS source Semgrep's general rules miss |

## What it needs

Docker on the node, which every node that runs builds has. Each scanner is
a one-shot container that lives only while it runs; the images and their
rule and vulnerability caches stay on the node between runs.

## Set it up

1. **Deploy.** The page lists every node. Press **Deploy** on a node that
   holds spaces, or the bar's **Deploy on N nodes** for all of them at
   once: the controller writes the compose space to the node (the three
   scanners as services, each the image this AerieOS names by its digest)
   and the node pulls the images, a job on the Jobs page. A node that hosts
   containers only holds no space and is not offered.
2. **Schedule.** One timetable runs every node's scanners: daily, weekly
   (Sundays at 4:00, the default) or monthly at 4:00, or a cron line of your
   own under Custom, picked and kept with **Save** (**Revert** puts it
   back). **Turn on** starts it; **Run now on every node** runs
   it once, and each node's section has **Run now** for that node alone. A
   run is one job per node, one at a time there; one missed while the
   controller was down runs once when it is back, said as late.
3. **Read what they found.** Each run writes one SARIF per scanner on the
   node and sends it up as it finishes; the Analysis page shows it on its
   next look, grouped by space, and `aerie findings history` says what
   changed between runs. A run that fails is on the bell with its log.

A space is scanned on its node, never on its extra nodes, so nothing is
scanned twice; a space moved to another node is scanned there next run.
The page's last section, **Not covered**, lists each space no scanner
reaches, with why: no node, a node that hosts containers only, or a node
with no scanners deployed.

## Keeping them current

Each scanner is an image with the tool already in it, named by its tag and
the digest of what is pulled: nothing is installed at a scan, and a node
runs exactly the images it was pinned to when it was deployed. Nothing
asks a registry what is newest. A newer scanner arrives with an update of
AerieOS, whose entry for the scanners then names another image: a node
behind it says so in its section and on the bell, with the version and
the first digits of the digest it would move to, and **Update** pins the
node to those images and pulls them. **Remove** takes the scanners off a
node, with their images and caches, and forgets the reports it sent.

## Answering a finding

A finding that is not a problem is answered in the code, beside it, with
the reason: `# nosemgrep: RULE-ID (why this is safe)` on the flagged line
for Semgrep. The stack never runs Semgrep with its suppressions turned off,
and AerieOS drops a finding the code marks this way, so the reason lives
with the line it is about and the Analysis page keeps to what is open.

## A scanner of your own, on the host

A scanner you run yourself can still hand AerieOS its SARIF this
release: `SCANNER_REPORTS_PATH` (deprecated in 0.9.0 and removed in the
release after) names a folder on the host, mounted read-only at `/reports`
and read beside what the nodes send up. Reports must be SARIF 2.1.0, their
paths naming each space's directory.
