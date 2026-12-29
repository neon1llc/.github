// conventions/stylelint.config.mjs - Stylelint rules for CSS; check.py maps each to its rule ID.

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

export default {
  plugins: [forced],
  rules: {
    "color-no-hex": true,
    "media-feature-range-notation": "context",
    "neon1/no-important": true,
    "no-duplicate-selectors": true,
    "selector-class-pattern": "^[a-z][a-z0-9]*(-{1,2}[a-z0-9]+)*$",
    "selector-max-id": 0,
  },
};
