// List the breaks of a JavaScript module's check code, one point at a time, for scripts/break_points.py.
//
// The tool that breaks the family's checks reads Python itself and asks this file for a check written in
// JavaScript. A break is one replacement of one span of the file's bytes. The kinds are the tool's own nine:
//
//   constant     a number one higher, true and false exchanged
//   element      one member dropped from an array or one property from an object
//   pattern      one point of a regular expression: an alternative, a class member, a bound, an anchor,
//                a lookaround, or a quantifier that allows one occurrence fewer or more
//   argument     the first two arguments of a call swapped
//   branch       a comparison turned to its neighbor or its opposite, a condition negated
//   condition    one operand of an and or an or ignored, the fallback of a ?? dropped
//   side-effect  a statement that only acts taken out
//   return       the returned value replaced by the empty value of its own shape, or by undefined
//   guard        a check that refuses, returns early or skips taken out
//
// Check code is what the module's own run reaches: the statements at its top level and every function, class
// and constant they name, through the names those name in turn. A declaration nothing reaches is not broken,
// since no run can show a break of it.
//
// Usage: node scripts/break_points_js.mjs FILE          print the breaks of FILE as JSON, offsets in UTF-8 bytes
//        node scripts/break_points_js.mjs --selftest    prove the lister on texts of its own making
//
// The parser is the client seat's own development dependency, read from Helm/node_modules, so the seat's
// packages are installed before this file is asked.
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { basename, join } from "node:path";
import { fileURLToPath } from "node:url";

const ts = createRequire(new URL("../Helm/package.json", import.meta.url))("typescript");
const TOP = "top level";

/** Where the escape that starts at a backslash ends. */
function escapeEnd(pattern, at) {
  const following = pattern[at + 1];
  if (following === "x") return at + 4;
  if (following === "u") return pattern[at + 2] === "{" ? pattern.indexOf("}", at) + 1 : at + 6;
  if (following === "c") return at + 3;
  if ((following === "p" || following === "P") && pattern[at + 2] === "{") return pattern.indexOf("}", at) + 1;
  return at + 2;
}

/** Where a group's body begins and whether the group looks around, for a group that opens at a position: a plain one, one that looks ahead or behind, one with a name, and one that is not kept, with flags of its own or none. */
function groupOpening(pattern, at) {
  const rest = pattern.slice(at);
  const opening = /^\((?:\?<?[=!]|\?<[^>]*>|\?[a-z-]*:)?/.exec(rest)[0];
  return { body: at + opening.length, look: /[=!]/.test(opening) };
}

/** Where the member of a character class that starts at a position ends, a range taken whole. */
function memberEnd(pattern, at) {
  const past = (from) => (pattern[from] === "\\" ? escapeEnd(pattern, from) : from + 1);
  const end = past(at);
  return pattern[end] === "-" && pattern[end + 1] !== "]" ? past(end + 1) : end;
}

/** The points of one character class that opens at a position, and where the class ends. */
function classPoints(pattern, at) {
  const points = [];
  const members = [];
  let j = pattern[at + 1] === "^" ? at + 2 : at + 1;
  while (pattern[j] !== "]") {
    const end = memberEnd(pattern, j);
    members.push([j, end]);
    j = end;
  }
  if (members.length >= 2) {
    for (const [a, b] of members) points.push([a, b, "", `class member ${JSON.stringify(pattern.slice(a, b))} dropped from ${JSON.stringify(pattern.slice(at, j + 1))}`]);
  }
  return { points, end: j + 1 };
}

/** The points of one bound that opens at a position, and where it ends, or nothing where the brace is no bound. */
function boundPoints(pattern, at) {
  const found = /^\{(\d+)(?:,(\d*))?\}/.exec(pattern.slice(at));
  if (!found) return null;
  const low = Number(found[1]);
  const high = found[2];
  const end = at + found[0].length;
  const points = [];
  if (high === undefined) points.push([at, end, `{${low + 1}}`, `count ${found[0]} one higher`]);
  else {
    if (!high || low + 1 <= Number(high)) points.push([at, end, `{${low + 1},${high}}`, `lower bound of ${found[0]} one higher`]);
    if (low >= 1) points.push([at, end, `{${low - 1},${high}}`, `lower bound of ${found[0]} one lower`]);
    if (Number(high) - 1 >= Math.max(low, 1)) points.push([at, end, `{${low},${Number(high) - 1}}`, `upper bound of ${found[0]} one lower`]);
  }
  return { points, end };
}

/** The alternatives of one group as points, each dropped with the bar beside it. */
function alternativePoints(pattern, group, end) {
  if (!group.bars.length) return [];
  const edges = [group.start, ...group.bars.map((bar) => bar + 1)];
  const ends = [...group.bars, end];
  return edges.map((a, index) => {
    const b = ends[index];
    const span = index < group.bars.length ? [a, b + 1] : [a - 1, b];
    return [span[0], span[1], "", `alternative ${JSON.stringify(pattern.slice(a, b))} dropped`];
  });
}

// What each quantifier becomes, and what that lets the part before it do.
const QUANTIFIERS = { "+": ["*", "may be absent"], "*": ["+", "must be present"], "?": ["", "must be present"] };
// The step a walk over a pattern takes at each character that is more than itself.
const STEPS = new Map([["\\", "escape"], ["[", "members"], ["(", "opening"], [")", "closing"], ["|", "bar"], ["^", "anchor"], ["$", "anchor"], ["{", "bound"], ["+", "quantifier"], ["*", "quantifier"], ["?", "quantifier"]]);

/** One walk over a regular expression's source, which keeps each point it passes: [start, end, replacement, words]. */
class PatternWalk {
  constructor(pattern) {
    this.pattern = pattern;
    this.at = 0;
    this.points = [];
    this.groups = [{ start: 0, bars: [] }];
  }

  /** Every point of the pattern, whether or not the change compiles. */
  walk() {
    while (this.at < this.pattern.length) {
      const step = STEPS.get(this.pattern[this.at]);
      if (step) this[step]();
      else this.at += 1;
    }
    this.points.push(...alternativePoints(this.pattern, this.groups[0], this.pattern.length));
    return this.points;
  }

  /** An escape is passed whole, and one that asks for a word's edge is a point. */
  escape() {
    const { pattern, at } = this;
    if ("bB".includes(pattern[at + 1])) this.points.push([at, at + 2, "", `anchor \\${pattern[at + 1]} dropped`]);
    this.at = escapeEnd(pattern, at);
  }

  members() {
    const read = classPoints(this.pattern, this.at);
    this.points.push(...read.points);
    this.at = read.end;
  }

  opening() {
    const { body, look } = groupOpening(this.pattern, this.at);
    this.groups.push({ start: body, bars: [], open: this.at, look });
    this.at = body;
  }

  closing() {
    const { pattern, at } = this;
    const group = this.groups.pop();
    this.points.push(...alternativePoints(pattern, group, at));
    if (group.look) this.points.push([group.open, at + 1, "", `lookaround ${JSON.stringify(pattern.slice(group.open, at + 1))} dropped`]);
    this.at += 1;
  }

  bar() {
    this.groups[this.groups.length - 1].bars.push(this.at);
    this.at += 1;
  }

  anchor() {
    this.points.push([this.at, this.at + 1, "", `anchor ${this.pattern[this.at]} dropped`]);
    this.at += 1;
  }

  /** A brace that opens no bound is the character itself. */
  bound() {
    const read = boundPoints(this.pattern, this.at);
    if (!read) {
      this.at += 1;
      return;
    }
    this.points.push(...read.points);
    this.at = read.end;
    this.pastSuffix();
  }

  quantifier() {
    const { pattern, at } = this;
    const [replacement, words] = QUANTIFIERS[pattern[at]];
    this.points.push([at, at + 1, replacement, `quantifier ${pattern[at]} after ${JSON.stringify(pattern.slice(Math.max(0, at - 12), at))} changed, the part ${words}`]);
    this.at += 1;
    this.pastSuffix();
  }

  /** The mark that makes a quantifier lazy belongs to it and is no quantifier of its own. */
  pastSuffix() {
    if ("?+".includes(this.pattern[this.at])) this.at += 1;
  }
}

/** Every single-point change of a regular expression's source that still compiles: [start, end, replacement, words]. */
function regexPoints(pattern, flags) {
  return new PatternWalk(pattern).walk().filter(([a, b, replacement]) => {
    const changed = pattern.slice(0, a) + replacement + pattern.slice(b);
    if (changed === "") return false;
    try {
      new RegExp(changed, flags);
      return true;
    } catch {
      return false;
    }
  });
}

const FLIPS = new Map([
  [ts.SyntaxKind.EqualsEqualsEqualsToken, [["!==", "opposite"]]],
  [ts.SyntaxKind.ExclamationEqualsEqualsToken, [["===", "opposite"]]],
  [ts.SyntaxKind.EqualsEqualsToken, [["!=", "opposite"]]],
  [ts.SyntaxKind.ExclamationEqualsToken, [["==", "opposite"]]],
  [ts.SyntaxKind.LessThanToken, [["<=", "boundary"], [">=", "opposite"]]],
  [ts.SyntaxKind.LessThanEqualsToken, [["<", "boundary"], [">", "opposite"]]],
  [ts.SyntaxKind.GreaterThanToken, [[">=", "boundary"], ["<=", "opposite"]]],
  [ts.SyntaxKind.GreaterThanEqualsToken, [[">", "boundary"], ["<", "opposite"]]],
]);
const OWN_NEGATION = new Set([ts.SyntaxKind.EqualsEqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsEqualsToken, ts.SyntaxKind.EqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsToken]);
const EXITS = new Map([
  [ts.SyntaxKind.ReturnStatement, "return"],
  [ts.SyntaxKind.ThrowStatement, "throw"],
  [ts.SyntaxKind.ContinueStatement, "continue"],
  [ts.SyntaxKind.BreakStatement, "break"],
]);
// The methods whose answer has one shape whatever they are called on, so a return that ends in one has that shape.
const ANSWERS = new Map([
  ...["includes", "test", "has", "startsWith", "endsWith", "some", "every", "existsSync", "isDirectory", "isFile"].map((name) => [name, "false"]),
  ...["map", "filter", "flatMap", "split", "sort", "concat", "keys", "values", "entries", "matchAll", "readdirSync"].map((name) => [name, "[]"]),
  ...["join", "trim", "trimEnd", "trimStart", "replace", "replaceAll", "toLowerCase", "toUpperCase", "toString", "padStart", "padEnd", "repeat"].map((name) => [name, '""']),
  ...["indexOf", "lastIndexOf", "findIndex", "search"].map((name) => [name, "0"]),
]);
const COMPARES = new Set([...FLIPS.keys(), ts.SyntaxKind.InKeyword, ts.SyntaxKind.InstanceOfKeyword]);
const SUMS = new Set([ts.SyntaxKind.MinusToken, ts.SyntaxKind.AsteriskToken, ts.SyntaxKind.SlashToken, ts.SyntaxKind.PercentToken]);

/** Whether an expression is a condition turned round by a mark before it. */
const isNot = (node) => ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.ExclamationToken;

/** The empty value a sum, a comparison or a chain of conditions shows, a chain showing one only where both its sides show the same. */
function emptyOfBinary(node) {
  const operator = node.operatorToken.kind;
  if (COMPARES.has(operator)) return "false";
  if (SUMS.has(operator)) return "0";
  if (operator !== ts.SyntaxKind.AmpersandAmpersandToken && operator !== ts.SyntaxKind.BarBarToken) return "undefined";
  const sides = [emptyOf(node.left), emptyOf(node.right)];
  return sides[0] === sides[1] ? sides[0] : "undefined";
}

// Each shape an expression can show, with the empty value of that shape.
const EMPTIES = [
  [(node) => node.kind === ts.SyntaxKind.TrueKeyword || node.kind === ts.SyntaxKind.FalseKeyword, () => "false"],
  [isNot, () => "false"],
  [ts.isArrayLiteralExpression, () => "[]"],
  [ts.isObjectLiteralExpression, () => "{}"],
  [(node) => ts.isStringLiteralLike(node) || ts.isTemplateExpression(node), () => '""'],
  [ts.isNumericLiteral, () => "0"],
  [(node) => ts.isPropertyAccessExpression(node) && ["length", "size"].includes(node.name.text), () => "0"],
  [ts.isBinaryExpression, emptyOfBinary],
  [(node) => ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression), (node) => ANSWERS.get(node.expression.name.text) ?? "undefined"],
  [(node) => ts.isNewExpression(node) && ts.isIdentifier(node.expression) && ["Set", "Map"].includes(node.expression.text), (node) => `new ${node.expression.text}()`],
];

