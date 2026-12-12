# Data and privacy

AerieOS is software you run yourself. Everything it keeps stays on your
controller and your nodes, and there is no usage reporting and no account
with us. One thing is told to AerieOS's authors, unless you switch it off:
which release an install runs, as a count ([below](#the-count)). This page
says what an install keeps about the people who use it, what it contacts on
their behalf, and how to remove it, so whoever runs one can tell their own
users.

## What an install keeps

On the controller, in its state directory (`/config`):

- **Accounts**: each person's sign-in name, full name, email address and git
  identity (what their commits carry), their roles, and their password as a
  salted PBKDF2 hash, never the password itself.
- **Devices signed in**: for each device an account
  pairs, its name, its kind and when it was paired and last seen.
- **The audit log**: when, who, what was done and to what, with a digest of
  the request rather than the request itself, so a token or an environment
  typed into a form is not kept in it.
- **Every space's notebook**: its roadmap, bugs, house rules, design,
  wiki, memories and chat, with who wrote each entry.
- **Notifications** each account was shown, and **problem reports** sessions
  filed about AerieOS itself (`aerie report`), both cleared from the
  dashboard. Reports pass through redaction before they are kept.
- **Node records**: each node's name, address and what it reported about
  itself.

On the spaces share and the nodes:

- **Each space's files**, and its copy on the node it builds on.
- **The coding agents' own records**: each account's sign-in to each agent
  (Claude Code, Codex CLI, Copilot CLI) on each node, kept on that node and
  used only by that account's sessions, and the transcripts each agent writes
  of each session, under that account's own home (Claude Code's on the
  share).
- **Toolchains** installed into each node's store.

What it does not keep: AerieOS writes no log of requests, so it holds no
record of the addresses people sign in from or of the pages they open.

## What it contacts

Only when something is used, and only from your own machines:

- **The agent's company**, through its agent: a Claude session sends the
  code and text it works with to Anthropic, a ChatGPT session to OpenAI and
  a Copilot session to GitHub, each under that person's own account and that
  company's terms, which they accept when they sign in to it.
- **GitHub and the container registries**, to check for newer images and
  apps, and **the git hosts** you add spaces from.
- **Each toolchain's vendor**, when one is installed or checked for updates.
- **Cloudflare's API**, only if you turn on the controller's outside tunnel.
- **AerieOS's own site**, in two ways. It is asked first where the
  releases, a release's files and the vetted catalog are, and answers each
  ask with the address on GitHub where that is kept, so that those can move
  without cutting an install off; it is sent nothing but the name of what
  is asked for (a release's tag and a file's name), keeps no line of these
  asks, and GitHub is asked by its own name when the site does not answer.
  And it is asked for the count below, unless that is switched off.

## The count

So that its authors know how many installs a release reaches, and whether
an update came up, a controller asks one address on `aerieos.org`:

- once a week, with the release it runs and its edition (AerieOS, a
  controller on a Linux machine, or Aerie Workshop);
- once on its first start on a release, with the release it came from;
- once where an update did not come up and the machine went back, with the
  release that did not come up.

That is all that is sent: no name, no id, nothing of its people, spaces or
machines, and nothing is read back. The site keeps one line for each ask
(when, which of the three, the releases and the edition), and its authors
see the lines as counts. The address an ask comes from reaches the site as
any request's does and is not kept: the counter writes none, and the
server in front of it keeps no log of requests. Nothing ties two asks to
one install.

**Count this install**, under Controller settings, Update checks, switches
it off, and then nothing is asked. First run says the same before Finish,
and an install's very first ask waits a day, on a new install and on one
updated from a release that did not count, so whoever runs it can switch
it off before anything is asked.

## Removing it

An administrator removes an account on the Users page, and a space, with
its notebook and files, by deleting it and purging it from the trash.
Notifications and problem reports are cleared from the dashboard. A
person's sign-in to an agent is removed by signing out on the
Installed page. The
whole install is removed by deleting the controller's `/config`, the
spaces share and each node's store.

## If you run AerieOS for other people

The data above is yours as the operator: you decide who has an account,
which spaces they see and what an agent may do, and any duty to tell the
people you give accounts to how their data is handled is yours. This page is
meant as the basis for that notice. An AerieOS that is reachable from the
internet holds the same data, so it also needs the care any service holding
accounts and source code does: HTTPS, strong passwords and timely updates.
