// open-slide の作業場所に入っている @babel/parser で、TSX の「位置と種類」だけを JSON にする（docs/adr/0057）。
// 受け入れる・断るは Python の側（open_slide_tsx.py）が決める。ファイルは実行しない。
//
//   node open_slide_parse.mjs <@open-slide/core の package.json>    （ソースは標準入力で渡す）
//
// 位置は、元の UTF-8 のバイト位置（BOM を含む）。Babel の位置は UTF-16 の単位なので、ここで直す。
import { createRequire } from 'node:module';

function fail(message) {
  process.stdout.write(JSON.stringify({ error: message }));
  process.exit(0);
}

let parse;
try {
  parse = createRequire(process.argv[2])('@babel/parser').parse;
} catch {
  fail('@babel/parser が読めない（作業場所で npm install を済ませる）');
}

const chunks = [];
for await (const c of process.stdin) chunks.push(c);
const source = Buffer.concat(chunks).toString('utf8');

let ast;
try {
  ast = parse(source, { sourceType: 'module', plugins: ['typescript', 'jsx'], tokens: true });
} catch (e) {
  fail(`構文が読めない（${String(e.message).split('\n')[0]}）`);
}
if (ast.errors?.length) fail(`構文に誤りがある（${ast.errors[0].message}）`);

const bytes = new Array(source.length + 1);
let at = 0;
for (let i = 0; i < source.length; i += 1) {
  bytes[i] = at;
  const c = source.charCodeAt(i);
  if (c >= 0xd800 && c <= 0xdbff && i + 1 < source.length) {
    bytes[i + 1] = at;
    at += 4;
    i += 1;
    continue;
  }
  at += c < 0x80 ? 1 : c < 0x800 ? 2 : 3;
}
bytes[source.length] = at;

const tokens = ast.tokens.filter((t) => t.type !== 'CommentLine' && t.type !== 'CommentBlock');
const tokenBefore = (end) => {
  let lo = 0;
  let hi = tokens.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (tokens[mid].start < end) lo = mid + 1;
    else hi = mid;
  }
  return tokens[lo - 1];
};

const span = (n) => ({ type: n.type, start: bytes[n.start], end: bytes[n.end] });
const nameOf = (k) => (k?.type === 'Identifier' ? k.name : k?.type === 'StringLiteral' ? k.value : null);

function value(n) {
  if (!n) return null;
  const out = span(n);
  if (['TSAsExpression', 'TSSatisfiesExpression', 'TSNonNullExpression', 'ParenthesizedExpression'].includes(n.type)) {
    out.expression = value(n.expression);
  } else if (n.type === 'ArrayExpression') {
    out.elements = n.elements.map((e) => value(e));
    out.close = bytes[n.end - 1];
    const before = tokenBefore(n.end - 1);
    out.trailingComma = before?.type?.label === ',';
  } else if (n.type === 'ObjectExpression') {
    out.properties = n.properties.map((p) => ({
      type: p.type,
      key: p.computed ? null : nameOf(p.key),
      computed: !!p.computed,
      value: p.type === 'ObjectProperty' ? value(p.value) : null,
    }));
  } else if (n.type === 'StringLiteral') {
    out.value = n.value;
  } else if (n.type === 'TemplateLiteral') {
    out.expressions = n.expressions.length;
    out.value = n.expressions.length ? null : n.quasis[0].value.cooked;
  } else if (n.type === 'Identifier') {
    out.name = n.name;
  }
  return out;
}

const patternNames = (p) => {
  if (!p) return [];
  if (p.type === 'Identifier') return [p.name];
  if (p.type === 'ObjectPattern') return p.properties.flatMap((x) => patternNames(x.value ?? x.argument));
  if (p.type === 'ArrayPattern') return p.elements.flatMap(patternNames);
  if (p.type === 'AssignmentPattern') return patternNames(p.left);
  if (p.type === 'RestElement') return patternNames(p.argument);
  return [];
};

function declaration(d) {
  if (!d) return null;
  const out = { type: d.type };
  if (d.type === 'VariableDeclaration') {
    out.kind = d.kind;
    out.declarations = d.declarations.map((x) => ({ names: patternNames(x.id), init: value(x.init) }));
  } else {
    out.name = d.id?.name ?? null;
  }
  return out;
}

const statements = ast.program.body.map((s) => {
  const out = span(s);
  if (s.type === 'ImportDeclaration') {
    out.source = s.source.value;
    out.names = s.specifiers.map((x) => x.local.name);
  } else if (s.type === 'ExportNamedDeclaration') {
    out.declaration = declaration(s.declaration);
    out.exported = s.specifiers.map((x) => nameOf(x.exported));
    out.typeOnly = s.exportKind === 'type';
  } else if (s.type === 'ExportDefaultDeclaration') {
    out.value = value(s.declaration);
  } else {
    out.declaration = declaration(s);
  }
  return out;
});

// 1 ページの差し替え（docs/adr/0061）が見る、部品の中身・import の形・名前の出る回数。statements の形は変えない
const literal = (e) => {
  if (e?.type === 'Identifier') return { type: 'Identifier', name: e.name };
  if (e?.type === 'StringLiteral') return { type: 'string', value: e.value };
  if (e?.type === 'TemplateLiteral' && !e.expressions.length) return { type: 'string', value: e.quasis[0].value.cooked };
  if (e?.type === 'ObjectExpression') {
    return {
      type: 'object',
      properties: e.properties.map((p) => (p.type === 'ObjectProperty' && !p.computed && !p.shorthand ? [nameOf(p.key), literal(p.value)] : null)),
    };
  }
  return { type: e?.type ?? null };
};

const element = (n) => {
  if (n?.type !== 'JSXElement') return null;
  const open = n.openingElement;
  return {
    tag: open.name.type === 'JSXIdentifier' ? open.name.name : null,
    children: n.children.length,
    typed: !!(open.typeParameters || open.typeArguments),
    attributes: open.attributes.map((a) => {
      if (a.type !== 'JSXAttribute' || a.name.type !== 'JSXIdentifier') return { name: null, value: null };
      const v = a.value?.type === 'JSXExpressionContainer' ? a.value.expression : a.value;
      return { name: a.name.name, value: literal(v) };
    }),
  };
};

const functions = ast.program.body.filter((s) => s.type === 'FunctionDeclaration').map((f) => {
  const [only, ...rest] = f.body.body;
  return {
    name: f.id?.name ?? null,
    plain: !(f.async || f.generator || f.params.length || f.returnType || f.typeParameters || f.body.directives.length),
    returns: only?.type === 'ReturnStatement' && !rest.length ? element(only.argument) : null,
  };
});

const imports = ast.program.body.filter((s) => s.type === 'ImportDeclaration').map((s) => ({
  source: s.source.value,
  literal: { start: bytes[s.source.start], end: bytes[s.source.end] },
  typeOnly: s.importKind === 'type',
  attributes: !!(s.attributes?.length || s.assertions?.length),
  specifiers: s.specifiers.map((x) => ({ type: x.type, local: x.local.name })),
}));

// import の名前と部品の名前が、コードに何回出るか（文字列とコメントは数えない。JSX の中の名前は jsxName）
const counts = Object.fromEntries(
  [...imports.flatMap((m) => m.specifiers.map((x) => x.local)), ...functions.map((f) => f.name)].map((n) => [n, 0]),
);
for (const t of tokens) {
  if ((t.type.label === 'name' || t.type.label === 'jsxName') && Object.hasOwn(counts, t.value)) counts[t.value] += 1;
}

process.stdout.write(JSON.stringify({ statements, page_info: { functions, imports, counts } }));
