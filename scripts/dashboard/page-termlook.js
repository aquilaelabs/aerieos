// How a person's terminals look: the colors a scheme names, and their own
// size, cursor and changes over it (Profile, Your terminal). One file for
// both of the terminals AerieOS draws, the dock's (page-term.js) and the one
// on a page of its own (terminal.html), so a look saved is the look of each.
//
// Pure declarations: nothing runs at load.

"use strict";

// A terminal's colors by name, the choices prefs.py's
// TERM_SCHEMES names: Default the plain dark ground, Dashboard the page's
// own scheme, and the tints a person gives a project to know it by. Literal
// here as a terminal's palette is: these are what the program's own
// colors are drawn on, not the page's surfaces.
const TERM_SCHEMES = {
  default: {background: "#2b2b2b"},
  amber: {background: "#2a2110", foreground: "#f3e6c8", cursor: "#f0b44c"},
  blue: {background: "#121c2c", foreground: "#dbe6f5", cursor: "#6ea8fe"},
  green: {background: "#122417", foreground: "#d8f0dc", cursor: "#5fd27a"},
  light: {background: "#fafafa", foreground: "#24292f", cursor: "#24292f", selectionBackground: "#c8d7f0",
          black: "#24292f", white: "#6e7781", brightWhite: "#8c959f"},
  red: {background: "#2c1416", foreground: "#f5dcdc", cursor: "#ff6b6b"},
};

// What every scheme is laid over: xterm's own ground and the Tango ANSI
// colors it ships, so a scheme names only what it changes and every color
// has a value to show and to change.
const TERM_BASE = {background: "#2b2b2b", foreground: "#e6e6e6", cursor: "#e6e6e6", selectionBackground: "#5a5a5a",
  black: "#2e3436", red: "#cc0000", green: "#4e9a06", yellow: "#c4a000", blue: "#3465a4", magenta: "#75507b",
  cyan: "#06989a", white: "#d3d7cf", brightBlack: "#555753", brightRed: "#ef2929", brightGreen: "#8ae234",
  brightYellow: "#fce94f", brightBlue: "#729fcf", brightMagenta: "#ad7fa8", brightCyan: "#34e2e2", brightWhite: "#eeeeec"};
// Each color as a person reads it, in the order the Profile lays them out:
// the four of the terminal itself, then the eight ANSI colors and their
// bright halves (users.py TERM_COLORS).
const TERM_COLOR_NAMES = [["background", "Ground"], ["foreground", "Text"], ["cursor", "Cursor"], ["selectionBackground", "Selection"],
  ["black", "Black"], ["red", "Red"], ["green", "Green"], ["yellow", "Yellow"], ["blue", "Blue"], ["magenta", "Magenta"], ["cyan", "Cyan"], ["white", "White"],
  ["brightBlack", "Bright black"], ["brightRed", "Bright red"], ["brightGreen", "Bright green"], ["brightYellow", "Bright yellow"],
  ["brightBlue", "Bright blue"], ["brightMagenta", "Bright magenta"], ["brightCyan", "Bright cyan"], ["brightWhite", "Bright white"]];

// A scheme's whole palette: the base, the preset over it, and this
// person's own changes to that preset over both. The dashboard's is read off
// the page as it is now (what draws one draws it again when that changes), and on
// its light half has the colors Light has for a light ground.
function termPalette(scheme, mine){
  const root = document.documentElement, css = getComputedStyle(root);
  const preset = scheme === "dashboard"
    ? {...(root.dataset.mode === "light" ? TERM_SCHEMES.light : {}), background: css.getPropertyValue("--bg").trim(), foreground: css.getPropertyValue("--ink").trim(),
       cursor: css.getPropertyValue("--accent").trim()}
    : TERM_SCHEMES[scheme] || TERM_SCHEMES.default;
  return {...TERM_BASE, ...preset, ...(mine || {})};
}

// A look as Profile saves it, as the options a terminal is drawn with.
function termLookOf(look){
  const scheme = look?.scheme || "default";
  const theme = termPalette(scheme, (look?.colors || {})[scheme]);
  return {fontSize: look?.size || 13, cursorStyle: look?.cursor || "block", cursorBlink: look?.blink !== false, theme};
}
