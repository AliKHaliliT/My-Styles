import js from "@eslint/js"
import jsdoc from "eslint-plugin-jsdoc"
import reactHooks from "eslint-plugin-react-hooks"
import reactRefresh from "eslint-plugin-react-refresh"
import sonarjs from "eslint-plugin-sonarjs"
import globals from "globals"
import tseslint from "typescript-eslint"

/**
 * The layer rule, enforced rather than reviewed.
 *
 * Each entry names a layer and the layers it may not reach, and a layer cut into
 * slices names itself as well, because one slice never imports another of its own
 * layer. Cross-slice imports always travel through the "@/" alias, which is what
 * makes them checkable here; a slice's own files use relative paths and are
 * untouched by these patterns.
 */
const LAYERS = [
  { files: ["src/app/**"], forbid: [] },
  { files: ["src/pages/**"], forbid: ["app"], sliced: "pages" },
  { files: ["src/features/**"], forbid: ["app", "pages"], sliced: "features" },
  { files: ["src/entities/**"], forbid: ["app", "pages", "features"], sliced: "entities" },
  { files: ["src/shared/**"], forbid: ["app", "pages", "features", "entities"] },
]

// Inside a sliced layer the alias to that layer is another slice's door, since a
// slice reaches its own files by relative path, so the alias is refused whole,
// one pattern covering the layer and every path under it.
const sideways = (layer) => ({
  group: [`@/${layer}`],
  message: `Slices of one layer never import each other: this slice may not reach @/${layer}.`,
})

// A slice is entered through its index.ts, so reaching past one is its own
// violation. Suites are exempt by design and never match these globs.
const DEEP_IMPORT = {
  group: ["@/entities/*/*", "@/features/*/*", "@/pages/*/*", "@/shared/*/*"],
  message: "Enter a slice through its index.ts, not by reaching inside it.",
}

// The pretend backend stands outside the stack, so inside src only the
// bootstrap may wire it in; a final override below exempts that one file.
const MOCKS_IMPORT = {
  group: ["@/mocks", "@/mocks/**"],
  message: "Only the bootstrap and the tests may import the mock backend.",
}

// The environment is read only through shared/config. The selector travels by name, because a
// later block that adds a selector for some files replaces this rule's list whole for them.
const ENV_READ = {
  selector: "MemberExpression[object.meta.name='import'][object.property.name='meta'][property.name='env']",
  message: "Read the environment through shared/config, never import.meta.env directly.",
}

// A handler of the pretend backend waits by the mock library's own clock, delay() with no
// argument, a realistic wait in a browser and next to nothing under Node. A wait written out,
// a number or a name that holds one, is paid by every suite that asks the backend. Decision
// 0155 carries the measurement and decision 0156 the refusal.
const HANDLER_WAIT = {
  selector: "CallExpression[arguments.length>0]:matches([callee.name='delay'], [callee.property.name='delay'])",
  message: "A handler waits by delay() with no argument, the mock library's own clock; a wait written out is paid by every suite that asks the backend.",
}

// One rule per layer: ESLint's later config wins for a matching file, so the
// directional patterns and the deep-import pattern have to travel together.
const layerRules = LAYERS.map(({ files, forbid, sliced }) => ({
  files,
  rules: {
    "no-restricted-imports": [
      "error",
      {
        patterns: [
          ...forbid.map((layer) => ({
            group: [`@/${layer}`, `@/${layer}/**`],
            message: `Imports point downward only: this layer may not reach @/${layer}.`,
          })),
          ...(sliced === undefined ? [] : [sideways(sliced)]),
          DEEP_IMPORT,
          MOCKS_IMPORT,
        ],
      },
    ],
  },
}))

