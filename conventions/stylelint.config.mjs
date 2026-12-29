// conventions/stylelint.config.mjs - Stylelint rules for CSS; check.py maps each to its rule ID.

export default {
  rules: {
    "color-no-hex": true,
    "declaration-no-important": true,
    "media-feature-range-notation": "context",
    "no-duplicate-selectors": true,
    "selector-class-pattern": "^[a-z][a-z0-9]*(-{1,2}[a-z0-9]+)*$",
    "selector-max-id": 0,
  },
};
