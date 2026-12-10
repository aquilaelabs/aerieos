# Makers' icons

A pack's card in the Library wears its maker's own icon only where that
maker's brand terms allow it there. Every other card keeps the glyph of
its kind. This file is the record of each icon the tree carries: where the
file came from, the terms it is used under and the passage that decided
it, so the next person can read the same page again.

A shipped toolchain's row in `config/toolchains.json` names its file here
(`icon`), `tools/packs-export.py --write` copies it beside the pack's
manifest under `packs/official`, and `--check` holds the two to each other.
The controller serves a shipped row's icon from this folder. A coding
agent's pack keeps its own icon in its folder under `packs/agents`.

What each maker asks to be shown is a line of the pack's `terms`, which its
page in the Library draws.

## android.svg

Used by `android-tools` and the six `android:*` rows.

- Source: https://developer.android.com/static/images/brand/android-head_flat.svg
- Terms: https://developer.android.com/distribute/marketing-tools/brand-guidelines
- Deciding passage: "The green Android robot can be reproduced and/or
  modified as long as the following Creative Commons attribution line is
  included in the creative". The Android wordmark and custom typeface may
  not be used without written agreement.
- Conditions: the attribution line as the page gives it, "The Android robot
  is reproduced or modified from work created and shared by Google and used
  according to terms described in the Creative Commons 3.0 Attribution
  License."; the robot head only, never the wordmark; "Android is a
  trademark of Google LLC." where the name is used.
- Changed here: a `viewBox` of its own width and height (`0 0 152 89`), so
  it scales in a card. Nothing else.

## python.svg

Used by `python`.

- Source: https://s3.dualstack.us-east-2.amazonaws.com/pythondotorg-assets/media/files/python-logo-only.svg
  (the file linked from https://www.python.org/community/logos/)
- Terms: https://www.python.org/psf/trademarks/
- Deciding passage: "stating accurately that software ... contains the
  Python programming language, is always allowed. In those cases, you may
  use the word 'Python' or the unaltered logos to indicate this, without
  our prior approval. This is true both for non-commercial and commercial
  uses."
- Conditions: unaltered; a TM symbol beside the logo ("must always be
  included with the logo"; the file itself carries none); the statement
  "'Python' and the Python logos are trademarks or registered trademarks of
  the Python Software Foundation". Python's icon and not uv's: the entry
  installs uv and a Python that uv manages, and Astral publishes no terms
  for its logo.
- Changed here: a `viewBox` of its own width and height. The file gives
  them in points (83.371017pt by 101.00108pt), which is 111.16136 by
  134.66811 of the units its artwork is drawn in, so the `viewBox` is
  `0 0 111.16136 134.66811`. Nothing else.

## zig.svg

Used by `zig`.

- Source: https://raw.githubusercontent.com/ziglang/logo/master/zig-mark.svg
- Terms: https://github.com/ziglang/logo/blob/master/README.md
- Deciding passage: "Official Zig Project Logo. Licensed under the
  Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)." No trademark
  policy published by the Zig Software Foundation was found.
- Conditions: credit and a link to the license; unmodified. The repository
  is archived (read-only) and still the official source.
- Changed here: nothing.

## packs/agents/open/icon.svg

Used by the coding agent `open` (OpenCode).

- Source: https://opencode.ai/brand/files/opencode-logo-light-square.svg
- Terms: https://opencode.ai/brand
- Deciding passage: the brand page offers the logo "for app icons, avatars
  and other small spaces"; "OpenCode and the OpenCode logo are trademarks of
  Anomaly. Do not use them to suggest that Anomaly endorses or sponsors you,
  in your product or company name, or on merchandise without permission."
- Conditions: no recoloring, no words beside the logo, clear space of two
  strokes on every side; the light file on light backgrounds, and
  `opencode-logo-dark-square.svg` on dark ones. OpenCode itself is under
  the MIT license.
- Changed here: nothing.
