// conventions/eslint.config.mjs - ESLint rules for TypeScript, JavaScript, and React; check.py maps each to its rule ID.
import hooks from "eslint-plugin-react-hooks";
import ts from "typescript-eslint";


// A test may cast, and may trust a value it just made
const TESTS = ["**/*.{test,spec}.*", "**/{e2e,test,tests,a11y,layout,chaos}/**"];

export default [
  {
    files: ["**/*.{js,mjs,cjs,ts,tsx,mts}"],
    languageOptions: { parser: ts.parser, parserOptions: { ecmaFeatures: { jsx: true } } },
    linterOptions: { reportUnusedDisableDirectives: "off" },
    plugins: { "@typescript-eslint": ts.plugin, "react-hooks": hooks },
    rules: {
      "@typescript-eslint/naming-convention": ["warn",
        { selector: "typeLike", format: ["PascalCase"] },
        { selector: "function", format: ["camelCase", "PascalCase"] },
        { selector: "variable", format: ["camelCase", "PascalCase", "UPPER_CASE"], leadingUnderscore: "allow", filter: { regex: "^__", match: false } }],
      "@typescript-eslint/no-explicit-any": "warn",
      "@typescript-eslint/no-non-null-assertion": "warn",
      "@typescript-eslint/no-unused-vars": ["warn", { argsIgnorePattern: "^_", varsIgnorePattern: "^_", caughtErrors: "none", ignoreRestSiblings: true }],
      "no-empty": "warn",
      "no-var": "warn",
      "prefer-const": "warn",
      "react-hooks/exhaustive-deps": "warn",
      "react-hooks/rules-of-hooks": "warn",
    },
  },
  {
    files: TESTS,
    rules: { "@typescript-eslint/no-explicit-any": "off", "@typescript-eslint/no-non-null-assertion": "off", "react-hooks/rules-of-hooks": "off" },
  },
];