/** An expression without the brackets about it and the waits before it. */
function bared(expression) {
  let at = expression;
  while (ts.isParenthesizedExpression(at) || ts.isAwaitExpression(at)) at = at.expression;
  return at;
}

/** The empty value of the shape an expression shows, or undefined where it shows none. */
function emptyOf(expression) {
  const at = bared(expression);
  const shown = EMPTIES.find(([shows]) => shows(at));
  return shown ? shown[1](at) : "undefined";
}

/** The names a top-level statement declares: a function's, a class's, or each one a const, let or var binds. */
function declaredBy(statement) {
  if ((ts.isFunctionDeclaration(statement) || ts.isClassDeclaration(statement)) && statement.name) return [statement.name.text];
  if (!ts.isVariableStatement(statement)) return [];
  const names = [];
  const bind = (name) => {
    if (ts.isIdentifier(name)) names.push(name.text);
    else for (const element of name.elements) if (!ts.isOmittedExpression(element)) bind(element.name);
  };
  for (const declaration of statement.declarationList.declarations) bind(declaration.name);
  return names;
}

/** Every name written inside a node, which is at least every name the node reads. */
function namesIn(node) {
  const names = new Set();
  const visit = (inner) => {
    if (ts.isIdentifier(inner)) names.add(inner.text);
    ts.forEachChild(inner, visit);
  };
  visit(node);
  return names;
}

/** The top-level statements a module's own run reaches: every statement that declares nothing, and each declaration one of those names, through the names it names in turn. */
function reached(source) {
  const owners = new Map();
  for (const statement of source.statements) for (const name of declaredBy(statement)) owners.set(name, statement);
  const kept = new Set();
  const waiting = source.statements.filter((statement) => !ts.isImportDeclaration(statement) && declaredBy(statement).length === 0);
  while (waiting.length) {
    const statement = waiting.pop();
    if (kept.has(statement)) continue;
    kept.add(statement);
    for (const name of namesIn(statement)) if (owners.has(name)) waiting.push(owners.get(name));
  }
  return kept;
}

/** Whether a list is written to be taken apart and not to be built, the left side of an assignment. */
const isTarget = (node) => ts.isBinaryExpression(node.parent) && node.parent.left === node && node.parent.operatorToken.kind === ts.SyntaxKind.EqualsToken;

/** The one statement a branch holds, or nothing where it holds none or several. */
function onlyStatement(branch) {
  if (!ts.isBlock(branch)) return branch;
  return branch.statements.length === 1 ? branch.statements[0] : null;
}

