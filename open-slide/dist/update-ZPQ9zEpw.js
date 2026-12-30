import path from "node:path";
import { spawn } from "node:child_process";
import fs from "node:fs/promises";
import { createHash, randomUUID } from "node:crypto";
import { parse } from "@babel/parser";
//#region src/http/request-guard.ts
function headerValue(req, name) {
	const raw = req.headers[name.toLowerCase()];
	return (Array.isArray(raw) ? raw[0] : raw)?.trim() ?? null;
}
function firstCommaToken(value) {
	if (!value) return null;
	const [first] = value.split(",", 1);
	return first?.trim() || null;
}
function requestProto(req) {
	const forwarded = firstCommaToken(headerValue(req, "x-forwarded-proto"))?.toLowerCase();
	if (forwarded === "http" || forwarded === "https") return forwarded;
	return "encrypted" in req.socket && req.socket.encrypted ? "https" : "http";
}
function normalizedOrigin(origin) {
	try {
		const url = new URL(origin);
		return `${url.protocol}//${url.host}`.toLowerCase();
	} catch {
		return null;
	}
}
function validateMutationRequest(req, opts = {}) {
	if (opts.requireJsonBody) {
		if (!(headerValue(req, "content-type")?.toLowerCase())?.startsWith("application/json")) return {
			ok: false,
			status: 415,
			error: "content-type must be application/json"
		};
	}
	if (firstCommaToken(headerValue(req, "sec-fetch-site"))?.toLowerCase() === "cross-site") return {
		ok: false,
		status: 403,
		error: "cross-site request blocked"
	};
	const originRaw = headerValue(req, "origin");
	if (!originRaw) return { ok: true };
	if (originRaw.toLowerCase() === "null") return {
		ok: false,
		status: 403,
		error: "opaque origin is not allowed"
	};
	const actualOrigin = normalizedOrigin(originRaw);
	if (!actualOrigin) return {
		ok: false,
		status: 403,
		error: "invalid origin header"
	};
	const host = firstCommaToken(headerValue(req, "x-forwarded-host")) ?? headerValue(req, "host");
	if (!host) return {
		ok: false,
		status: 400,
		error: "missing host header"
	};
	if (actualOrigin !== `${requestProto(req)}://${host}`.toLowerCase()) return {
		ok: false,
		status: 403,
		error: "origin mismatch"
	};
	return { ok: true };
}
function isLoopbackRequest(req) {
	const address = req.socket.remoteAddress ?? "";
	return address === "::1" || address.startsWith("127.") || address.startsWith("::ffff:127.");
}
//#endregion
//#region src/supervision.ts
const DEV_SUPERVISED_ENV = "OPEN_SLIDE_DEV_SUPERVISED";
const MANAGED_CORE_ENV = "OPEN_SLIDE_MANAGED_CORE";
const CACHE_DIR_ENV = "OPEN_SLIDE_CACHE_DIR";
const AGENT_MODULES_ENV = "OPEN_SLIDE_AGENT_MODULES";
const SHUTDOWN_GRACE_MS = 3e3;
const isSupervised = () => process.env[DEV_SUPERVISED_ENV] === "1";
const isManagedCore = () => process.env[MANAGED_CORE_ENV] === "1";
const LISTENING_TYPE = "open-slide:listening";
function listeningMessage(port) {
	return {
		type: LISTENING_TYPE,
		port
	};
}
function listeningPort(message) {
	if (typeof message !== "object" || message === null) return null;
	const { type, port } = message;
	return type === LISTENING_TYPE && typeof port === "number" ? port : null;
}
//#endregion
//#region src/editing/slide-ops.ts
const SLIDE_ID_RE = /^[a-z0-9_-]+$/i;
/**
* True when a directory under root already uses this id, including a
* different case. ext4 keeps `Cover` and `cover` as two folders; macOS
* and Windows usually collapse them. Listing names catches both.
*/
async function slideIdTaken(root, slideId) {
	let names;
	try {
		names = await fs.readdir(root);
	} catch {
		return false;
	}
	const want = slideId.toLowerCase();
	return names.some((name) => name.toLowerCase() === want);
}
function validateSlideName(v) {
	if (typeof v !== "string") return null;
	const trimmed = v.trim();
	if (trimmed.length < 1 || trimmed.length > 80) return null;
	return trimmed;
}
function unwrapExpression(node) {
	let current = node;
	while (current && (current.type === "TSAsExpression" || current.type === "TSSatisfiesExpression")) current = current.expression;
	return current;
}
function readMetaTitleInSource(source) {
	let ast;
	try {
		ast = parse(source, {
			sourceType: "module",
			plugins: ["typescript", "jsx"],
			errorRecovery: true
		});
	} catch {
		return { kind: "unsupported" };
	}
	const body = ast.program?.body ?? [];
	for (const stmt of body) {
		if (stmt.type !== "ExportNamedDeclaration") continue;
		const decl = stmt.declaration;
		if (decl?.type !== "VariableDeclaration") continue;
		const declarations = decl.declarations ?? [];
		for (const d of declarations) {
			const id = d.id;
			if (id?.type !== "Identifier" || id.name !== "meta") continue;
			const init = unwrapExpression(d.init);
			if (init?.type !== "ObjectExpression") return { kind: "unsupported" };
			const properties = init.properties ?? [];
			for (const property of properties) {
				if (property.type !== "ObjectProperty" || property.computed) continue;
				const key = property.key;
				if ((key?.type === "Identifier" ? key.name : key?.type === "StringLiteral" ? key.value : void 0) !== "title") continue;
				const value = property.value;
				if (value?.type === "StringLiteral" && typeof value.value === "string") return {
					kind: "found",
					title: value.value
				};
				if (value?.type === "TemplateLiteral") {
					const expressions = value.expressions ?? [];
					const firstValue = (value.quasis ?? [])[0]?.value;
					const cooked = firstValue?.cooked;
					const raw = firstValue?.raw;
					if (expressions.length === 0 && typeof (cooked ?? raw) === "string") return {
						kind: "found",
						title: cooked ?? raw
					};
				}
				return { kind: "unsupported" };
			}
			return { kind: "missing" };
		}
	}
	return { kind: "missing" };
}
async function rmSlideDir(slidesRoot, slideId) {
	if (!SLIDE_ID_RE.test(slideId)) return false;
	const dir = path.resolve(slidesRoot, slideId);
	if (!dir.startsWith(slidesRoot + path.sep)) return false;
	try {
		await fs.rm(dir, {
			recursive: true,
			force: true
		});
		return true;
	} catch {
		return false;
	}
}
async function duplicateSlideDir(slidesRoot, slideId, desiredId) {
	if (!SLIDE_ID_RE.test(slideId)) return {
		ok: false,
		status: 400,
		error: "invalid slideId"
	};
	const root = path.resolve(slidesRoot);
	const srcDir = path.resolve(root, slideId);
	if (!srcDir.startsWith(root + path.sep)) return {
		ok: false,
		status: 400,
		error: "invalid slideId"
	};
	try {
		await fs.access(path.join(srcDir, "index.tsx"));
	} catch {
		return {
			ok: false,
			status: 404,
			error: "slide not found"
		};
	}
	let newId;
	if (desiredId !== void 0) {
		if (!SLIDE_ID_RE.test(desiredId)) return {
			ok: false,
			status: 400,
			error: "invalid newId"
		};
		newId = desiredId;
		if (!path.resolve(root, newId).startsWith(root + path.sep)) return {
			ok: false,
			status: 400,
			error: "invalid newId"
		};
		if (await slideIdTaken(root, newId)) return {
			ok: false,
			status: 409,
			error: "slide already exists"
		};
	} else {
		let suffix = 1;
		while (true) {
			newId = suffix === 1 ? `${slideId}-copy` : `${slideId}-copy-${suffix}`;
			if (await slideIdTaken(root, newId)) {
				suffix++;
				continue;
			}
			break;
		}
	}
	const dstDir = path.resolve(root, newId);
	if (!dstDir.startsWith(root + path.sep)) return {
		ok: false,
		status: 400,
		error: "invalid newId"
	};
	const srcEntry = path.join(srcDir, "index.tsx");
	let copiedEntrySource;
	try {
		const source = await fs.readFile(srcEntry, "utf8");
		const metaTitle = readMetaTitleInSource(source);
		if (metaTitle.kind === "unsupported") return {
			ok: false,
			status: 422,
			error: "could not update copied slide title"
		};
		const updated = updateMetaTitleInSource(source, `${metaTitle.kind === "found" ? metaTitle.title : slideId} (copy)`);
		if (updated === null) return {
			ok: false,
			status: 422,
			error: "could not update copied slide title"
		};
		copiedEntrySource = updated;
	} catch {
		return {
			ok: false,
			status: 404,
			error: "slide not found"
		};
	}
	try {
		await fs.cp(srcDir, dstDir, {
			recursive: true,
			errorOnExist: true,
			force: false
		});
		await fs.writeFile(path.join(dstDir, "index.tsx"), copiedEntrySource, "utf8");
		return {
			ok: true,
			slideId: newId
		};
	} catch (err) {
		if (err.code === "EEXIST") return {
			ok: false,
			status: 409,
			error: "slide already exists"
		};
		return {
			ok: false,
			status: 500,
			error: String(err.message ?? err)
		};
	}
}
const BLANK_SLIDE_TITLE = "Untitled";
function blankSlideSource(createdAt) {
	return `import type { Page, SlideMeta } from '@open-slide/core';

export const meta: SlideMeta = { title: ${JSON.stringify(BLANK_SLIDE_TITLE)}, createdAt: ${JSON.stringify(createdAt)} };

const Blank: Page = () => <div style={{ width: '100%', height: '100%', background: '#ffffff' }} />;

export default [Blank] satisfies Page[];
`;
}
async function createBlankSlideDir(slidesRoot) {
	const root = path.resolve(slidesRoot);
	await fs.mkdir(root, { recursive: true });
	for (let suffix = 1; suffix < 1e3; suffix++) {
		const slideId = suffix === 1 ? "untitled" : `untitled-${suffix}`;
		if (await slideIdTaken(root, slideId)) continue;
		const dir = path.join(root, slideId);
		try {
			await fs.mkdir(dir);
		} catch (err) {
			if (err.code === "EEXIST") continue;
			return {
				ok: false,
				status: 500,
				error: String(err.message ?? err)
			};
		}
		const file = path.join(dir, "index.tsx");
		await fs.writeFile(file, blankSlideSource((/* @__PURE__ */ new Date()).toISOString()), "utf8");
		return {
			ok: true,
			slideId,
			file
		};
	}
	return {
		ok: false,
		status: 409,
		error: "no free slide id"
	};
}
function slugifyTitle(title) {
	return title.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+/, "").slice(0, 48).replace(/-+$/, "");
}
async function renameSlideDir(slidesRoot, slideId, desiredId) {
	if (!SLIDE_ID_RE.test(slideId) || !SLIDE_ID_RE.test(desiredId)) return {
		ok: false,
		status: 400,
		error: "invalid slideId"
	};
	const root = path.resolve(slidesRoot);
	const from = path.resolve(root, slideId);
	if (!from.startsWith(root + path.sep)) return {
		ok: false,
		status: 400,
		error: "invalid slideId"
	};
	try {
		await fs.access(path.join(from, "index.tsx"));
	} catch {
		return {
			ok: false,
			status: 404,
			error: "slide not found"
		};
	}
	for (let suffix = 1; suffix < 1e3; suffix++) {
		const candidate = suffix === 1 ? desiredId : `${desiredId}-${suffix}`;
		if (candidate === slideId) return {
			ok: false,
			status: 409,
			error: "slide id unchanged"
		};
		if (await slideIdTaken(root, candidate)) continue;
		const to = path.join(root, candidate);
		try {
			await fs.rename(from, to);
		} catch (err) {
			const code = err.code;
			if (code === "EEXIST" || code === "ENOTEMPTY") continue;
			return {
				ok: false,
				status: 500,
				error: String(err.message ?? err)
			};
		}
		return {
			ok: true,
			slideId: candidate,
			from,
			to
		};
	}
	return {
		ok: false,
		status: 409,
		error: "no free slide id"
	};
}
function resolveSlideEntry(slidesRoot, slideId) {
	if (!SLIDE_ID_RE.test(slideId)) return null;
	const dir = path.resolve(slidesRoot, slideId);
	if (!dir.startsWith(slidesRoot + path.sep)) return null;
	return path.join(dir, "index.tsx");
}
function escapeSingleQuoted(s) {
	return s.replace(/\\/g, "\\\\").replace(/'/g, "\\'");
}
/**
* Rewrite (or insert) the `title` field in the slide module's `export const meta`.
*
* Strategy:
*   1. Find `export const meta` and brace-match its object literal.
*   2. If the object already has a `title: '...'` entry, replace the literal.
*   3. If the object exists but has no title, inject a new `title: '...'` line
*      as the first property (preserving the author's surrounding indentation).
*   4. If there is no `meta` export at all, insert a fresh one right before
*      `export default`.
*
* Returns the rewritten source, or `null` if the file shape was too surprising
* to touch safely (e.g. `export default` missing when we'd need to inject meta).
*/
function updateMetaTitleInSource(source, title) {
	const newLiteral = `'${escapeSingleQuoted(title)}'`;
	const metaStart = source.search(/export\s+const\s+meta\b/);
	if (metaStart !== -1) {
		const eqIdx = source.indexOf("=", metaStart);
		if (eqIdx === -1) return null;
		const openBrace = source.indexOf("{", eqIdx);
		if (openBrace === -1) return null;
		let depth = 0;
		let closeBrace = -1;
		for (let i = openBrace; i < source.length; i++) {
			const ch = source[i];
			if (ch === "{") depth++;
			else if (ch === "}") {
				depth--;
				if (depth === 0) {
					closeBrace = i;
					break;
				}
			}
		}
		if (closeBrace === -1) return null;
		const body = source.slice(openBrace + 1, closeBrace);
		const titleRe = /(^|[\s,{])(title\s*:\s*)(['"`])((?:\\.|(?!\3).)*)\3/;
		const match = body.match(titleRe);
		if (match) {
			const newBody = body.replace(titleRe, `${match[1]}${match[2]}${newLiteral}`);
			return source.slice(0, openBrace + 1) + newBody + source.slice(closeBrace);
		}
		const firstIndentMatch = body.match(/\n([ \t]+)\S/);
		const insertion = `\n${firstIndentMatch ? firstIndentMatch[1] : "  "}title: ${newLiteral}${body.replace(/^\s*\n?/, "").trim().length > 0 ? "," : ""}`;
		return source.slice(0, openBrace + 1) + insertion + body + source.slice(closeBrace);
	}
	const exportDefaultIdx = source.search(/export\s+default\b/);
	if (exportDefaultIdx === -1) return null;
	const insertion = `export const meta: SlideMeta = { title: ${newLiteral} };\n\n`;
	return source.slice(0, exportDefaultIdx) + insertion + source.slice(exportDefaultIdx);
}
function findDefaultExportArray(source) {
	let ast;
	try {
		ast = parse(source, {
			sourceType: "module",
			plugins: ["typescript", "jsx"],
			errorRecovery: true
		});
	} catch {
		return null;
	}
	const body = ast.program?.body ?? [];
	for (const node of body) {
		if (node.type !== "ExportDefaultDeclaration") continue;
		let inner = node.declaration;
		while (inner && (inner.type === "TSAsExpression" || inner.type === "TSSatisfiesExpression")) inner = inner.expression;
		if (inner?.type !== "ArrayExpression") return null;
		const arrayStart = inner.start;
		const arrayEnd = inner.end;
		const rawElements = inner.elements ?? [];
		const elements = [];
		for (const el of rawElements) {
			if (!el || typeof el.start !== "number" || typeof el.end !== "number") return null;
			elements.push({
				start: el.start,
				end: el.end
			});
		}
		return {
			elements,
			arrayStart,
			arrayEnd
		};
	}
	return null;
}
function pageLayoutOfSource(source) {
	const found = findDefaultExportArray(source);
	const pages = found ? found.elements.map((el) => source.slice(el.start, el.end)) : null;
	return createHash("sha1").update(JSON.stringify(pages)).digest("hex").slice(0, 16);
}
/**
* Rewrite `export default [...]` so its elements appear in the requested order.
*
* `order[i]` is the original index that should land at new position `i`. The
* function preserves each element's exact source slice (including any inline
* comments that hug an identifier) and keeps the inter-element separator slots
* in their original positions, so a 3-page array `[A, B, C]` reordered to
* `[2, 0, 1]` becomes `[C, A, B]` with the same indentation and trailing
* commas the author wrote.
*
* Returns `null` when the file's default export isn't an array literal, or the
* order is not a valid permutation of `[0, n-1]`.
*/
function reorderDefaultExportPagesInSource(source, order) {
	const found = findDefaultExportArray(source);
	if (!found) return null;
	const { elements, arrayStart, arrayEnd } = found;
	const n = elements.length;
	if (order.length !== n) return null;
	const seen = /* @__PURE__ */ new Set();
	for (const idx of order) {
		if (!Number.isInteger(idx) || idx < 0 || idx >= n) return null;
		if (seen.has(idx)) return null;
		seen.add(idx);
	}
	if (n === 0) return source;
	let identity = true;
	for (let i = 0; i < n; i++) if (order[i] !== i) {
		identity = false;
		break;
	}
	if (identity) return source;
	const prefix = source.slice(arrayStart, elements[0].start);
	const suffix = source.slice(elements[n - 1].end, arrayEnd);
	const separators = [];
	for (let i = 0; i < n - 1; i++) separators.push(source.slice(elements[i].end, elements[i + 1].start));
	const elementText = elements.map((el) => source.slice(el.start, el.end));
	let rebuilt = prefix + elementText[order[0]];
	for (let i = 1; i < n; i++) rebuilt += separators[i - 1] + elementText[order[i]];
	rebuilt += suffix;
	return source.slice(0, arrayStart) + rebuilt + source.slice(arrayEnd);
}
function findNotesArray(source) {
	let ast;
	try {
		ast = parse(source, {
			sourceType: "module",
			plugins: ["typescript", "jsx"],
			errorRecovery: true
		});
	} catch {
		return "invalid";
	}
	const body = ast.program?.body ?? [];
	for (const stmt of body) {
		if (stmt.type !== "ExportNamedDeclaration") continue;
		const decl = stmt.declaration;
		if (decl?.type !== "VariableDeclaration") continue;
		const declarations = decl.declarations ?? [];
		for (const d of declarations) {
			const id = d.id;
			if (id?.type !== "Identifier" || id.name !== "notes") continue;
			const init = d.init;
			if (init?.type !== "ArrayExpression") return "invalid";
			const arrayStart = init.start;
			const arrayEnd = init.end;
			if (typeof arrayStart !== "number" || typeof arrayEnd !== "number") return "invalid";
			const rawElements = init.elements ?? [];
			const elementTexts = [];
			for (const el of rawElements) {
				if (el === null) {
					elementTexts.push("undefined");
					continue;
				}
				if (el.type === "SpreadElement") return "invalid";
				const start = el.start;
				const end = el.end;
				if (typeof start !== "number" || typeof end !== "number") return "invalid";
				elementTexts.push(source.slice(start, end));
			}
			return {
				arrayStart,
				arrayEnd,
				elementTexts
			};
		}
	}
	return null;
}
/**
* Reorder `export const notes = [...]` to follow the page-array reorder.
*
* `order[i]` is the original page index that should land at new position `i`.
* The notes array is index-aligned with the pages array but may be shorter
* (trailing `undefined` slots are routinely trimmed). Missing elements are
* treated as `undefined`, and trailing `undefined` is trimmed again after
* reordering to keep the file tidy.
*
* Returns the rewritten source, the original source if no `notes` export
* exists or the reorder is a no-op, or `null` if the `notes` export's shape
* is too surprising to touch safely.
*/
function reorderNotesArrayInSource(source, order) {
	for (const idx of order) if (!Number.isInteger(idx) || idx < 0) return null;
	const found = findNotesArray(source);
	if (found === "invalid") return null;
	if (found === null) return source;
	const { arrayStart, arrayEnd, elementTexts } = found;
	const pick = (i) => i >= 0 && i < elementTexts.length ? elementTexts[i] : "undefined";
	return rebuildNotesArray(source, arrayStart, arrayEnd, order.map(pick));
}
/**
* Remove the note aligned with the page at `index` so the `notes` export stays
* index-aligned with `export default [...]` after a page deletion. Mirrors
* {@link removePageFromDefaultExportInSource}.
*
* Returns the rewritten source, the original source if no `notes` export exists
* or the index falls past the recorded notes, or `null` if the `notes` export's
* shape is too surprising to touch safely.
*/
function removeNotesElementInSource(source, index) {
	if (!Number.isInteger(index) || index < 0) return null;
	const found = findNotesArray(source);
	if (found === "invalid") return null;
	if (found === null) return source;
	const { arrayStart, arrayEnd, elementTexts } = found;
	if (index >= elementTexts.length) return source;
	const next = elementTexts.slice();
	next.splice(index, 1);
	return rebuildNotesArray(source, arrayStart, arrayEnd, next);
}
/**
* Duplicate the note aligned with the page at `index`, inserting the copy right
* after it so the `notes` export stays index-aligned with `export default [...]`
* after a page duplication. Mirrors {@link duplicatePageInDefaultExportInSource}.
*
* Returns the rewritten source, the original source if no `notes` export exists
* or the index falls past the recorded notes (the new slot and everything after
* it are absent, so nothing shifts), or `null` if the shape is too surprising.
*/
function duplicateNotesElementInSource(source, index) {
	if (!Number.isInteger(index) || index < 0) return null;
	const found = findNotesArray(source);
	if (found === "invalid") return null;
	if (found === null) return source;
	const { arrayStart, arrayEnd, elementTexts } = found;
	if (index >= elementTexts.length) return source;
	const next = elementTexts.slice();
	next.splice(index + 1, 0, next[index]);
	return rebuildNotesArray(source, arrayStart, arrayEnd, next);
}
function rebuildNotesArray(source, arrayStart, arrayEnd, elements) {
	const trimmed = elements.slice();
	while (trimmed.length > 0 && trimmed[trimmed.length - 1] === "undefined") trimmed.pop();
	const replacement = trimmed.length === 0 ? "[]" : `[\n${trimmed.map((s) => `  ${s},`).join("\n")}\n]`;
	if (replacement === source.slice(arrayStart, arrayEnd)) return source;
	return source.slice(0, arrayStart) + replacement + source.slice(arrayEnd);
}
/**
* Remove the element at `index` from `export default [...]`.
*
* Preserves the source slice of every other element, dropping the separator
* immediately following the removed element (or the preceding one when the
* removed element is the last). Returns `null` when the default export isn't
* an array literal or `index` is out of range.
*/
function removePageFromDefaultExportInSource(source, index) {
	const found = findDefaultExportArray(source);
	if (!found) return null;
	const { elements, arrayStart, arrayEnd } = found;
	const n = elements.length;
	if (!Number.isInteger(index) || index < 0 || index >= n) return null;
	if (n === 1) return `${source.slice(0, arrayStart)}[]${source.slice(arrayEnd)}`;
	const prefix = source.slice(arrayStart, elements[0].start);
	const suffix = source.slice(elements[n - 1].end, arrayEnd);
	const separators = [];
	for (let i = 0; i < n - 1; i++) separators.push(source.slice(elements[i].end, elements[i + 1].start));
	const elementText = elements.map((el) => source.slice(el.start, el.end));
	const keptElements = [];
	const keptSeparators = [];
	for (let i = 0; i < n; i++) {
		if (i === index) continue;
		keptElements.push(elementText[i]);
	}
	for (let i = 0; i < n - 1; i++) {
		if (index === n - 1 ? i === n - 2 : i === index) continue;
		keptSeparators.push(separators[i]);
	}
	let rebuilt = prefix + keptElements[0];
	for (let i = 1; i < keptElements.length; i++) rebuilt += keptSeparators[i - 1] + keptElements[i];
	rebuilt += suffix;
	return source.slice(0, arrayStart) + rebuilt + source.slice(arrayEnd);
}
function chooseInsertSeparator(prefix, existingSeparators) {
	const sample = existingSeparators.find((s) => s.includes(","));
	if (sample) return sample;
	if (prefix.includes("\n")) {
		const m = prefix.match(/\n([ \t]*)$/);
		return `,\n${m ? m[1] : "  "}`;
	}
	return ", ";
}
/**
* Duplicate the element at `index` in `export default [...]`, inserting the
* copy immediately after the original. Reuses an existing inter-element
* separator when one is available so the cloned entry matches the surrounding
* indentation. Returns `null` when the default export isn't an array literal
* or `index` is out of range.
*/
function duplicatePageInDefaultExportInSource(source, index) {
	const found = findDefaultExportArray(source);
	if (!found) return null;
	const { elements, arrayStart, arrayEnd } = found;
	const n = elements.length;
	if (!Number.isInteger(index) || index < 0 || index >= n) return null;
	const prefix = source.slice(arrayStart, elements[0].start);
	const suffix = source.slice(elements[n - 1].end, arrayEnd);
	const separators = [];
	for (let i = 0; i < n - 1; i++) separators.push(source.slice(elements[i].end, elements[i + 1].start));
	const elementText = elements.map((el) => source.slice(el.start, el.end));
	const insertSep = chooseInsertSeparator(prefix, separators);
	const newElements = [];
	const newSeparators = [];
	for (let i = 0; i < n; i++) {
		newElements.push(elementText[i]);
		if (i === index) {
			newElements.push(elementText[i]);
			newSeparators.push(insertSep);
		}
		if (i < n - 1) newSeparators.push(separators[i]);
	}
	let rebuilt = prefix + newElements[0];
	for (let i = 1; i < newElements.length; i++) rebuilt += newSeparators[i - 1] + newElements[i];
	rebuilt += suffix;
	return source.slice(0, arrayStart) + rebuilt + source.slice(arrayEnd);
}
//#endregion
//#region src/files/short-id.ts
function shortId(prefix) {
	return `${prefix}-${randomUUID().replace(/-/g, "").slice(0, 8)}`;
}
//#endregion
//#region src/files/folders.ts
const FOLDER_ID_RE = /^f-[a-f0-9]{8}$/;
const COLOR_RE = /^#[0-9a-fA-F]{6}$/;
function foldersManifestPath(slidesRoot) {
	return path.join(slidesRoot, ".folders.json");
}
function emptyManifest() {
	return {
		folders: [],
		assignments: {}
	};
}
async function readManifest(file) {
	try {
		const raw = await fs.readFile(file, "utf8");
		const parsed = JSON.parse(raw);
		return {
			folders: Array.isArray(parsed.folders) ? parsed.folders : [],
			assignments: parsed.assignments && typeof parsed.assignments === "object" ? parsed.assignments : {}
		};
	} catch (err) {
		if (err.code === "ENOENT") return emptyManifest();
		throw err;
	}
}
async function writeManifest(file, manifest) {
	await fs.mkdir(path.dirname(file), { recursive: true });
	await fs.writeFile(file, `${JSON.stringify(manifest, null, 2)}\n`, "utf8");
}
function newFolderId() {
	return shortId("f");
}
function validateName(v) {
	if (typeof v !== "string") return null;
	const trimmed = v.trim();
	if (trimmed.length < 1 || trimmed.length > 40) return null;
	return trimmed;
}
function validateReorder(v, current) {
	if (!Array.isArray(v) || v.length !== current.length) return null;
	const known = new Set(current.map((f) => f.id));
	const seen = /* @__PURE__ */ new Set();
	const out = [];
	for (const id of v) {
		if (typeof id !== "string" || !FOLDER_ID_RE.test(id)) return null;
		if (!known.has(id) || seen.has(id)) return null;
		seen.add(id);
		out.push(id);
	}
	return out;
}
function validateIcon(v) {
	if (!v || typeof v !== "object") return null;
	const icon = v;
	if (icon.type === "emoji") {
		if (typeof icon.value !== "string") return null;
		if (icon.value.length < 1 || icon.value.length > 8) return null;
		return {
			type: "emoji",
			value: icon.value
		};
	}
	if (icon.type === "color") {
		if (typeof icon.value !== "string" || !COLOR_RE.test(icon.value)) return null;
		return {
			type: "color",
			value: icon.value
		};
	}
	return null;
}
//#endregion
//#region src/vite/routes/context.ts
function makeContext(opts) {
	const userCwd = opts.userCwd;
	const slidesDir = opts.slidesDir ?? "slides";
	const assetsDir = opts.assetsDir ?? "assets";
	const slidesRoot = path.resolve(userCwd, slidesDir);
	return {
		userCwd,
		slidesDir,
		slidesRoot,
		globalAssetsRoot: path.resolve(userCwd, assetsDir),
		manifestPath: foldersManifestPath(slidesRoot),
		coreVersion: opts.coreVersion,
		agentEnabled: opts.agentEnabled
	};
}
var BodyTooLargeError = class extends Error {
	constructor() {
		super("request body too large");
		this.name = "BodyTooLargeError";
	}
};
async function readBody(req, limit = Number.POSITIVE_INFINITY) {
	return await new Promise((resolve, reject) => {
		const chunks = [];
		let size = 0;
		req.on("data", (c) => {
			size += c.length;
			if (size > limit) {
				req.destroy();
				reject(new BodyTooLargeError());
				return;
			}
			chunks.push(c);
		});
		req.on("end", () => {
			const raw = Buffer.concat(chunks).toString("utf8");
			if (!raw) return resolve({});
			try {
				resolve(JSON.parse(raw));
			} catch (e) {
				reject(e);
			}
		});
		req.on("error", reject);
	});
}
function json(res, status, body) {
	res.statusCode = status;
	res.setHeader("content-type", "application/json");
	res.end(JSON.stringify(body));
}
function resolveSlideEntryPath(ctx, slideId) {
	return resolveSlideEntry(ctx.slidesRoot, slideId);
}
async function readSlideSource(file) {
	try {
		return await fs.readFile(file, "utf8");
	} catch (err) {
		if (err.code === "ENOENT") return null;
		throw err;
	}
}
//#endregion
//#region src/vite/routes/restart.ts
const executionId = randomUUID();
function registerRestartRoutes(server) {
	server.middlewares.use("/__server-status", (req, res, next) => {
		if ((req.method ?? "GET") !== "GET") return next();
		res.setHeader("cache-control", "no-store");
		json(res, 200, {
			executionId,
			canRestart: isSupervised()
		});
	});
	server.middlewares.use("/__restart-server", (req, res, next) => {
		if ((req.method ?? "GET") !== "POST") return next();
		const guard = validateMutationRequest(req);
		if (!guard.ok) return json(res, guard.status, { error: guard.error });
		if (!isSupervised()) return json(res, 409, { error: "dev server was not started by the open-slide CLI" });
		res.on("finish", () => process.exit(52));
		json(res, 200, { restarting: true });
	});
}
//#endregion
//#region src/vite/routes/update.ts
const PKG = "@open-slide/core";
const CACHE_TTL_MS = 6e5;
const COMMAND_TIMEOUT_MS = 3e5;
const RELEASES_URL = process.env.OPEN_SLIDE_RELEASES_URL ?? "https://open-slide.dev/api/releases";
let cache = null;
let releasesCache = null;
let job = {
	phase: "idle",
	target: null,
	error: null
};
function parseSemver(v) {
	const m = /^v?(\d+)\.(\d+)\.(\d+)/.exec(v.trim());
	if (!m) return null;
	return [
		Number(m[1]),
		Number(m[2]),
		Number(m[3])
	];
}
function compareVersions(a, b) {
	const x = parseSemver(a);
	const y = parseSemver(b);
	if (!x || !y) return 0;
	for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] - y[i];
	return 0;
}
function isOutdated(current, latest) {
	if (!parseSemver(current) || !parseSemver(latest)) return false;
	return compareVersions(latest, current) > 0;
}
async function fetchLatest(now) {
	if (cache && now - cache.at < CACHE_TTL_MS) return cache.latest;
	try {
		const res = await fetch(`https://registry.npmjs.org/${PKG}/latest`, {
			signal: AbortSignal.timeout(3e3),
			headers: { accept: "application/json" }
		});
		if (!res.ok) throw new Error(`registry ${res.status}`);
		const body = await res.json();
		const latest = typeof body.version === "string" ? body.version : null;
		cache = {
			at: now,
			latest
		};
		return latest;
	} catch {
		return cache?.latest ?? null;
	}
}
function httpsUrl(value) {
	if (typeof value !== "string") return null;
	try {
		return new URL(value).protocol === "https:" ? value : null;
	} catch {
		return null;
	}
}
function text(value) {
	return typeof value === "string" && value.trim() ? value.trim() : null;
}
function positive(value) {
	return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
}
function sanitizeCover(value) {
	if (typeof value !== "object" || value === null) return null;
	const { url, width, height, alt } = value;
	const src = httpsUrl(url);
	const w = positive(width);
	const h = positive(height);
	if (!src || !w || !h) return null;
	return {
		url: src,
		width: w,
		height: h,
		alt: text(alt) ?? ""
	};
}
function sanitizePatch(value) {
	if (typeof value !== "object" || value === null) return null;
	const { version, note } = value;
	const body = text(note);
	if (typeof version !== "string" || !parseSemver(version) || !body) return null;
	return {
		version,
		note: body
	};
}
function sanitizeReleases(body) {
	const list = body?.releases;
	if (!Array.isArray(list)) return [];
	const releases = [];
	for (const item of list) {
		if (typeof item !== "object" || item === null) continue;
		const { version, title, summary, highlights, image, url, patches } = item;
		if (typeof version !== "string" || !parseSemver(version)) continue;
		releases.push({
			version,
			title: text(title) ?? `v${version}`,
			summary: text(summary),
			highlights: Array.isArray(highlights) ? highlights.map(text).filter((h) => h !== null) : [],
			image: sanitizeCover(image),
			url: httpsUrl(url),
			patches: Array.isArray(patches) ? patches.map(sanitizePatch).filter((p) => p !== null) : []
		});
	}
	return releases;
}
function inRange(version, from, to) {
	return compareVersions(version, from) > 0 && compareVersions(version, to) <= 0;
}
function selectReleases(releases, from, to) {
	const selected = [];
	for (const release of releases) {
		if (from === null) {
			if (![release.version, ...release.patches.map((p) => p.version)].some((v) => compareVersions(v, to) === 0)) continue;
			const patches = release.patches.filter((p) => compareVersions(p.version, to) <= 0);
			selected.push({
				...release,
				patches
			});
			continue;
		}
		const patches = release.patches.filter((p) => inRange(p.version, from, to));
		if (inRange(release.version, from, to)) selected.push({
			...release,
			patches
		});
		else if (patches.length > 0 && compareVersions(release.version, to) <= 0) selected.push({
			...release,
			summary: null,
			highlights: [],
			image: null,
			patches
		});
	}
	return selected.sort((a, b) => compareVersions(b.version, a.version));
}
async function fetchReleases(now) {
	if (releasesCache && now - releasesCache.at < CACHE_TTL_MS) return releasesCache.releases;
	try {
		const res = await fetch(RELEASES_URL, {
			signal: AbortSignal.timeout(4e3),
			headers: { accept: "application/json" }
		});
		if (!res.ok) throw new Error(`releases ${res.status}`);
		const releases = sanitizeReleases(await res.json());
		releasesCache = {
			at: now,
			releases
		};
		return releases;
	} catch {
		return releasesCache?.releases ?? null;
	}
}
async function fileExists(file) {
	try {
		await fs.access(file);
		return true;
	} catch {
		return false;
	}
}
const LOCKFILES = [
	["pnpm-lock.yaml", "pnpm"],
	["yarn.lock", "yarn"],
	["bun.lockb", "bun"],
	["bun.lock", "bun"],
	["package-lock.json", "npm"]
];
async function detectPackageManager(cwd) {
	const ua = process.env.npm_config_user_agent ?? "";
	if (ua.startsWith("pnpm")) return "pnpm";
	if (ua.startsWith("yarn")) return "yarn";
	if (ua.startsWith("bun")) return "bun";
	if (ua.startsWith("npm")) return "npm";
	let dir = cwd;
	while (true) {
		for (const [lockfile, pm] of LOCKFILES) if (await fileExists(path.join(dir, lockfile))) return pm;
		const parent = path.dirname(dir);
		if (parent === dir) return "npm";
		dir = parent;
	}
}
function updateCommandFor(packageManager) {
	switch (packageManager) {
		case "pnpm": return {
			cmd: "pnpm",
			args: ["add", `${PKG}@latest`]
		};
		case "yarn": return {
			cmd: "yarn",
			args: ["add", `${PKG}@latest`]
		};
		case "bun": return {
			cmd: "bun",
			args: ["add", `${PKG}@latest`]
		};
		case "npm": return {
			cmd: "npm",
			args: ["install", `${PKG}@latest`]
		};
	}
}
function localOpenSlideCommand(cwd) {
	const bin = process.platform === "win32" ? "open-slide.cmd" : "open-slide";
	return {
		cmd: path.join(cwd, "node_modules", ".bin", bin),
		args: ["sync:skills"]
	};
}
function formatCommand(spec) {
	return [spec.cmd, ...spec.args].join(" ");
}
async function runCommand(spec, cwd, timeoutMs = COMMAND_TIMEOUT_MS) {
	await new Promise((resolve, reject) => {
		const child = spawn(spec.cmd, spec.args, {
			cwd,
			env: process.env,
			shell: process.platform === "win32",
			stdio: [
				"ignore",
				"ignore",
				"pipe"
			],
			windowsHide: true
		});
		let stderr = "";
		const timer = setTimeout(() => {
			child.kill();
			reject(/* @__PURE__ */ new Error(`${formatCommand(spec)} timed out`));
		}, timeoutMs);
		child.stderr.on("data", (chunk) => {
			stderr += chunk.toString("utf8");
			if (stderr.length > 2e3) stderr = stderr.slice(-2e3);
		});
		child.on("error", (err) => {
			clearTimeout(timer);
			reject(err);
		});
		child.on("close", (code) => {
			clearTimeout(timer);
			if (code === 0) {
				resolve();
				return;
			}
			const detail = stderr.trim();
			reject(new Error(detail || `${formatCommand(spec)} exited with code ${code ?? "unknown"}`));
		});
	});
}
function isBusy(phase) {
	return phase === "installing" || phase === "syncing" || phase === "restarting";
}
function updateStatus() {
	return {
		executionId,
		canRestart: isSupervised(),
		...job
	};
}
async function runUpdate(ctx) {
	job = {
		phase: "installing",
		target: cache?.latest ?? null,
		error: null
	};
	try {
		job.target = await fetchLatest(Date.now()) ?? job.target;
		await runCommand(updateCommandFor(await detectPackageManager(ctx.userCwd)), ctx.userCwd);
		job.phase = "syncing";
		await runCommand(localOpenSlideCommand(ctx.userCwd), ctx.userCwd);
		cache = null;
	} catch (err) {
		job = {
			...job,
			phase: "error",
			error: err instanceof Error ? err.message : "update failed"
		};
		return;
	}
	if (!isSupervised()) {
		job.phase = "done";
		return;
	}
	job.phase = "restarting";
	setTimeout(() => process.exit(52), 300);
}
function registerUpdateRoutes(server, ctx) {
	server.middlewares.use("/__update-check", async (req, res, next) => {
		if ((req.method ?? "GET") !== "GET") return next();
		const latest = isManagedCore() ? null : await fetchLatest(Date.now());
		const result = {
			current: ctx.coreVersion,
			latest,
			outdated: latest ? isOutdated(ctx.coreVersion, latest) : false
		};
		res.setHeader("cache-control", "no-store");
		json(res, 200, result);
	});
	server.middlewares.use("/__update-package", (req, res, next) => {
		const method = req.method ?? "GET";
		if (method === "GET") {
			res.setHeader("cache-control", "no-store");
			return json(res, 200, updateStatus());
		}
		if (method !== "POST") return next();
		const guard = validateMutationRequest(req);
		if (!guard.ok) return json(res, guard.status, { error: guard.error });
		if (isManagedCore()) return json(res, 409, { error: "open-slide is updated by the app that runs it." });
		if (!isBusy(job.phase)) runUpdate(ctx);
		json(res, 200, updateStatus());
	});
	server.middlewares.use("/__release-notes", async (req, res, next) => {
		if ((req.method ?? "GET") !== "GET") return next();
		const params = new URL(req.url ?? "/", "http://localhost").searchParams;
		const to = params.get("to") ?? ctx.coreVersion;
		const from = params.get("from");
		if (!parseSemver(to) || from !== null && !parseSemver(from)) return json(res, 400, { error: "invalid version" });
		const releases = await fetchReleases(Date.now());
		res.setHeader("cache-control", "no-store");
		json(res, 200, { releases: releases ? selectReleases(releases, from, to) : null });
	});
}
//#endregion
export { renameSlideDir as A, DEV_SUPERVISED_ENV as B, duplicateNotesElementInSource as C, readMetaTitleInSource as D, pageLayoutOfSource as E, slugifyTitle as F, listeningPort as G, isManagedCore as H, updateMetaTitleInSource as I, isLoopbackRequest as K, validateSlideName as L, reorderNotesArrayInSource as M, resolveSlideEntry as N, removeNotesElementInSource as O, rmSlideDir as P, AGENT_MODULES_ENV as R, createBlankSlideDir as S, duplicateSlideDir as T, isSupervised as U, SHUTDOWN_GRACE_MS as V, listeningMessage as W, validateReorder as _, BodyTooLargeError as a, BLANK_SLIDE_TITLE as b, readBody as c, FOLDER_ID_RE as d, foldersManifestPath as f, validateName as g, validateIcon as h, registerRestartRoutes as i, reorderDefaultExportPagesInSource as j, removePageFromDefaultExportInSource as k, readSlideSource as l, readManifest as m, registerUpdateRoutes as n, json as o, newFolderId as p, validateMutationRequest as q, runCommand as r, makeContext as s, detectPackageManager as t, resolveSlideEntryPath as u, writeManifest as v, duplicatePageInDefaultExportInSource as w, SLIDE_ID_RE as x, shortId as y, CACHE_DIR_ENV as z };