export default tseslint.config(
  { ignores: ["dist", "public"] },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [
      js.configs.recommended,
      ...tseslint.configs.recommended,
      reactHooks.configs.flat["recommended-latest"],
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      ecmaVersion: 2022,
      globals: globals.browser,
    },
    rules: {
      // Where the choice of string delimiter is free, it is double quotes; switching is
      // only for avoiding escapes. Core rules carry this until ESLint 10 retires them,
      // at which point the same two move to the @stylistic plugin.
      quotes: ["error", "double", { avoidEscape: true }],
      "jsx-quotes": ["error", "prefer-double"],
      // Nothing prints from product code or its suites. A diagnostic surfaces as a typed error
      // at the boundary, and the scripts, which are .mjs and lint under their own block, keep
      // console because their output is their purpose.
      "no-console": "error",
      // A comment that defers work with a marker is debt carried in the tree instead of in
      // STATE.md, so the four markers the rulebook's Prose section names are refused anywhere.
      "no-warning-comments": ["error", { terms: ["todo", "fixme", "xxx", "hack"], location: "anywhere" }],
      // The environment is read only through shared/config, and all HTTP goes through
      // shared/api's request; both rules are checked here, with the two homes excepted below.
      "no-restricted-syntax": ["error", ENV_READ],
      "no-restricted-globals": [
        "error",
        { name: "fetch", message: "All HTTP goes through shared/api's request." },
      ],
    },
  },
  {
    files: ["src/shared/config/**", "src/shared/api/**", "vite.config.ts"],
    rules: {
      "no-restricted-syntax": "off",
      "no-restricted-globals": "off",
    },
  },
  {
    // The pretend backend's handlers keep the rule above and gain one of their own.
    files: ["src/mocks/**"],
    rules: {
      "no-restricted-syntax": ["error", ENV_READ, HANDLER_WAIT],
    },
  },
  {
    // The suite that proves the loopback refusal takes the raw fetch entrance the rule above closes
    // to product code, because that refusal is what stands behind the rule; no other suite may.
    files: ["tests/src/mocks/node.test.ts"],
    rules: {
      "no-restricted-globals": "off",
    },
  },
  {
    // Every export carries a doc comment; the one-sentence minimum is the convention in
    // the rulebook's code-level section. Suites are exempt by the same rule that keeps them
    // outside the every-export requirement, and they live outside src anyway. Where a comment
    // documents parameters, the names must be the signature's, which a machine can decide.
    files: ["src/**/*.{ts,tsx}"],
    plugins: { jsdoc },
    rules: {
      "jsdoc/check-param-names": ["error", { checkDestructured: false }],
      "jsdoc/require-jsdoc": [
        "error",
        {
          publicOnly: true,
          require: {
            ClassDeclaration: true,
            FunctionDeclaration: true,
          },
          contexts: [
            "ExportNamedDeclaration > VariableDeclaration",
            "ExportDefaultDeclaration > ArrowFunctionExpression",
            "ExportNamedDeclaration > TSInterfaceDeclaration",
            "ExportNamedDeclaration > TSTypeAliasDeclaration",
          ],
        },
      ],
    },
  },
  {
    // A local assigned and then immediately returned is a name that says nothing the
    // function's own name did not; inline it. Names that explain an expression stay
    // legal and welcome. Decision 0022 carries the line between the two.
    files: ["src/**/*.{ts,tsx}", "tests/**/*.{ts,tsx}"],
    plugins: { sonarjs },
    rules: {
      "sonarjs/prefer-immediate-return": "error",
    },
  },
  {
    // The mechanical half of security, the part that needs no threat model to judge.
    // Every rule here fires on a construct that is wrong whoever the attacker is, so
    // none of them asks this template to guess at a threat model it does not have.
    // Decision 0024 carries why the rest of the security vocabulary stays out.
    //
    // The three warnings are advice rather than law. Each guesses from the shape of a
    // string or a pattern and cannot decide its own question, so it may not gate; it
    // hands review a candidate instead. Decision 0025 carries the principle, and the
    // agent guide states what a warning obliges. Warnings are read and answered, never
    // suppressed to make a run look clean.
    files: ["src/**/*.{ts,tsx}", "tests/**/*.{ts,tsx}"],
    plugins: { sonarjs },
    rules: {
      "no-eval": "error",
      "no-implied-eval": "error",
      "no-new-func": "error",
      "no-script-url": "error",
      "sonarjs/code-eval": "error",
      "sonarjs/no-hardcoded-passwords": "warn",
      "sonarjs/no-hardcoded-secrets": "warn",
      "sonarjs/slow-regex": "warn",
      "sonarjs/no-clear-text-protocols": "error",
      "sonarjs/pseudo-random": "error",
      "sonarjs/no-weak-cipher": "error",
      "sonarjs/no-weak-keys": "error",
      "sonarjs/hashing": "error",
      "sonarjs/insecure-cookie": "error",
      "sonarjs/no-intrusive-permissions": "error",
    },
  },
  {
    // The three function-shape limits, gated because a count decides itself: ten paths
    // through a function, five nested blocks, fifty statements. Decision 0054 carries why
    // these three and why ten. The audit script is held to them like everything else.
    files: ["src/**/*.{ts,tsx}", "tests/**/*.{ts,tsx}", "scripts/**/*.mjs"],
    rules: {
      complexity: ["error", 10],
      "max-depth": ["error", 5],
      "max-statements": ["error", 50],
    },
  },
  ...layerRules,
  {
    files: ["src/app/main.tsx"],
    rules: {
      "no-restricted-imports": ["error", { patterns: [DEEP_IMPORT] }],
    },
  },
)