/** Whether an expression that stands as a statement does something: a call, a construction, a deletion, a step up or down, or an assignment to a place outside a plain name, one that adds to a name among them. */
function acts(node) {
  if ([ts.isCallExpression, ts.isNewExpression, ts.isDeleteExpression, ts.isPostfixUnaryExpression].some((is) => is(node))) return true;
  if (ts.isPrefixUnaryExpression(node)) return node.operator === ts.SyntaxKind.PlusPlusToken || node.operator === ts.SyntaxKind.MinusMinusToken;
  if (!ts.isBinaryExpression(node)) return false;
  const operator = node.operatorToken.kind;
  if (operator < ts.SyntaxKind.FirstAssignment || operator > ts.SyntaxKind.LastAssignment) return false;
  return ts.isPropertyAccessExpression(node.left) || ts.isElementAccessExpression(node.left) || operator !== ts.SyntaxKind.EqualsToken;
}

// The part of the finder that reads each kind of node; a kind that is not here holds no point of its own.
const HANDLERS = new Map([
  [ts.SyntaxKind.NumericLiteral, "onNumber"],
  [ts.SyntaxKind.TrueKeyword, "onTruth"],
  [ts.SyntaxKind.FalseKeyword, "onTruth"],
  [ts.SyntaxKind.RegularExpressionLiteral, "onPattern"],
  [ts.SyntaxKind.ArrayLiteralExpression, "onArray"],
  [ts.SyntaxKind.ObjectLiteralExpression, "onObject"],
  [ts.SyntaxKind.CallExpression, "onCall"],
  [ts.SyntaxKind.NewExpression, "onCall"],
  [ts.SyntaxKind.BinaryExpression, "onBinary"],
  [ts.SyntaxKind.PrefixUnaryExpression, "onPrefix"],
  [ts.SyntaxKind.ConditionalExpression, "onConditional"],
  [ts.SyntaxKind.IfStatement, "onChoice"],
  [ts.SyntaxKind.WhileStatement, "onChoice"],
  [ts.SyntaxKind.DoStatement, "onChoice"],
  [ts.SyntaxKind.ReturnStatement, "onReturn"],
  [ts.SyntaxKind.ArrowFunction, "onArrow"],
  [ts.SyntaxKind.ThrowStatement, "onThrow"],
  [ts.SyntaxKind.ExpressionStatement, "onStatement"],
]);

/** One walk over a module's check code, which keeps each break it meets under the scope that holds it. */
class Finder {
  constructor(name, text) {
    this.name = name;
    this.text = text;
    this.source = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
    if (this.source.parseDiagnostics.length) throw new Error(`${name} does not parse: ${this.source.parseDiagnostics[0].messageText}`);
    this.found = [];
    // The exits an if statement guards, each already lost with its guard.
    this.guarded = new Set();
  }

  /** Every break of the statements the module's own run reaches, in the file's order. */
  run() {
    const kept = reached(this.source);
    for (const statement of this.source.statements) {
      if (!kept.has(statement)) continue;
      this.scope = declaredBy(statement)[0] ?? TOP;
      this.visit(statement);
    }
    return this.valid();
  }

  /** The breaks found, each once and each leaving a module that parses, with its span counted in bytes. */
  valid() {
    const { source, text } = this;
    const bytes = (position) => Buffer.byteLength(text.slice(0, position), "utf8");
    const seen = new Set();
    const listed = [];
    for (const one of this.found.sort((a, b) => a.node.getStart(source) - b.node.getStart(source) || a.start - b.start)) {
      const changed = text.slice(0, one.start) + one.new + text.slice(one.end);
      if (changed === text || seen.has(changed)) continue;
      if (ts.createSourceFile(this.name, changed, ts.ScriptTarget.Latest, false, ts.ScriptKind.JS).parseDiagnostics.length) continue;
      seen.add(changed);
      listed.push({ kind: one.kind, line: source.getLineAndCharacterOfPosition(one.node.getStart(source)).line + 1, start: bytes(one.start), end: bytes(one.end), new: one.new, note: one.note, scope: one.scope });
    }
    return listed;
  }

  words(node) {
    return node.getText(this.source);
  }

  short(node, limit = 90) {
    const flat = this.words(node).split(/\s+/).join(" ");
    return flat.length <= limit ? flat : `${flat.slice(0, limit - 3)}...`;
  }

  add(kind, node, start, end, replacement, note) {
    this.found.push({ kind, node, start, end, new: replacement, note, scope: this.scope });
  }

  /** Keep the break that puts something else in the place of one node whole. */
  replace(kind, owner, node, replacement, note) {
    this.add(kind, owner, node.getStart(this.source), node.getEnd(), replacement, note);
  }

  /** Drop one member of a list with the comma that goes with it. */
  dropListed(owner, members, index, note) {
    const member = members[index];
    let start = member.getStart(this.source);
    let end = member.getEnd();
    const after = /^\s*,[ \t]*/.exec(this.text.slice(end));
    if (after) end += after[0].length;
    else {
      const before = /,\s*$/.exec(this.text.slice(0, start));
      if (before) start -= before[0].length;
    }
    this.add("element", owner, start, end, "", note);
  }

  /** Turn a condition round, but for one whose own comparison or mark is turned round where it is read. */
  negate(owner, condition) {
    if (isNot(condition) || (ts.isBinaryExpression(condition) && OWN_NEGATION.has(condition.operatorToken.kind))) return;
    this.replace("branch", owner, condition, `!(${this.words(condition)})`, `the condition \`${this.short(condition)}\` negated`);
  }

  /** Give back the empty value of the shape an expression shows, or the other value where it already gives that; an arrow's body that opens with a brace is a block, so an empty object stands in brackets there. */
  returned(owner, expression) {
    let value = emptyOf(expression);
    if (this.words(bared(expression)) === value) value = { false: "true", 0: "1" }[value];
    const put = value === "{}" && ts.isArrowFunction(owner) ? "({})" : value;
    if (value) this.replace("return", owner, expression, put, `\`${this.short(owner)}\` gives back ${value}`);
  }

  /** Read one node and then what it holds. A text holds nothing, so of a template only what it reads is read. */
  visit(node) {
    const handler = HANDLERS.get(node.kind);
    if (handler) this[handler](node);
    ts.forEachChild(node, (inner) => this.visit(inner));
  }

  onNumber(node) {
    if (/^\d+(\.\d+)?$/.test(node.text)) this.replace("constant", node, node, String(Number(node.text) + 1), `${node.text} becomes ${Number(node.text) + 1}`);
  }

  onTruth(node) {
    const now = node.kind === ts.SyntaxKind.TrueKeyword;
    this.replace("constant", node, node, String(!now), `${now} becomes ${!now}`);
  }

  onPattern(node) {
    const literal = this.words(node);
    const cut = literal.lastIndexOf("/");
    const start = node.getStart(this.source) + 1;
    for (const [a, b, replacement, note] of regexPoints(literal.slice(1, cut), literal.slice(cut + 1))) this.add("pattern", node, start + a, start + b, replacement, note);
  }

  onArray(node) {
    if (isTarget(node) || node.elements.some((one) => ts.isSpreadElement(one) || ts.isOmittedExpression(one))) return;
    node.elements.forEach((element, index) => this.dropListed(node, node.elements, index, `\`${this.short(element, 70)}\` dropped from an array of ${node.elements.length}`));
  }

  onObject(node) {
    if (isTarget(node)) return;
    node.properties.forEach((property, index) => {
      if (!ts.isSpreadAssignment(property)) this.dropListed(node, node.properties, index, `property \`${this.short(property.name, 50)}\` dropped from an object of ${node.properties.length}`);
    });
  }

  onCall(node) {
    const [first, second] = node.arguments ?? [];
    if (!second || ts.isSpreadElement(first) || ts.isSpreadElement(second)) return;
    const swapped = this.words(second) + this.text.slice(first.getEnd(), second.getStart(this.source)) + this.words(first);
    this.add("argument", node, first.getStart(this.source), second.getEnd(), swapped, `the first two arguments of \`${this.short(node, 70)}\` swapped`);
  }

