// conventions/stylelint.config.mjs - Stylelint rules for CSS; check.py maps each to its rule ID.

import { selectorSpecificity } from "@csstools/selector-specificity";
import parse from "postcss-selector-parser";
import stylelint from "stylelint";

// `!important` holds where it has to beat everything: print, reduced motion, and what the page hides
const forced = stylelint.createPlugin("neon1/no-important", (on) => (root, result) => {
  if (!on) return;
  root.walkDecls((declaration) => {
    if (!declaration.important) return;
    for (let at = declaration.parent; at; at = at.parent) {
      if (at.type === "atrule" && /\bprint\b|prefers-reduced-motion/.test(at.params)) return;
      if (at.type === "rule" && /\[hidden\]/.test(at.selector)) return;
    }
    stylelint.utils.report({ ruleName: "neon1/no-important", result, node: declaration, message: "!important" });
  });
});

// An icon drawn in a stylesheet is a copy of one a shared package already holds; a token may define it
const drawn = stylelint.createPlugin("neon1/no-drawn-icon", (on) => (root, result) => {
  if (!on) return;
  root.walkDecls((declaration) => {
    if (declaration.prop.startsWith("--") || !/data:image\/svg\+xml/i.test(declaration.value)) return;
    stylelint.utils.report({ ruleName: "neon1/no-drawn-icon", result, node: declaration, message: "icon drawn here" });
  });
});

const PAINT = new Set(["color", "background", "background-color", "border-color", "fill", "stroke"]);
const PRESSED = /^(\.(armed|on|active|open|selected|pressed|current)|:checked|\[aria-(pressed|expanded|current|selected|checked)\b.*)$/;
const outranks = (a, b) => a.a - b.a || a.b - b.b || a.c - b.c;

// What the last part of a selector says: the classes it names, whether it hovers, which pressed states it needs or leaves out
function subject(selector) {
  const nodes = selector.nodes.slice(selector.nodes.findLastIndex((node) => node.type === "combinator") + 1);
  const words = nodes.map((node) => String(node).trim());
  const states = words.filter((word) => PRESSED.test(word));
  return {
    names: words.filter((word) => word.startsWith(".") && !PRESSED.test(word)),
    hover: words.includes(":hover"),
    states,
    skips: nodes.filter((node) => node.value === ":not").flatMap((node) => node.nodes.map((inner) => String(inner).trim())),
  };
}

// A pressed control keeps its own colors under the pointer: its rule has to outrank the hover rule, or hover has to leave it out
const hover = stylelint.createPlugin("neon1/hover-under-pressed", (on) => (root, result) => {
  if (!on) return;
  const hovers = [];
  const presses = [];
  let place = 0;
  root.walkRules((rule) => {
    place += 1;
    if (!/:hover|\.|\[aria-|:checked/.test(rule.selector) || rule.parent?.name?.endsWith("keyframes")) return;
    const paints = new Map(rule.nodes.filter((node) => node.type === "decl" && PAINT.has(node.prop)).map((node) => [node.prop.replace("background-color", "background"), node.value]));
    if (!paints.size) return;
    parse((tree) => tree.each((selector) => {
      const found = { ...subject(selector), rule, paints, place, weight: selectorSpecificity(selector) };
      if (found.hover && !found.states.length) hovers.push(found);
      if (found.states.length) presses.push(found);
    })).processSync(rule.selector);
  });
  for (const hovered of hovers) {
    const mine = presses.filter((press) => press.names.length && press.names.every((name) => hovered.names.includes(name)) && !press.states.some((state) => hovered.skips.includes(state)));
    const beaten = [...hovered.paints].some(([paint, value]) => {
      const same = mine.filter((press) => press.paints.has(paint));
      return same.length && same.every((press) => press.paints.get(paint) !== value && (outranks(hovered.weight, press.weight) || hovered.place - press.place) > 0);
    });
    if (beaten) stylelint.utils.report({ ruleName: "neon1/hover-under-pressed", result, node: hovered.rule, message: "hover repaints a pressed control" });
  }
});

export default {
  plugins: [forced, drawn, hover],
  rules: {
    "color-no-hex": true,
    "media-feature-range-notation": "context",
    "neon1/hover-under-pressed": true,
    "neon1/no-drawn-icon": true,
    "neon1/no-important": true,
    "no-duplicate-selectors": true,
    "selector-class-pattern": "^[a-z][a-z0-9]*(-{1,2}[a-z0-9]+)*$",
    "selector-max-id": 0,
  },
};
