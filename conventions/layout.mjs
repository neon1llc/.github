// conventions/layout.mjs - Finds layout that is patched instead of owned, across every stylesheet a page loads together.
// Usage: node layout.mjs REPO FILE...   prints [{ rule, file, line }]
//
// CSS-11: one selector is given the same layout property twice, so the first never shows and the next change edits the wrong one.
//         Stylelint sees one file and whole selector lists; this sees each selector of a list, in every file.
// CSS-12: a gap, margin, or padding is typed as a length instead of a step of the spacing scale.

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import postcss from "postcss";

const SIDES = ["top", "right", "bottom", "left"];
const sides = (name) => SIDES.map((side) => `${name}-${side}`);
// What each shorthand sets, so `margin` hides an earlier `margin-top`
const SETS = {
  margin: sides("margin"),
  "margin-inline": ["margin-left", "margin-right"],
  "margin-block": ["margin-top", "margin-bottom"],
  padding: sides("padding"),
  "padding-inline": ["padding-left", "padding-right"],
  "padding-block": ["padding-top", "padding-bottom"],
  inset: SIDES,
  gap: ["row-gap", "column-gap"],
};
const LAYOUT = /^(display|gap|row-gap|column-gap|grid-(template|auto|area|row|column)[a-z-]*|flex(-[a-z]+)?|(align|justify|place)-[a-z]+|order|position|inset|top|right|bottom|left|(margin|padding)(-[a-z]+)*)$/;
const SPACE = /^(gap|row-gap|column-gap|(margin|padding)(-[a-z]+)*)$/;
// Two pixels or less is a hairline or an optical nudge
const TYPED = /(?<![\w.-])-?(\d*\.?\d+)(px|r?em)\b/g;

const [root, ...files] = process.argv.slice(2);
const found = [], last = new Map();
const together = (a, b) => `${dirname(a)}/`.startsWith(`${dirname(b)}/`) || `${dirname(b)}/`.startsWith(`${dirname(a)}/`);

for (const file of files) {
  const sheet = postcss.parse(readFileSync(join(root, file), "utf8"));
  sheet.walkRules((rule) => {
    const where = [];
    for (let at = rule.parent; at && at.type !== "root"; at = at.parent) where.unshift(at.type === "atrule" ? `@${at.name} ${at.params}` : at.selector);
    if (where.some((at) => /^@(-\w+-)?keyframes/.test(at))) return;
    const own = rule.nodes.filter((node) => node.type === "decl" && LAYOUT.test(node.prop));
    for (const { prop, value, source } of own) {
      // A fallback inside var() is the scale's business
      const typed = [...value.replace(/var\([^()]*\)/g, "").matchAll(TYPED)].some(([, size, unit]) => Number(size) * (unit === "px" ? 1 : 16) > 2);
      if (SPACE.test(prop) && typed) found.push({ rule: "CSS-12", file, line: source.start.line });
    }
    for (const selector of rule.selectors) {
      const name = [...where, selector.replace(/\s+/g, " ")].join(" | ");
      const now = new Map();
      for (const { prop, important, source } of own) for (const part of SETS[prop] ?? [prop]) now.set(part, { file, line: source.start.line, important, rule });
      for (const [part, here] of now) {
        const before = last.get(name)?.get(part);
        // One rule for several things, then a narrower rule for one of them, is a base and its variant
        const variant = before && before.rule !== rule && rule.selectors.length < before.rule.selectors.length;
        if (before && !variant && before.important === here.important && together(before.file, file)) found.push({ rule: "CSS-11", file: before.file, line: before.line });
      }
      last.set(name, new Map([...(last.get(name) ?? []), ...now]));
    }
  });
}
// One declaration that several later rules hide, or that hides four sides, is one miss
console.log(JSON.stringify([...new Map(found.map((miss) => [Object.values(miss).join(" "), miss])).values()]));