  onBinary(node) {
    const operator = node.operatorToken;
    for (const [replacement, what] of FLIPS.get(operator.kind) ?? []) this.replace("branch", node, operator, replacement, `\`${this.short(node)}\` reads ${replacement} (${what})`);
    this.onChain(node, operator.kind);
    if (operator.kind === ts.SyntaxKind.QuestionQuestionToken) this.add("condition", node, node.left.getEnd(), node.getEnd(), "", `the fallback of \`${this.short(node)}\` dropped`);
  }

  /** Ignore each operand of an and or an or, the left one read here only where it is not a chain of the same kind. */
  onChain(node, operator) {
    const ignored = { [ts.SyntaxKind.AmpersandAmpersandToken]: "true", [ts.SyntaxKind.BarBarToken]: "false" }[operator];
    if (!ignored) return;
    const longer = ts.isBinaryExpression(node.left) && node.left.operatorToken.kind === operator;
    for (const side of longer ? [node.right] : [node.left, node.right]) this.replace("condition", node, side, ignored, `\`${this.short(side)}\` ignored in \`${this.short(node)}\``);
  }

  onPrefix(node) {
    if (isNot(node) && !isNot(node.operand) && !isNot(node.parent)) this.replace("branch", node, node, `(${this.words(node.operand)})`, `\`${this.short(node)}\` loses its not`);
  }

  onConditional(node) {
    this.negate(node, node.condition);
  }

  /** A condition is turned round, and an if that only leaves is a guard, which is taken out. */
  onChoice(node) {
    this.negate(node, node.expression);
    if (!ts.isIfStatement(node) || node.elseStatement) return;
    const only = onlyStatement(node.thenStatement);
    if (!only || !EXITS.has(only.kind)) return;
    this.guarded.add(only);
    this.replace("guard", node, node.expression, "false", `the check \`${this.short(node.expression)}\` never fires, so its ${EXITS.get(only.kind)} is lost`);
  }

  onReturn(node) {
    if (node.expression) this.returned(node, node.expression);
  }

  onArrow(node) {
    if (!ts.isBlock(node.body)) this.returned(node, node.body);
  }

  onThrow(node) {
    if (!this.guarded.has(node)) this.replace("guard", node, node, ";", `\`${this.short(node)}\` is never thrown`);
  }

  onStatement(node) {
    let inner = node.expression;
    while (ts.isAwaitExpression(inner) || ts.isVoidExpression(inner) || ts.isParenthesizedExpression(inner)) inner = inner.expression;
    if (acts(inner)) this.replace("side-effect", node, node, ";", `\`${this.short(node)}\` never happens`);
  }
}

/** Every break of a module's check code, in the file's order. */
const breaksOf = (name, text) => new Finder(name, text).run();

// A module that carries a break of every kind in the code its run reaches, and a function and a constant that
// nothing reaches, each with points the lister must pass over.
const SAMPLE = `import { readFileSync } from "node:fs";

const LIMIT = 3;
const WORDS = ["sound", "kept"];
const SHAPE = /^a|b+$/;
const UNREACHED = [1, 2];

function unused(value) {
  return value > 1;
}

function count(values, found) {
  if (!values.length) return 0;
  let total = 0;
  for (const value of values) {
    if (value > LIMIT && WORDS.includes(found)) total += 1;
    found.seen = true;
  }
  const label = found.name ?? "none";
  return SHAPE.test(label) ? total : Math.max(total, 0);
}

const answer = count([4, 5], { name: "a", seen: false });
if (answer < 0) throw new Error("no count");
console.log(readFileSync ? answer : -1);
`;
const SAMPLE_NAMES = [
  "LIMIT | constant | 3 becomes 4",
  'WORDS | element | `"sound"` dropped from an array of 2',
  'WORDS | element | `"kept"` dropped from an array of 2',
  "SHAPE | pattern | anchor ^ dropped",
  'SHAPE | pattern | alternative "^a" dropped',
  'SHAPE | pattern | alternative "b+$" dropped',
  'SHAPE | pattern | quantifier + after "^a|b" changed, the part may be absent',
  "SHAPE | pattern | anchor $ dropped",
  "count | branch | `!values.length` loses its not",
  "count | guard | the check `!values.length` never fires, so its return is lost",
  "count | return | `return 0;` gives back 1",
  "count | constant | 0 becomes 1",
  "count | branch | the condition `value > LIMIT && WORDS.includes(found)` negated",
  "count | condition | `value > LIMIT` ignored in `value > LIMIT && WORDS.includes(found)`",
  "count | condition | `WORDS.includes(found)` ignored in `value > LIMIT && WORDS.includes(found)`",
  "count | branch | `value > LIMIT` reads >= (boundary)",
  "count | branch | `value > LIMIT` reads <= (opposite)",
  "count | side-effect | `total += 1;` never happens",
  "count | constant | 1 becomes 2",
  "count | side-effect | `found.seen = true;` never happens",
  "count | constant | true becomes false",
  'count | condition | the fallback of `found.name ?? "none"` dropped',
  "count | branch | the condition `SHAPE.test(label)` negated",
  "count | return | `return SHAPE.test(label) ? total : Math.max(total, 0);` gives back undefined",
  "count | argument | the first two arguments of `Math.max(total, 0)` swapped",
  "count | constant | 0 becomes 1 #2",
  "answer | argument | the first two arguments of `count([4, 5], { name: \"a\", seen: false })` swapped",
  "answer | element | `4` dropped from an array of 2",
  "answer | constant | 4 becomes 5",
  "answer | element | `5` dropped from an array of 2",
  "answer | constant | 5 becomes 6",
  "answer | element | property `name` dropped from an object of 2",
  "answer | element | property `seen` dropped from an object of 2",
  "answer | constant | false becomes true",
  `${TOP} | branch | the condition \`answer < 0\` negated`,
  `${TOP} | guard | the check \`answer < 0\` never fires, so its throw is lost`,
  `${TOP} | branch | \`answer < 0\` reads <= (boundary)`,
  `${TOP} | branch | \`answer < 0\` reads >= (opposite)`,
  `${TOP} | constant | 0 becomes 1`,
  `${TOP} | side-effect | \`console.log(readFileSync ? answer : -1);\` never happens`,
  `${TOP} | branch | the condition \`readFileSync\` negated`,
  `${TOP} | constant | 1 becomes 2`,
];

