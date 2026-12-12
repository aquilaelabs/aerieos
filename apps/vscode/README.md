# AerieOS for VS Code

Open an AerieOS project in VS Code without mounting a share, see what a
coding agent's session (Claude, ChatGPT or Copilot) changes as it saves, and
work in that session's terminal from a VS Code panel. You use it as your own AerieOS account. The controller
decides what the account may do on every request, so the extension can do
nothing the dashboard would not let you do.

## Before you start

Every project you are on opens, as far as your roles' **File access** on it
goes: a role with Write opens it read and write, one with Read opens it
read-only, and a role without File access does not open it. A project's
owner can close it to editors in the project's settings, under **File
access**, and a choice made for a person on that list narrows what their
roles give. A project locked against you opens read-only and says why; an
archived one is listed last.

## Install

Download `aerieos-vscode-VERSION.vsix` from the project's Artifacts tab,
or from `dist/` in the AerieOS repository. Then, in VS Code, open the
Extensions view, open the **…** menu and choose **Install from VSIX…**.

## Use

- **AerieOS: Sign In**: enter the controller's address (as you open the
  dashboard), your AerieOS name and your password, and the code your
  authenticator app shows if your account has two-factor sign-in. The
  password is not kept: it is traded once for a token of this editor's
  own, kept in VS Code's secret storage. The editor is listed under your
  devices on your Profile, where Sign out ends it, and changing your
  password signs it out. Its token opens the files of the spaces you may
  open and your agents' sessions there, and nothing else of the dashboard.
- **AerieOS: Open Project**: pick a project. It opens as a folder named
  `aerieos:/PROJECT`. A read-only project opens read-only.
- **AerieOS: Open Agent Session**: pick a project, then one of the coding
  agents the controller has: your session of that agent on the project, in a terminal
  panel, started if it is not running. This is the same terminal the
  dashboard opens, and the same rules decide whether you may type into it;
  an agent not installed or not signed in on the project's node says so
  there, and is signed in from the dashboard's Installed page. Closing the
  panel leaves the session running; End on the dashboard stops it.
- **AerieOS: Search Project Files**: search the project's files on the
  controller, then open a match.
- **AerieOS: Sign Out**: ends this editor's sign-in, here and on the
  controller.

When the session saves a file you have open, the editor reloads it. If you
save over a file that changed after you opened it, the save is refused, and
VS Code offers to compare the two versions so that neither side is lost.

`.git` is never served, because its config can hold a token. Git stays in
the session or in the notebook's Git view.

## Limits

- Language features run on your machine against files fetched one at a
  time, so they work less well on large projects.
- The Source Control view does not show the project.
- A file over 20 MB does not open.
- Changes are not followed in a project of more than 50,000 files.