// Patterns, each with its flags and with every change of it that still compiles, as the pattern the change leaves and the
// words a ledger knows it by.
const PATTERN_POINTS = [
  ["^a$", "", ["a$ | anchor ^ dropped", "^a | anchor $ dropped"]],
  ["^", "", []],
  ["a|b|c", "", ['b|c | alternative "a" dropped', 'a|c | alternative "b" dropped', 'a|b | alternative "c" dropped']],
  ["a|", "", ['a | alternative "" dropped']],
  ["(a|b)c", "", ['(b)c | alternative "a" dropped', '(a)c | alternative "b" dropped']],
  ["(?:a|b)", "", ['(?:b) | alternative "a" dropped', '(?:a) | alternative "b" dropped']],
  ["(?i-m:a|b)", "", ['(?i-m:b) | alternative "a" dropped', '(?i-m:a) | alternative "b" dropped']],
  ["(?<n>a|b)", "", ['(?<n>b) | alternative "a" dropped', '(?<n>a) | alternative "b" dropped']],
  ["(?=a)b", "", ['b | lookaround "(?=a)" dropped']],
  ["(?!a|b)c", "", ['(?!b)c | alternative "a" dropped', '(?!a)c | alternative "b" dropped', 'c | lookaround "(?!a|b)" dropped']],
  ["(?<=a)b", "", ['b | lookaround "(?<=a)" dropped']],
  ["(?<!a)b", "", ['b | lookaround "(?<!a)" dropped']],
  ["((a|b)|c)", "", ['((b)|c) | alternative "a" dropped', '((a)|c) | alternative "b" dropped', '(c) | alternative "(a|b)" dropped', '((a|b)) | alternative "c" dropped']],
  ["(=a|b)", "", ['(b) | alternative "=a" dropped', '(=a) | alternative "b" dropped']],
  ["a+b*c?", "", ['a*b*c? | quantifier + after "a" changed, the part may be absent', 'a+b+c? | quantifier * after "a+b" changed, the part must be present', 'a+b*c | quantifier ? after "a+b*c" changed, the part must be present']],
  ["a+?b*?c??d+", "", ['a*?b*?c??d+ | quantifier + after "a" changed, the part may be absent', 'a+?b+?c??d+ | quantifier * after "a+?b" changed, the part must be present', 'a+?b*?c?d+ | quantifier ? after "a+?b*?c" changed, the part must be present', 'a+?b*?c??d* | quantifier + after "a+?b*?c??d" changed, the part may be absent']],
  ["abcdefghijklmn+", "", ['abcdefghijklmn* | quantifier + after "cdefghijklmn" changed, the part may be absent']],
  ["a{2}", "", ["a{3} | count {2} one higher"]],
  ["a{2}?b{1,3}?c+", "", ["a{3}?b{1,3}?c+ | count {2} one higher", "a{2}?b{2,3}?c+ | lower bound of {1,3} one higher", "a{2}?b{0,3}?c+ | lower bound of {1,3} one lower", "a{2}?b{1,2}?c+ | upper bound of {1,3} one lower", 'a{2}?b{1,3}?c* | quantifier + after "{2}?b{1,3}?c" changed, the part may be absent']],
  ["a{0,1}", "", ["a{1,1} | lower bound of {0,1} one higher"]],
  ["a{3,3}", "", ["a{2,3} | lower bound of {3,3} one lower"]],
  ["a{1,}", "", ["a{2,} | lower bound of {1,} one higher", "a{0,} | lower bound of {1,} one lower"]],
  ["a{0,}", "", ["a{1,} | lower bound of {0,} one higher"]],
  ["a{1,2}", "", ["a{2,2} | lower bound of {1,2} one higher", "a{0,2} | lower bound of {1,2} one lower", "a{1,1} | upper bound of {1,2} one lower"]],
  ["a{b+", "", ['a{b* | quantifier + after "a{b" changed, the part may be absent']],
  ["a{+b", "", ['a{*b | quantifier + after "a{" changed, the part may be absent']],
  ["a{,3}", "", []],
  ["a{b{2}", "", ["a{b{3} | count {2} one higher"]],
  ["[ab]", "", ['[b] | class member "a" dropped from "[ab]"', '[a] | class member "b" dropped from "[ab]"']],
  ["^[ab]$", "", ["[ab]$ | anchor ^ dropped", '^[b]$ | class member "a" dropped from "[ab]"', '^[a]$ | class member "b" dropped from "[ab]"', "^[ab] | anchor $ dropped"]],
  ["a+?[bc]", "", ['a*?[bc] | quantifier + after "a" changed, the part may be absent', 'a+?[c] | class member "b" dropped from "[bc]"', 'a+?[b] | class member "c" dropped from "[bc]"']],
  ["[^ab]", "", ['[^b] | class member "a" dropped from "[^ab]"', '[^a] | class member "b" dropped from "[^ab]"']],
  ["[a]b+", "", ['[a]b* | quantifier + after "[a]b" changed, the part may be absent']],
  ["[^a]", "", []],
  ["[a-c_]", "", ['[_] | class member "a-c" dropped from "[a-c_]"', '[a-c] | class member "_" dropped from "[a-c_]"']],
  ["[a-]", "", ['[-] | class member "a" dropped from "[a-]"', '[a] | class member "-" dropped from "[a-]"']],
  ["[\\x41-\\x43_]", "", ['[_] | class member "\\\\x41-\\\\x43" dropped from "[\\\\x41-\\\\x43_]"', '[\\x41-\\x43] | class member "_" dropped from "[\\\\x41-\\\\x43_]"']],
  ["[\\cA-\\cC_]", "", ['[_] | class member "\\\\cA-\\\\cC" dropped from "[\\\\cA-\\\\cC_]"', '[\\cA-\\cC] | class member "_" dropped from "[\\\\cA-\\\\cC_]"']],
  ["[\\u0041-\\u0043_]", "", ['[_] | class member "\\\\u0041-\\\\u0043" dropped from "[\\\\u0041-\\\\u0043_]"', '[\\u0041-\\u0043] | class member "_" dropped from "[\\\\u0041-\\\\u0043_]"']],
  ["[\\u{1F600}_]", "u", ['[_] | class member "\\\\u{1F600}" dropped from "[\\\\u{1F600}_]"', '[\\u{1F600}] | class member "_" dropped from "[\\\\u{1F600}_]"']],
  ["[\\p{L}_]", "u", ['[_] | class member "\\\\p{L}" dropped from "[\\\\p{L}_]"', '[\\p{L}] | class member "_" dropped from "[\\\\p{L}_]"']],
  ["[\\P{L}_]", "u", ['[_] | class member "\\\\P{L}" dropped from "[\\\\P{L}_]"', '[\\P{L}] | class member "_" dropped from "[\\\\P{L}_]"']],
  ["[\\pa]", "", ['[a] | class member "\\\\p" dropped from "[\\\\pa]"', '[\\p] | class member "a" dropped from "[\\\\pa]"']],
  ["[\\]a]", "", ['[a] | class member "\\\\]" dropped from "[\\\\]a]"', '[\\]] | class member "a" dropped from "[\\\\]a]"']],
  ["[+*]b", "", ['[*]b | class member "+" dropped from "[+*]"', '[+]b | class member "*" dropped from "[+*]"']],
  ["[(|]a|b", "", ['[|]a|b | class member "(" dropped from "[(|]"', '[(]a|b | class member "|" dropped from "[(|]"', 'b | alternative "[(|]a" dropped', '[(|]a | alternative "b" dropped']],
  ["\\ba\\B", "", ["a\\B | anchor \\b dropped", "\\ba | anchor \\B dropped"]],
  ["\\x41+", "", ['\\x41* | quantifier + after "\\\\x41" changed, the part may be absent']],
  ["\\u0041+", "", ['\\u0041* | quantifier + after "\\\\u0041" changed, the part may be absent']],
  ["\\u{41}+", "u", ['\\u{41}* | quantifier + after "\\\\u{41}" changed, the part may be absent']],
  ["\\u{1F600}+", "u", ['\\u{1F600}* | quantifier + after "\\\\u{1F600}" changed, the part may be absent']],
  ["\\d{2}", "", ["\\d{3} | count {2} one higher"]],
  ["\\cA+", "", ['\\cA* | quantifier + after "\\\\cA" changed, the part may be absent']],
  ["\\p{L}+\\P{L}*", "u", ['\\p{L}*\\P{L}* | quantifier + after "\\\\p{L}" changed, the part may be absent', '\\p{L}+\\P{L}+ | quantifier * after "\\\\p{L}+\\\\P{L}" changed, the part must be present']],
  ["(?<n>a)\\k<n>+", "", ['(?<n>a)\\k<n>* | quantifier + after "(?<n>a)\\\\k<n>" changed, the part may be absent']],
  ["(?<n>a)|\\k<n>", "u", ['(?<n>a) | alternative "\\\\k<n>" dropped']],
  ["\\(a\\)|\\|b", "", ['\\|b | alternative "\\\\(a\\\\)" dropped', '\\(a\\) | alternative "\\\\|b" dropped']],
  ["\\+\\{2}\\^", "", []],
];
// Modules, each with every break of it in the file's order, as the name a ledger knows it by and the module it leaves.
const MODULE_POINTS = [
  ["x = a === b;", ['top level | branch | `a === b` reads !== (opposite) | x = a !== b;']],
  ["x = a !== b;", ['top level | branch | `a !== b` reads === (opposite) | x = a === b;']],
  ["x = a == b;", ['top level | branch | `a == b` reads != (opposite) | x = a != b;']],
  ["x = a != b;", ['top level | branch | `a != b` reads == (opposite) | x = a == b;']],
  ["x = a < b;", ['top level | branch | `a < b` reads <= (boundary) | x = a <= b;', 'top level | branch | `a < b` reads >= (opposite) | x = a >= b;']],
  ["x = a <= b;", ['top level | branch | `a <= b` reads < (boundary) | x = a < b;', 'top level | branch | `a <= b` reads > (opposite) | x = a > b;']],
  ["x = a > b;", ['top level | branch | `a > b` reads >= (boundary) | x = a >= b;', 'top level | branch | `a > b` reads <= (opposite) | x = a <= b;']],
  ["x = a >= b;", ['top level | branch | `a >= b` reads > (boundary) | x = a > b;', 'top level | branch | `a >= b` reads < (opposite) | x = a < b;']],
  ["x = a + b;", []],
  ["x = a && b && c;", ['top level | condition | `a` ignored in `a && b` | x = true && b && c;', 'top level | condition | `b` ignored in `a && b` | x = a && true && c;', 'top level | condition | `c` ignored in `a && b && c` | x = a && b && true;']],
  ["x = a || b || c;", ['top level | condition | `a` ignored in `a || b` | x = false || b || c;', 'top level | condition | `b` ignored in `a || b` | x = a || false || c;', 'top level | condition | `c` ignored in `a || b || c` | x = a || b || false;']],
  ["x = a && b || c;", ['top level | condition | `a && b` ignored in `a && b || c` | x = false || c;', 'top level | condition | `a` ignored in `a && b` | x = true && b || c;', 'top level | condition | `b` ignored in `a && b` | x = a && true || c;', 'top level | condition | `c` ignored in `a && b || c` | x = a && b || false;']],
  ["x = a ?? b;", ['top level | condition | the fallback of `a ?? b` dropped | x = a;']],
  ["x = !a;", ['top level | branch | `!a` loses its not | x = (a);']],
  ["x = !!a;", []],
  ["x = -a;", []],
  ["x = a ? b : c;", ['top level | branch | the condition `a` negated | x = !(a) ? b : c;']],
  ["x = a === b ? c : d;", ['top level | branch | `a === b` reads !== (opposite) | x = a !== b ? c : d;']],
  ["x = a !== b ? c : d;", ['top level | branch | `a !== b` reads === (opposite) | x = a === b ? c : d;']],
  ["x = a == b ? c : d;", ['top level | branch | `a == b` reads != (opposite) | x = a != b ? c : d;']],
  ["x = a != b ? c : d;", ['top level | branch | `a != b` reads == (opposite) | x = a == b ? c : d;']],
  ["x = a < b ? c : d;", ['top level | branch | the condition `a < b` negated | x = !(a < b) ? c : d;', 'top level | branch | `a < b` reads <= (boundary) | x = a <= b ? c : d;', 'top level | branch | `a < b` reads >= (opposite) | x = a >= b ? c : d;']],
  ["x = !a ? b : c;", ['top level | branch | `!a` loses its not | x = (a) ? b : c;']],
  ["while (a) f();", ['top level | branch | the condition `a` negated | while (!(a)) f();', 'top level | side-effect | `f();` never happens | while (a) ;']],
  ["do f(); while (a);", ['top level | branch | the condition `a` negated | do f(); while (!(a));', 'top level | side-effect | `f();` never happens | do ; while (a);']],
  ["if (a) f();", ['top level | branch | the condition `a` negated | if (!(a)) f();', 'top level | side-effect | `f();` never happens | if (a) ;']],
  ["if (a) throw b;\nelse f();", ['top level | branch | the condition `a` negated | if (!(a)) throw b;\nelse f();', 'top level | guard | `throw b;` is never thrown | if (a) ;\nelse f();', 'top level | side-effect | `f();` never happens | if (a) throw b;\nelse ;']],
  ["if (a) throw b;", ['top level | branch | the condition `a` negated | if (!(a)) throw b;', 'top level | guard | the check `a` never fires, so its throw is lost | if (false) throw b;']],
  ["if (a) { throw b; }", ['top level | branch | the condition `a` negated | if (!(a)) { throw b; }', 'top level | guard | the check `a` never fires, so its throw is lost | if (false) { throw b; }']],
  ["if (a) { f(); throw b; }", ['top level | branch | the condition `a` negated | if (!(a)) { f(); throw b; }', 'top level | side-effect | `f();` never happens | if (a) { ; throw b; }', 'top level | guard | `throw b;` is never thrown | if (a) { f(); ; }']],
  ["if (a) {}", ['top level | branch | the condition `a` negated | if (!(a)) {}']],
  ["throw a;", ['top level | guard | `throw a;` is never thrown | ;']],
  ["for (const a of b) if (a) continue;", ['top level | branch | the condition `a` negated | for (const a of b) if (!(a)) continue;', 'top level | guard | the check `a` never fires, so its continue is lost | for (const a of b) if (false) continue;']],
  ["for (const a of b) if (a) break;", ['top level | branch | the condition `a` negated | for (const a of b) if (!(a)) break;', 'top level | guard | the check `a` never fires, so its break is lost | for (const a of b) if (false) break;']],
  ["x = () => { if (a) return; f(); };", ['top level | branch | the condition `a` negated | x = () => { if (!(a)) return; f(); };', 'top level | guard | the check `a` never fires, so its return is lost | x = () => { if (false) return; f(); };', 'top level | side-effect | `f();` never happens | x = () => { if (a) return; ; };']],
  ["f();", ['top level | side-effect | `f();` never happens | ;']],
  ["new F();", ['top level | side-effect | `new F();` never happens | ;']],
  ["a++;", ['top level | side-effect | `a++;` never happens | ;']],
  ["--a;", ['top level | side-effect | `--a;` never happens | ;']],
  ["++a;", ['top level | side-effect | `++a;` never happens | ;']],
  ["a;", []],
  ["-a;", []],
  ["a = b;", []],
  ["a += b;", ['top level | side-effect | `a += b;` never happens | ;']],
  ["a &&= b;", ['top level | side-effect | `a &&= b;` never happens | ;']],
  ["a ^= b;", ['top level | side-effect | `a ^= b;` never happens | ;']],
  ["a.b = c;", ['top level | side-effect | `a.b = c;` never happens | ;']],
  ["a[b] = c;", ['top level | side-effect | `a[b] = c;` never happens | ;']],
  ["a.b === c;", ['top level | branch | `a.b === c` reads !== (opposite) | a.b !== c;']],
  ["a.b, c;", []],
  ["a.b in c;", []],
  ["delete a.b;", ['top level | side-effect | `delete a.b;` never happens | ;']],
  ["await f();", ['top level | side-effect | `await f();` never happens | ;']],
  ["void f();", ['top level | side-effect | `void f();` never happens | ;']],
  ["(f());", ['top level | side-effect | `(f());` never happens | ;']],
  ["x = f(a, b);", ['top level | argument | the first two arguments of `f(a, b)` swapped | x = f(b, a);']],
  ["x = f(a, b, c);", ['top level | argument | the first two arguments of `f(a, b, c)` swapped | x = f(b, a, c);']],
  ["x = new F(a, b);", ['top level | argument | the first two arguments of `new F(a, b)` swapped | x = new F(b, a);']],
  ["x = f(a, a);", []],
  ["x = f(...a, b);", []],
  ["x = f(a, ...b);", []],
  ["x = f(a);", []],
  ["x = new F;", []],
  ["x = [a];", ['top level | element | `a` dropped from an array of 1 | x = [];']],
  ["x = [a, b];", ['top level | element | `a` dropped from an array of 2 | x = [b];', 'top level | element | `b` dropped from an array of 2 | x = [a];']],
  ["x = [\n  a,\n  b,\n];", ['top level | element | `a` dropped from an array of 2 | x = [\n  \n  b,\n];', 'top level | element | `b` dropped from an array of 2 | x = [\n  a,\n  \n];']],
  ["x = [a, b ];", ['top level | element | `a` dropped from an array of 2 | x = [b ];', 'top level | element | `b` dropped from an array of 2 | x = [a ];']],
  ["x = [a,b];", ['top level | element | `a` dropped from an array of 2 | x = [b];', 'top level | element | `b` dropped from an array of 2 | x = [a];']],
  ["x = [a,\tb];", ['top level | element | `a` dropped from an array of 2 | x = [b];', 'top level | element | `b` dropped from an array of 2 | x = [a];']],
  ["x = f(c,[a, b]);", ['top level | argument | the first two arguments of `f(c,[a, b])` swapped | x = f([a, b],c);', 'top level | element | `a` dropped from an array of 2 | x = f(c,[b]);', 'top level | element | `b` dropped from an array of 2 | x = f(c,[a]);']],
  ["x = [a] + b;", ['top level | element | `a` dropped from an array of 1 | x = [] + b;']],
  ["x = [...a, b];", []],
  ["x = [, a];", []],
  ["x = { a };", ['top level | element | property `a` dropped from an object of 1 | x = {  };']],
  ["x = { a /* one */, b };", ['top level | element | property `b` dropped from an object of 2 | x = { a /* one */ };']],
  ["x = { a, ...b, c: d };", ['top level | element | property `a` dropped from an object of 3 | x = { ...b, c: d };', 'top level | element | property `c` dropped from an object of 3 | x = { a, ...b };']],
  ["[a, b] = c;", []],
  ["({ a } = b);", []],
  ["x = 1;", ["top level | constant | 1 becomes 2 | x = 2;"]],
  ["x = 1.5;", ["top level | constant | 1.5 becomes 2.5 | x = 2.5;"]],
  ["x = 1n;", []],
  ["x = 1e21;", []],
  ["x = true;", ["top level | constant | true becomes false | x = false;"]],
  ["x = false;", ["top level | constant | false becomes true | x = true;"]],
  ['x = "1";', []],
  ['x = `1`;', []],
  ['x = `1${a + 1}`;', ['top level | constant | 1 becomes 2 | x = `1${a + 2}`;']],
  ["x = /a+/g;", ['top level | pattern | quantifier + after "a" changed, the part may be absent | x = /a*/g;']],
  ["x = /(?<n>a)|\\k<n>/u;", ['top level | pattern | alternative "\\\\k<n>" dropped | x = /(?<n>a)/u;']],
  ["const a = 1, b = 2;\nx = b;", ["a | constant | 1 becomes 2 | const a = 2, b = 2;\nx = b;", "a | constant | 2 becomes 3 | const a = 1, b = 3;\nx = b;"]],
  ["const { a: one, b: [two, , three] } = 1;\nx = three;", ["one | constant | 1 becomes 2 | const { a: one, b: [two, , three] } = 2;\nx = three;"]],
  ["class A { b = 1; }\nx = A;", ["A | constant | 1 becomes 2 | class A { b = 2; }\nx = A;"]],
  ["function a() { return 1; }", []],
  ["export default function () { return 1; }", ['top level | return | `return 1;` gives back 0 | export default function () { return 0; }', "top level | constant | 1 becomes 2 | export default function () { return 2; }"]],
  ["const a = 1;\nfunction b() { return a; }", []],
  ['import { a } from "b";\nx = a;', []],
  ["x = aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa === bbbbb;", ['top level | branch | `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa === bbbbb` reads !== (opposite) | x = aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa !== bbbbb;']],
  ["x = [aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa];", ['top level | element | `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa...` dropped from an array of 1 | x = [];']],
  ["x = f(aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa, b);", ['top level | argument | the first two arguments of `f(aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa...` swapped | x = f(b, aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa);']],
  ["x = { aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa };", ['top level | element | property `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa...` dropped from an object of 1 | x = {  };']],
  ["x = () => a;", ['top level | return | `() => a` gives back undefined | x = () => undefined;']],
  ["x = () => ({ a });", ['top level | return | `() => ({ a })` gives back {} | x = () => ({});', 'top level | element | property `a` dropped from an object of 1 | x = () => ({  });']],
  ["x = () => ({});", []],
  ["x = () => { return { a }; };", ['top level | return | `return { a };` gives back {} | x = () => { return {}; };', 'top level | element | property `a` dropped from an object of 1 | x = () => { return {  }; };']],
  ["x = async () => await f();", ['top level | return | `async () => await f()` gives back undefined | x = async () => undefined;']],
  ["x = f(1, 1);\nx = f(1, 1);", ["top level | constant | 1 becomes 2 | x = f(2, 1);\nx = f(1, 1);", "top level | constant | 1 becomes 2 #2 | x = f(1, 2);\nx = f(1, 1);", "top level | constant | 1 becomes 2 #3 | x = f(1, 1);\nx = f(2, 1);", "top level | constant | 1 becomes 2 #4 | x = f(1, 1);\nx = f(1, 2);"]],
  ["x = abcdefghijklmnopqrstuvwxyz.abcdefghijklmnopqrstuvwxyz.abcdefghijklmnopqrstuvwxyz\n  === abcdefghijkl;", ['top level | branch | `abcdefghijklmnopqrstuvwxyz.abcdefghijklmnopqrstuvwxyz.abcdefghijklmnopqrstuvwxyz === ab...` reads !== (opposite) | x = abcdefghijklmnopqrstuvwxyz.abcdefghijklmnopqrstuvwxyz.abcdefghijklmnopqrstuvwxyz\n  !== abcdefghijkl;']],
];
// Expressions, each with what a function that gives it back is broken to give back, or null where that return holds no break.
const SHAPE_POINTS = [
  ["true", "false"],
  ["false", "true"],
  ["!a", "false"],
  ["[a]", "[]"],
  ["[]", null],
  ["({ a })", "{}"],
  ["({})", null],
  ['"a"', '""'],
  ['""', null],
  ['`a`', '""'],
  ['`a${b}`', '""'],
  ["/a/", "undefined"],
  ["7", "0"],
  ["0", "1"],
  ["a.length", "0"],
  ["a.size", "0"],
  ["a.width", "undefined"],
  ["a === b", "false"],
  ["a !== b", "false"],
  ["a == b", "false"],
  ["a != b", "false"],
  ["a < b", "false"],
  ["a <= b", "false"],
  ["a > b", "false"],
  ["a >= b", "false"],
  ["a in b", "false"],
  ["a instanceof b", "false"],
  ["a - b", "0"],
  ["a * b", "0"],
  ["a / b", "0"],
  ["a % b", "0"],
  ["a + b", "undefined"],
  ["1 + 2", "undefined"],
  ["a, b", "undefined"],
  ["a && b", "undefined"],
  ["a === b && !c", "false"],
  ["a === b || !c", "false"],
  ["a || 1", "undefined"],
  ["1 || a", "undefined"],
  ["a() || !b", "undefined"],
  ["new Set(a)", "new Set()"],
  ["new Map(a)", "new Map()"],
  ["new Set()", null],
  ["new Date(a)", "undefined"],
  ["(a.trim())", '""'],
  ["await a.trim()", '""'],
  ["a.unknown()", "undefined"],
  ["trim(a)", "undefined"],
  ["a", "undefined"],
  ["undefined", null],
];
// The methods whose answer has one shape, written out again beside the empty value of that shape.
const ANSWER_POINTS = [
  ["false", "includes test has startsWith endsWith some every existsSync isDirectory isFile"],
  ["[]", "map filter flatMap split sort concat keys values entries matchAll readdirSync"],
  ['""', "join trim trimEnd trimStart replace replaceAll toLowerCase toUpperCase toString padStart padEnd repeat"],
  ["0", "indexOf lastIndexOf findIndex search"],
];

/** The line that names each break on a ledger, as the tool writes it: scope, kind and words, and a count after the first of several that share all three. */
function namesOf(breaks) {
  const seen = new Map();
  return breaks.map((one) => {
    const base = `${one.scope} | ${one.kind} | ${one.note}`;
    seen.set(base, (seen.get(base) ?? 0) + 1);
    return seen.get(base) === 1 ? base : `${base} #${seen.get(base)}`;
  });
}

/** What is wrong with the names listed for the sample: one that is due and missing, one that is not due, and one of a declaration no run reaches. */
function nameFaults(names) {
  const missing = SAMPLE_NAMES.filter((name) => !names.includes(name)).map((name) => `the sample's break ${name} was not listed`);
  const strays = names.filter((name) => !SAMPLE_NAMES.includes(name)).map((name) => `a break the sample does not hold was listed: ${name}`);
  const unreached = names.filter((name) => name.startsWith("unused |") || name.startsWith("UNREACHED |")).map((name) => `a declaration that no run reaches was broken: ${name}`);
  return [...missing, ...strays, ...unreached];
}

/** Each kind of break the sample carries and no break listed for it is of. */
function kindFaults(breaks) {
  const kinds = new Set(breaks.map((one) => one.kind));
  return ["constant", "element", "pattern", "argument", "branch", "condition", "side-effect", "return", "guard"].filter((kind) => !kinds.has(kind)).map((kind) => `no break of the kind ${kind} was listed`);
}

/** A text with one break made in its bytes, as the tool makes it. */
function made(text, one) {
  const whole = Buffer.from(text, "utf8");
  return Buffer.concat([whole.subarray(0, one.start), Buffer.from(one.new, "utf8"), whole.subarray(one.end)]).toString("utf8");
}

/** Each break of the sample that changes nothing once it is made, or leaves a module that does not parse. */
function madeFaults(breaks) {
  return breaks.flatMap((one) => {
    const changed = made(SAMPLE, one);
    const parses = !ts.createSourceFile("sample.mjs", changed, ts.ScriptTarget.Latest, false, ts.ScriptKind.JS).parseDiagnostics.length;
    return [...(changed === SAMPLE ? [`the break ${one.note} changes nothing`] : []), ...(parses ? [] : [`the break ${one.note} leaves a module that does not parse`])];
  });
}

/** Whether a break that stands after a character of two bytes is placed by the bytes and not by the characters, and each break by the line it stands on, counted from one. */
function placeFaults() {
  const text = 'const WIDE = ["\u00e9", 7];\nconsole.log(WIDE);\n';
  const breaks = breaksOf("wide.mjs", text);
  const seven = breaks.find((one) => one.note === "7 becomes 8");
  const placed = seven && Buffer.from(text, "utf8").subarray(seven.start, seven.end).toString("utf8") === "7";
  const lines = breaks.map((one) => one.line).join(" ");
  return [...(placed ? [] : ["a break after a character of two bytes was placed by characters and not by bytes"]), ...(lines === "1 1 1 2" ? [] : [`three breaks on the first line and one on the second were placed on the lines ${lines}`])];
}

/** Each small pattern, module and returned expression of which the lister makes something other than what is due. */
function pointFaults() {
  const returned = (expression) => breaksOf("point.mjs", `x = async () => { return ${expression}; };`).find(({ kind }) => kind === "return")?.new ?? null;
  const patterned = ([pattern, flags, due]) => [pattern, regexPoints(pattern, flags).map(([a, b, put, words]) => `${pattern.slice(0, a)}${put}${pattern.slice(b)} | ${words}`), due];
  const broken = ([text, due]) => {
    const breaks = breaksOf("point.mjs", text);
    const names = namesOf(breaks);
    return [text, breaks.map((one, index) => `${names[index]} | ${made(text, one)}`), due];
  };
  const points = [
    ...PATTERN_POINTS.map(patterned),
    ...MODULE_POINTS.map(broken),
    ...SHAPE_POINTS.map(([expression, due]) => [expression, returned(expression), due]),
    ...ANSWER_POINTS.flatMap(([due, methods]) => methods.split(" ").map((method) => [method, returned(`a.${method}(b)`), due])),
  ];
  return points.filter(([, found, due]) => JSON.stringify(found) !== JSON.stringify(due)).map(([name, found, due]) => `of ${JSON.stringify(name)} the lister made ${JSON.stringify(found)}, where ${JSON.stringify(due)} was due`);
}

/** What this file does wrong when it is run as the tool runs it: it prints the breaks of the file it is handed and ends clean, and it ends with the status of a wrong use, and says how it is used, where it is handed no file, an unknown word or two files, and with a failing one where the module does not parse. */
function commandFaults() {
  const folder = mkdtempSync(join(tmpdir(), "listed-"));
  try {
    const [sound, unsound] = ["sound.mjs", "unsound.mjs"].map((name) => join(folder, name));
    writeFileSync(sound, SAMPLE);
    writeFileSync(unsound, "const = 1;\n");
    const run = (...given) => spawnSync(process.execPath, [fileURLToPath(import.meta.url), ...given], { encoding: "utf8" });
    const listed = run(sound);
    const right = listed.status === 0 && listed.stdout === JSON.stringify(breaksOf(sound, SAMPLE));
    const refused = (given, status, words) => {
      const said = run(...given);
      return said.status === status && said.stdout.startsWith(words) ? [] : [`run with ${JSON.stringify(given.map((word) => basename(word)))} the lister ended with status ${said.status} and said ${JSON.stringify(said.stdout.slice(0, 90))}`];
    };
    const wrongly = [[], ["--planted-word"], [sound, sound]].flatMap((given) => refused(given, 2, "usage: "));
    return [...(right ? [] : [`run over a file the lister ended with status ${listed.status} and did not print the file's breaks`]), ...wrongly, ...refused([unsound], 1, "")];
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
}

/** The lister names every kind of break in the sample by the words due, passes over what no run reaches, and each break it lists changes the bytes it names to a module that still parses; it makes of each small pattern, module and returned expression exactly what is due; and run as a command it prints what it lists and refuses what it cannot read. */
function selftest() {
  const breaks = breaksOf("sample.mjs", SAMPLE);
  const faults = [...nameFaults(namesOf(breaks)), ...kindFaults(breaks), ...madeFaults(breaks), ...placeFaults(), ...pointFaults(), ...commandFaults()];
  for (const fault of faults) console.log(`WRONG: ${fault}`);
  console.log(faults.length ? `${faults.length} proof(s) of the lister failed.` : "The lister names every kind of break and nothing no run reaches.");
  return faults.length ? 1 : 0;
}

const words = process.argv.slice(2);
if (words.length === 1 && words[0] === "--selftest") process.exit(selftest());
if (words.length !== 1 || words[0].startsWith("--")) {
  console.log("usage: node scripts/break_points_js.mjs FILE, or --selftest");
  process.exit(2);
}
process.stdout.write(JSON.stringify(breaksOf(words[0], readFileSync(words[0], "utf8"))));
