import { n as defaultDesign } from "./design-Cpqx7SJs.js";
import { A as renameSlideDir, C as duplicateNotesElementInSource, D as readMetaTitleInSource, E as pageLayoutOfSource, F as slugifyTitle, H as isManagedCore, I as updateMetaTitleInSource, K as isLoopbackRequest, L as validateSlideName, M as reorderNotesArrayInSource, N as resolveSlideEntry, O as removeNotesElementInSource, P as rmSlideDir, S as createBlankSlideDir, T as duplicateSlideDir, V as SHUTDOWN_GRACE_MS, _ as validateReorder, a as BodyTooLargeError, c as readBody, d as FOLDER_ID_RE, f as foldersManifestPath, g as validateName, h as validateIcon, i as registerRestartRoutes, j as reorderDefaultExportPagesInSource, k as removePageFromDefaultExportInSource, l as readSlideSource, m as readManifest, n as registerUpdateRoutes, o as json, p as newFolderId, q as validateMutationRequest, r as runCommand, s as makeContext, t as detectPackageManager, u as resolveSlideEntryPath, v as writeManifest, w as duplicatePageInDefaultExportInSource, x as SLIDE_ID_RE, y as shortId } from "./update-ZPQ9zEpw.js";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { existsSync, readFileSync, rmSync, statSync } from "node:fs";
import { spawn } from "node:child_process";
import fs from "node:fs/promises";
import { randomBytes, randomUUID } from "node:crypto";
import { parse } from "@babel/parser";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import os from "node:os";
import fg from "fast-glob";
import { loadConfigFromFile, normalizePath } from "vite";
import * as t from "@babel/types";
import { isJSXElement, isJSXFragment } from "@babel/types";
//#region src/editing/placeholder-id.ts
const UNTITLED_SLIDE_ID_RE = /^untitled(-\d+)?$/;
//#endregion
//#region src/agent/provider.ts
var ProviderUnavailableError = class extends Error {
	constructor(provider) {
		super(`${provider.name} is not connected: install ${provider.sdkPackage} in this workspace to use it from the agent panel.`);
		this.name = "ProviderUnavailableError";
	}
};
const DETAIL_MAX = 400;
function clipDetail(value) {
	if (value === void 0 || value === null) return null;
	const text = typeof value === "string" ? value : safeJson(value);
	if (!text) return null;
	const oneLine = text.replace(/\s+/g, " ").trim();
	return oneLine.length > DETAIL_MAX ? `${oneLine.slice(0, 399)}…` : oneLine;
}
function safeJson(value) {
	try {
		return JSON.stringify(value);
	} catch {
		return String(value);
	}
}
function isInsideRoots(cwd, file, roots) {
	if (typeof file !== "string" || !file) return false;
	const resolved = path.resolve(cwd, file);
	return roots.some((root) => {
		const rel = path.relative(root, resolved);
		return rel === "" || !rel.startsWith("..") && !path.isAbsolute(rel);
	});
}
function relativeToCwd(cwd, file) {
	if (typeof file !== "string" || !file) return null;
	const normalizedCwd = cwd.replace(/[\\/]+$/, "");
	if (file.startsWith(normalizedCwd)) return file.slice(normalizedCwd.length).replace(/^[\\/]+/, "") || ".";
	return file;
}
function parseQuestions(input) {
	const raw = Array.isArray(input.questions) ? input.questions : [];
	const questions = [];
	for (const q of raw) {
		if (!q || typeof q !== "object") continue;
		const r = q;
		const options = Array.isArray(r.options) ? r.options.map((o) => {
			if (!o || typeof o !== "object") return null;
			const opt = o;
			if (typeof opt.label !== "string") return null;
			return {
				label: opt.label,
				description: typeof opt.description === "string" ? opt.description : void 0
			};
		}).filter((o) => o !== null) : [];
		if (typeof r.question !== "string") continue;
		questions.push({
			header: typeof r.header === "string" ? r.header : "",
			question: r.question,
			options,
			multiSelect: r.multiSelect === true
		});
	}
	return questions;
}
//#endregion
//#region src/agent/prompt.ts
const PAGE_BY_PAGE = "Write a new deck page by page so the user can follow along on the canvas: first replace the file with the imports, meta (keeping its existing createdAt), design and the cover page only, then add each remaining page with its own separate edit, keeping the file compiling after every write.";
const DECK_SLUG = "This deck's folder still has a placeholder name. Never rename or move the folder yourself: once the deck has content, end your final reply with a slug for it on a line of its own as <deck-slug>short-kebab-case-english-slug</deck-slug>, and open-slide renames the folder from it.";
function systemPromptAppend(askInstruction) {
	return [
		"You are running inside the open-slide dev server, driven from its in-app agent panel in the browser rather than a terminal.",
		"The workspace is an open-slide project: decks live under slides/<id>/index.tsx and the dev server hot-reloads every edit, so the user sees changes immediately.",
		"Use the project skills: create-slide to draft a new deck, apply-comments to resolve @slide-comment markers left by the inspector, create-theme for themes, and slide-authoring as the technical reference before writing a page.",
		PAGE_BY_PAGE,
		"Keep replies short and concrete: the panel is narrow. Prefer doing the work over describing it, and finish with a one-line summary of what changed.",
		askInstruction
	].join(" ");
}
function buildTurnPrompt(text, context) {
	const lines = contextLines(context);
	if (lines.length === 0) return text;
	return `${text}\n\n<open-slide-context>\n${lines.join("\n")}\n</open-slide-context>`;
}
const escapeTag = (s) => s.replace(/</g, "&lt;");
function contextLines(context) {
	if (!context?.slideId) return [];
	const file = `slides/${context.slideId}/index.tsx`;
	const lines = [];
	if (context.newDeck) {
		lines.push(`${file} is a blank deck created for this request. Draft the deck the user describes into it with the create-slide skill: replace the placeholder page, keep the slide id, and do not create another folder.`, "Ask the create-slide scoping questions in a single round, only for what the request leaves unclear; skip any it already answers.", PAGE_BY_PAGE, DECK_SLUG);
		return lines;
	}
	lines.push(`The user is viewing slide "${context.slideId}": ${file}.`);
	if (UNTITLED_SLIDE_ID_RE.test(context.slideId)) lines.push(DECK_SLUG);
	if (context.slideTitle) lines.push(`<slide-title>${escapeTag(context.slideTitle)}</slide-title>`);
	if (context.pageNumber && context.totalPages) lines.push(`They are on page ${context.pageNumber} of ${context.totalPages} (0-based index ${context.pageNumber - 1} in the default export array).`);
	if (context.selection) {
		const { line, column, tagName, text } = context.selection;
		lines.push(`They have selected a <${escapeTag(tagName)}> element at ${file}:${line}:${column}.${text ? " Its text is in <selected-text>." : ""} "This element" refers to it.`);
		if (text) lines.push(`<selected-text>${escapeTag(text)}</selected-text>`);
	}
	if (context.pendingComments) lines.push(`There are ${context.pendingComments} pending @slide-comment markers in this slide's source.`);
	return lines;
}
const DECK_SLUG_RE = /\s*<deck-slug>\s*([^<]*?)\s*<\/deck-slug>\s*/gi;
function extractDeckSlug(text) {
	let slug = null;
	for (const match of text.matchAll(DECK_SLUG_RE)) slug = match[1] || slug;
	return slug;
}
function stripDeckSlug(text) {
	return text.replace(DECK_SLUG_RE, "\n").replace(/\s*<deck-slug>[^<]*$/i, "").trimEnd();
}
const QUESTIONS_RE = /<open-slide-questions>([\s\S]*?)<\/open-slide-questions>/i;
const TEXT_QUESTIONS_INSTRUCTION = "You cannot ask the user anything interactively here, and nothing you print in the middle of a turn can be answered. When you need answers before continuing, stop working and end your turn with a final message holding only an <open-slide-questions> block: a JSON array of at most 4 questions shaped like [{\"header\":\"Pages\",\"question\":\"How many pages?\",\"multiSelect\":false,\"options\":[{\"label\":\"6-10 (Recommended)\",\"description\":\"Standard length\"}]}], each with 2 to 4 options, written in the user's language. The panel shows them as a form and sends the answers back as your next message. Write nothing after the block and do not continue the task in the same turn.";
function extractQuestionBlock(text) {
	const match = QUESTIONS_RE.exec(text);
	if (!match) return null;
	const body = match[1].trim().replace(/^```(?:json)?\s*/i, "").replace(/\s*```$/, "");
	let raw;
	try {
		raw = JSON.parse(body);
	} catch {
		return null;
	}
	const questions = parseQuestions({ questions: Array.isArray(raw) ? raw : raw?.questions });
	if (questions.length === 0) return null;
	return {
		text: text.replace(QUESTIONS_RE, "").trim(),
		questions
	};
}
function answersPrompt(questions, answers) {
	if (!answers) return "I skipped your questions. Continue the task with your best judgement and sensible defaults.";
	return `My answers:\n${questions.map((q) => `- ${q.question} ${answers[q.question] || "(no answer)"}`).join("\n")}\n\nContinue the task with these answers.`;
}
function editedPrompt(original, text) {
	return `I went back and edited an earlier message of mine. Treat everything after it in this conversation, including your replies, as discarded, and respond to the edited version instead. Files keep whatever changes were already made.\n\n<original-message>\n${escapeTag(original)}\n</original-message>\n\n${text}`;
}
function rewoundPrompt(text) {
	return `${text}\n\n<open-slide-note>I went back and edited this message. Files keep the changes made after it in the discarded part of this conversation, so read the current files before editing them.</open-slide-note>`;
}
//#endregion
//#region src/agent/detect.ts
const IS_WINDOWS = process.platform === "win32";
const VERSION_TIMEOUT_MS = 5e3;
function findOnPath(command, env = process.env, accept = () => true) {
	const dirs = (env.PATH ?? env.Path ?? "").split(path.delimiter).filter(Boolean);
	const exts = IS_WINDOWS ? (env.PATHEXT ?? ".EXE;.CMD;.BAT;.COM").split(";") : [""];
	for (const dir of dirs) for (const ext of exts) {
		const candidate = path.join(dir, command + ext.toLowerCase());
		try {
			if (statSync(candidate, { throwIfNoEntry: false })?.isFile() && accept(candidate)) return candidate;
		} catch {}
	}
	return null;
}
function findSpawnableCli(command, env = process.env) {
	if (!IS_WINDOWS) return findOnPath(command, env);
	return findOnPath(command, env, (candidate) => candidate.toLowerCase().endsWith(".exe"));
}
const versionCache = /* @__PURE__ */ new Map();
function commandVersion(file) {
	let cached = versionCache.get(file);
	if (!cached) {
		cached = readVersion(file);
		versionCache.set(file, cached);
	}
	return cached;
}
function versionSpawnSpec(file, isWindows = IS_WINDOWS) {
	if (isWindows && /\.(cmd|bat)$/i.test(file)) return {
		file: `"${file}" --version`,
		args: [],
		shell: true
	};
	return {
		file,
		args: ["--version"]
	};
}
function readVersion(file) {
	return new Promise((resolve) => {
		let out = "";
		const spec = versionSpawnSpec(file);
		let child;
		try {
			child = spec.shell ? spawn(spec.file, {
				stdio: [
					"ignore",
					"pipe",
					"pipe"
				],
				shell: true,
				windowsHide: true
			}) : spawn(spec.file, spec.args, {
				stdio: [
					"ignore",
					"pipe",
					"pipe"
				],
				windowsHide: true
			});
		} catch {
			resolve(null);
			return;
		}
		const timer = setTimeout(() => {
			child.kill();
			resolve(null);
		}, VERSION_TIMEOUT_MS);
		child.stdout?.on("data", (c) => {
			out += c.toString("utf8");
		});
		child.stderr?.on("data", (c) => {
			out += c.toString("utf8");
		});
		child.on("error", () => {
			clearTimeout(timer);
			resolve(null);
		});
		child.on("close", () => {
			clearTimeout(timer);
			resolve(parseVersion(out));
		});
	});
}
function parseVersion(output) {
	const m = /(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)/.exec(output);
	return m ? m[1] : null;
}
function versionAtLeast(version, floor) {
	if (!version) return false;
	const parts = (v) => v.split(/[-+]/)[0].split(".").map(Number);
	const have = parts(version);
	const need = parts(floor);
	for (let i = 0; i < need.length; i++) {
		const a = have[i] ?? 0;
		if (Number.isNaN(a)) return false;
		if (a !== need[i]) return a > need[i];
	}
	return true;
}
function entryFromPackageJson(pkg) {
	const root = pickExport(pkg.exports);
	if (root) return root;
	return pkg.module ?? pkg.main ?? null;
}
function pickExport(exportsField) {
	if (!exportsField) return null;
	if (typeof exportsField === "string") return exportsField;
	if (typeof exportsField !== "object") return null;
	const record = exportsField;
	return pickCondition(Object.keys(record).some((k) => k.startsWith(".")) ? record["."] : exportsField);
}
function pickCondition(target) {
	if (!target) return null;
	if (typeof target === "string") return target;
	if (Array.isArray(target)) {
		for (const t of target) {
			const hit = pickCondition(t);
			if (hit) return hit;
		}
		return null;
	}
	if (typeof target !== "object") return null;
	const record = target;
	for (const key of [
		"import",
		"node",
		"default",
		"require"
	]) if (key in record) {
		const hit = pickCondition(record[key]);
		if (hit) return hit;
	}
	return null;
}
function resolveWorkspacePackage(userCwd, name) {
	let dir = path.resolve(userCwd);
	while (true) {
		const pkgDir = path.join(dir, "node_modules", name);
		if (existsSync(path.join(pkgDir, "package.json"))) return readPackageAt(pkgDir);
		const parent = path.dirname(dir);
		if (parent === dir) return null;
		dir = parent;
	}
}
function readPackageAt(pkgDir) {
	let pkg;
	try {
		pkg = JSON.parse(readFileSync(path.join(pkgDir, "package.json"), "utf8"));
	} catch {
		return null;
	}
	const entry = entryFromPackageJson(pkg);
	if (!entry) return null;
	return {
		dir: pkgDir,
		version: pkg.version ?? "0.0.0",
		entry: path.resolve(pkgDir, entry)
	};
}
function resolveAgentPackage(userCwd, name, env = process.env) {
	const own = resolveWorkspacePackage(userCwd, name);
	if (own) return own;
	for (const dir of (env["OPEN_SLIDE_AGENT_MODULES"] ?? "").split(path.delimiter).filter(Boolean)) {
		const pkgDir = path.join(dir, name);
		if (existsSync(path.join(pkgDir, "package.json"))) return readPackageAt(pkgDir);
	}
	return null;
}
async function importAgentPackage(userCwd, name) {
	const resolved = resolveAgentPackage(userCwd, name);
	if (!resolved) return null;
	return await import(pathToFileURL(resolved.entry).href);
}
//#endregion
//#region src/agent/providers/claude.ts
const CLAUDE_SDK_PACKAGE = "@anthropic-ai/claude-agent-sdk";
const CLAUDE_EFFORTS = [
	"low",
	"medium",
	"high",
	"xhigh",
	"max"
];
const CLAUDE_MODELS = [
	{
		id: "opus",
		label: "Opus",
		efforts: CLAUDE_EFFORTS
	},
	{
		id: "sonnet",
		label: "Sonnet",
		efforts: CLAUDE_EFFORTS
	},
	{
		id: "haiku",
		label: "Haiku",
		efforts: []
	}
];
const EDIT_TOOLS = /* @__PURE__ */ new Set([
	"Edit",
	"MultiEdit",
	"Write",
	"NotebookEdit"
]);
const CLAUDE_PERMISSION_MODES = {
	supervised: "default",
	acceptEdits: "acceptEdits",
	auto: "auto",
	fullAccess: "bypassPermissions"
};
const AUTO_MODE_SDK = "0.2.91";
const AUTO_MODE_CLI = "2.1.91";
function claudePermissionMode(mode, autoSupported) {
	if (mode === "auto" && !autoSupported) return "default";
	return CLAUDE_PERMISSION_MODES[mode];
}
async function supportsAutoMode(cwd, localCli) {
	if (!versionAtLeast(resolveAgentPackage(cwd, CLAUDE_SDK_PACKAGE)?.version, AUTO_MODE_SDK)) return false;
	return !localCli || versionAtLeast(await commandVersion(localCli), AUTO_MODE_CLI);
}
function claudeEffort(effort) {
	return effort && effort !== "minimal" ? effort : void 0;
}
function describeClaudeTool(name, input, cwd) {
	const file = relativeToCwd(cwd, input.file_path ?? input.path ?? input.notebook_path);
	switch (name) {
		case "Read": return {
			title: "Read",
			detail: file
		};
		case "Edit":
		case "MultiEdit":
		case "Write":
		case "NotebookEdit": return {
			title: name === "Write" ? "Write" : "Edit",
			detail: file
		};
		case "Bash": return {
			title: "Run command",
			detail: clipDetail(input.command)
		};
		case "Glob":
		case "Grep": return {
			title: "Search",
			detail: clipDetail(input.pattern)
		};
		case "WebFetch": return {
			title: "Fetch",
			detail: clipDetail(input.url)
		};
		case "WebSearch": return {
			title: "Web search",
			detail: clipDetail(input.query)
		};
		case "Skill": return {
			title: "Skill",
			detail: clipDetail(input.skill ?? input.name)
		};
		case "Task": return {
			title: "Subagent",
			detail: clipDetail(input.description)
		};
		case "AskUserQuestion": return {
			title: "Question",
			detail: null
		};
		case "TodoWrite": return {
			title: "Plan",
			detail: null
		};
		default: return {
			title: name,
			detail: clipDetail(input)
		};
	}
}
function createClaudeMapper(emit, cwd) {
	let counter = 0;
	const nextId = () => `t-${Date.now().toString(36)}-${(counter++).toString(36)}`;
	const textByIndex = /* @__PURE__ */ new Map();
	const openTextIds = [];
	let resultSeen = false;
	const handleBlocks = (blocks) => {
		for (const block of blocks) if (block.type === "text") {
			const { text } = block;
			const id = openTextIds.shift();
			if (id) emit({
				type: "text-end",
				id,
				text
			});
			else if (text.trim()) {
				const fresh = nextId();
				emit({
					type: "text-start",
					id: fresh
				});
				emit({
					type: "text-end",
					id: fresh,
					text
				});
			}
		} else if (block.type === "tool_use") {
			const { title, detail } = describeClaudeTool(block.name, block.input ?? {}, cwd);
			emit({
				type: "tool-start",
				id: block.id,
				name: block.name,
				title,
				detail
			});
		}
		textByIndex.clear();
		openTextIds.length = 0;
	};
	return {
		get resultSeen() {
			return resultSeen;
		},
		handle(msg) {
			if (!msg || typeof msg !== "object") return;
			if (msg.type === "system" && msg.subtype === "init") {
				emit({
					type: "session-id",
					id: msg.session_id
				});
				return;
			}
			if (msg.type === "stream_event") {
				if (msg.parent_tool_use_id) return;
				const ev = msg.event;
				if (ev.type === "content_block_start") {
					if (ev.content_block.type === "text") {
						const id = nextId();
						textByIndex.set(ev.index, id);
						openTextIds.push(id);
						emit({
							type: "text-start",
							id
						});
					}
				} else if (ev.type === "content_block_delta") {
					const id = textByIndex.get(ev.index);
					if (id && ev.delta.type === "text_delta" && ev.delta.text) emit({
						type: "text-delta",
						id,
						text: ev.delta.text
					});
				}
				return;
			}
			if (msg.type === "assistant") {
				if (msg.parent_tool_use_id) return;
				handleBlocks(msg.message?.content ?? []);
				if (msg.uuid) emit({
					type: "checkpoint",
					id: msg.uuid
				});
				return;
			}
			if (msg.type === "user") {
				if (msg.parent_tool_use_id) return;
				if (msg.uuid) emit({
					type: "checkpoint",
					id: msg.uuid
				});
				const content = msg.message?.content;
				if (!Array.isArray(content)) return;
				for (const block of content) if (block.type === "tool_result") emit({
					type: "tool-end",
					id: block.tool_use_id,
					ok: !block.is_error
				});
				return;
			}
			if (msg.type === "result") {
				resultSeen = true;
				if (msg.session_id) emit({
					type: "session-id",
					id: msg.session_id
				});
				if (msg.is_error || msg.subtype && msg.subtype !== "success") emit({
					type: "error",
					text: (Array.isArray(msg.errors) && msg.errors.length ? msg.errors.join("\n") : null) ?? (typeof msg.result === "string" && msg.result ? msg.result : null) ?? `Claude Code stopped: ${msg.subtype ?? "error"}`
				});
				emit({
					type: "result",
					durationMs: typeof msg.duration_ms === "number" ? msg.duration_ms : null,
					costUsd: typeof msg.total_cost_usd === "number" ? msg.total_cost_usd : null
				});
			}
		}
	};
}
function createClaudeProvider() {
	return {
		id: "claude",
		name: "Claude Code",
		sdkPackage: CLAUDE_SDK_PACKAGE,
		cliCommand: "claude",
		askInstruction: "Ask the user questions with the AskUserQuestion tool, never as plain text.",
		canRewind: true,
		async models() {
			return CLAUDE_MODELS;
		},
		async run(opts) {
			const sdk = await importAgentPackage(opts.cwd, CLAUDE_SDK_PACKAGE);
			if (!sdk || typeof sdk.query !== "function") throw new ProviderUnavailableError(this);
			const mapper = createClaudeMapper(opts.emit, opts.cwd);
			if (opts.signal.aborted) return;
			const abortController = new AbortController();
			opts.signal.addEventListener("abort", () => abortController.abort(), { once: true });
			const canUseTool = async (toolName, input) => {
				if (toolName === "AskUserQuestion") {
					const questions = parseQuestions(input);
					const answers = await opts.askUser(questions);
					if (!answers) return {
						behavior: "deny",
						message: "The user dismissed the question."
					};
					return {
						behavior: "allow",
						updatedInput: {
							...input,
							answers
						}
					};
				}
				const target = input.file_path ?? input.notebook_path;
				if (opts.permissionMode !== "supervised" && EDIT_TOOLS.has(toolName) && isInsideRoots(opts.cwd, target, opts.writableRoots)) return {
					behavior: "allow",
					updatedInput: input
				};
				const { title, detail } = describeClaudeTool(toolName, input, opts.cwd);
				return await opts.requestPermission({
					tool: toolName,
					title,
					detail
				}) ? {
					behavior: "allow",
					updatedInput: input
				} : {
					behavior: "deny",
					message: "The user declined this action in the open-slide agent panel."
				};
			};
			const localCli = findSpawnableCli("claude");
			const autoSupported = opts.permissionMode === "auto" && await supportsAutoMode(opts.cwd, localCli);
			const effort = claudeEffort(opts.effort);
			let stderr = "";
			const stream = sdk.query({
				prompt: opts.prompt,
				options: {
					cwd: opts.cwd,
					permissionMode: claudePermissionMode(opts.permissionMode, autoSupported),
					...opts.permissionMode === "fullAccess" ? { allowDangerouslySkipPermissions: true } : {},
					settingSources: [
						"user",
						"project",
						"local"
					],
					systemPrompt: {
						type: "preset",
						preset: "claude_code",
						append: opts.systemPromptAppend
					},
					includePartialMessages: true,
					abortController,
					canUseTool,
					...opts.resume ? { resume: opts.resume } : {},
					...opts.resume && opts.resumeAt ? { resumeSessionAt: opts.resumeAt } : {},
					...opts.model ? { model: opts.model } : {},
					...effort ? { effort } : {},
					...localCli ? { pathToClaudeCodeExecutable: localCli } : {},
					stderr: (data) => {
						stderr = (stderr + data).slice(-2e3);
					}
				}
			});
			try {
				for await (const message of stream) mapper.handle(message);
			} catch (err) {
				if (opts.signal.aborted || mapper.resultSeen) return;
				const base = err instanceof Error ? err.message : String(err);
				const tail = stderr.trim();
				throw new Error(tail && !base.includes(tail) ? `${base}\n${tail}` : base);
			}
		}
	};
}
//#endregion
//#region src/agent/types.ts
const AGENT_PROVIDER_IDS = ["claude", "codex"];
const AGENT_EFFORTS = [
	"minimal",
	"low",
	"medium",
	"high",
	"xhigh",
	"max"
];
const AGENT_PERMISSION_MODES = [
	"supervised",
	"acceptEdits",
	"auto",
	"fullAccess"
];
function isAgentPermissionMode(value) {
	return typeof value === "string" && AGENT_PERMISSION_MODES.includes(value);
}
function isAgentProviderId(value) {
	return typeof value === "string" && AGENT_PROVIDER_IDS.includes(value);
}
function isAgentEffort(value) {
	return typeof value === "string" && AGENT_EFFORTS.includes(value);
}
const AGENT_EVENT = "open-slide:agent";
function sessionSummary(session) {
	const { providerSessionId: _p, providerCheckpoint: _c, trimmed: _t, items: _i, ...summary } = session;
	return summary;
}
//#endregion
//#region src/agent/store.ts
const MAX_SESSIONS = 30;
const MAX_ITEMS_PER_SESSION = 400;
const SAVE_DEBOUNCE_MS = 150;
const TITLE_MAX = 60;
function newId(prefix) {
	return `${prefix}-${randomBytes(6).toString("hex")}`;
}
function titleFromPrompt(text) {
	const line = text.split("\n").map((l) => l.trim()).find((l) => l.length > 0);
	if (!line) return "Untitled";
	return line.length > TITLE_MAX ? `${line.slice(0, 59)}…` : line;
}
function readPersisted(file) {
	if (!existsSync(file)) return [];
	try {
		const parsed = JSON.parse(readFileSync(file, "utf8"));
		if (parsed?.version !== 1 || !Array.isArray(parsed.sessions)) return [];
		return parsed.sessions.map((s) => ({
			...s,
			status: "idle",
			items: s.items.map(closePending)
		}));
	} catch {
		return [];
	}
}
function closePending(item) {
	if (item.kind === "assistant" && item.streaming) return {
		...item,
		streaming: false
	};
	if (item.kind === "tool" && item.status === "running") return {
		...item,
		status: "error"
	};
	if (item.kind === "question" && item.status === "pending") return {
		...item,
		status: "cancelled"
	};
	if (item.kind === "permission" && item.status === "pending") return {
		...item,
		status: "denied"
	};
	return item;
}
function createSessionStore(opts) {
	const sessions = /* @__PURE__ */ new Map();
	const listeners = /* @__PURE__ */ new Set();
	let saveTimer = null;
	let closed = false;
	let seq = 0;
	const order = /* @__PURE__ */ new Map();
	if (opts.file) for (const s of readPersisted(opts.file)) {
		sessions.set(s.id, s);
		order.set(s.id, seq++);
	}
	let rev = 0;
	const emit = (event) => {
		const numbered = {
			...event,
			rev: ++rev
		};
		for (const l of listeners) l(numbered);
	};
	const scheduleSave = () => {
		if (!opts.file || closed) return;
		if (saveTimer) clearTimeout(saveTimer);
		saveTimer = setTimeout(() => {
			saveTimer = null;
			save();
		}, SAVE_DEBOUNCE_MS);
	};
	const writeSnapshot = async (file, body) => {
		const tmp = `${file}.tmp`;
		try {
			await fs.mkdir(path.dirname(file), { recursive: true });
			await fs.writeFile(tmp, body, {
				encoding: "utf8",
				mode: 384
			});
			await fs.rename(tmp, file);
		} catch (err) {
			console.error("[open-slide] failed to save agent sessions:", err);
			await fs.rm(tmp, { force: true }).catch(() => {});
		}
	};
	let saving = Promise.resolve();
	const save = () => {
		const file = opts.file;
		if (!file || closed) return saving;
		const body = JSON.stringify({
			version: 1,
			sessions: list().flatMap((s) => sessions.get(s.id) ?? [])
		});
		saving = saving.then(() => writeSnapshot(file, body));
		return saving;
	};
	const touch = (session) => {
		session.updatedAt = (/* @__PURE__ */ new Date()).toISOString();
		order.set(session.id, seq++);
		emit({
			type: "session",
			session: sessionSummary(session)
		});
		scheduleSave();
	};
	const require = (id) => {
		const session = sessions.get(id);
		if (!session) throw new Error(`unknown agent session: ${id}`);
		return session;
	};
	function list() {
		return Array.from(sessions.values()).sort((a, b) => {
			if (a.updatedAt !== b.updatedAt) return a.updatedAt < b.updatedAt ? 1 : -1;
			return (order.get(b.id) ?? 0) - (order.get(a.id) ?? 0);
		}).map(sessionSummary);
	}
	function get(id) {
		return sessions.get(id) ?? null;
	}
	function create(provider, slideId) {
		const now = (/* @__PURE__ */ new Date()).toISOString();
		const session = {
			id: newId("s"),
			provider,
			title: "New session",
			createdAt: now,
			updatedAt: now,
			status: "idle",
			slideId,
			providerSessionId: null,
			items: []
		};
		sessions.set(session.id, session);
		order.set(session.id, seq++);
		const idle = list().filter((s) => s.status === "idle");
		for (const stale of idle.slice(MAX_SESSIONS)) {
			sessions.delete(stale.id);
			order.delete(stale.id);
			emit({
				type: "session-removed",
				sessionId: stale.id
			});
		}
		touch(session);
		return session;
	}
	function remove(id) {
		if (!sessions.delete(id)) return false;
		order.delete(id);
		emit({
			type: "session-removed",
			sessionId: id
		});
		scheduleSave();
		return true;
	}
	function patch(id, changes) {
		const session = require(id);
		Object.assign(session, changes);
		touch(session);
		return session;
	}
	function appendItem(sessionId, item) {
		const session = require(sessionId);
		session.items.push(item);
		if (session.items.length > MAX_ITEMS_PER_SESSION) {
			session.items.splice(0, session.items.length - MAX_ITEMS_PER_SESSION);
			session.trimmed = true;
		}
		emit({
			type: "item",
			sessionId,
			item
		});
		touch(session);
		return item;
	}
	function updateItem(sessionId, itemId, kind, changes) {
		const session = require(sessionId);
		const index = session.items.findIndex((i) => i.id === itemId && i.kind === kind);
		if (index === -1) return null;
		const next = {
			...session.items[index],
			...changes
		};
		session.items[index] = next;
		emit({
			type: "item",
			sessionId,
			item: next
		});
		touch(session);
		return next;
	}
	function truncateFrom(sessionId, itemId) {
		const session = require(sessionId);
		const index = session.items.findIndex((i) => i.id === itemId);
		if (index === -1) return false;
		session.items.splice(index);
		emit({
			type: "truncate",
			sessionId,
			itemId
		});
		touch(session);
		return true;
	}
	function appendDelta(sessionId, itemId, text) {
		if (!text) return;
		const item = require(sessionId).items.find((i) => i.id === itemId);
		if (item?.kind !== "assistant") return;
		item.text += text;
		emit({
			type: "delta",
			sessionId,
			itemId,
			text
		});
		scheduleSave();
	}
	function subscribe(listener) {
		listeners.add(listener);
		return () => {
			listeners.delete(listener);
		};
	}
	async function flush() {
		if (saveTimer) {
			clearTimeout(saveTimer);
			saveTimer = null;
		}
		await save();
	}
	async function close() {
		const last = flush();
		closed = true;
		await last;
	}
	return {
		list,
		get,
		create,
		remove,
		patch,
		appendItem,
		updateItem,
		truncateFrom,
		appendDelta,
		subscribe,
		flush,
		close,
		rev: () => rev
	};
}
//#endregion
//#region src/agent/providers/codex.ts
const CODEX_SANDBOXES = {
	supervised: "read-only",
	acceptEdits: "workspace-write",
	auto: "workspace-write",
	fullAccess: "danger-full-access"
};
const CODEX_SDK_PACKAGE = "@openai/codex-sdk";
const CODEX_DEFAULT_MODEL = {
	id: "",
	label: "Default",
	efforts: [
		"low",
		"medium",
		"high"
	]
};
function parseCodexModelsCache(raw) {
	const list = raw?.models;
	if (!Array.isArray(list)) return [];
	const models = [];
	for (const entry of list) {
		if (!entry || typeof entry !== "object") continue;
		const m = entry;
		if (typeof m.slug !== "string" || !m.slug) continue;
		if (m.visibility !== void 0 && m.visibility !== "list") continue;
		const efforts = (Array.isArray(m.supported_reasoning_levels) ? m.supported_reasoning_levels : []).map((l) => l && typeof l === "object" ? l.effort : l).filter(isAgentEffort);
		models.push({
			option: {
				id: m.slug,
				label: typeof m.display_name === "string" && m.display_name ? m.display_name : m.slug,
				efforts
			},
			priority: typeof m.priority === "number" ? m.priority : Number.MAX_SAFE_INTEGER
		});
	}
	return models.sort((a, b) => a.priority - b.priority).map((m) => m.option);
}
async function readCodexModels() {
	const home = process.env.CODEX_HOME || path.join(os.homedir(), ".codex");
	try {
		const models = parseCodexModelsCache(JSON.parse(await fs.readFile(path.join(home, "models_cache.json"), "utf8")));
		return models.length > 0 ? models : [CODEX_DEFAULT_MODEL];
	} catch {
		return [CODEX_DEFAULT_MODEL];
	}
}
function createCodexMapper(emit) {
	const toolIds = /* @__PURE__ */ new Map();
	let resultSeen = false;
	const startTool = (item, name, title, detail) => {
		const known = toolIds.get(item.id);
		if (known) return known;
		const id = newId("c");
		toolIds.set(item.id, id);
		emit({
			type: "tool-start",
			id,
			name,
			title,
			detail
		});
		return id;
	};
	const describe = (item) => {
		switch (item.type) {
			case "command_execution": return {
				name: "command",
				title: "Run command",
				detail: clipDetail(item.command)
			};
			case "file_change": return {
				name: "file_change",
				title: "Edit",
				detail: clipDetail(item.changes.map((c) => c.path).join(", "))
			};
			case "mcp_tool_call": return {
				name: "mcp",
				title: `${item.server}: ${item.tool}`,
				detail: null
			};
			case "web_search": return {
				name: "web_search",
				title: "Web search",
				detail: clipDetail(item.query)
			};
			default: return {
				name: item.type,
				title: item.type,
				detail: null
			};
		}
	};
	const handleItem = (phase, item) => {
		switch (item.type) {
			case "agent_message": {
				if (phase !== "completed" || !item.text.trim()) return;
				const asked = extractQuestionBlock(item.text);
				const text = asked ? asked.text : item.text;
				if (text) {
					const id = newId("t");
					emit({
						type: "text-start",
						id
					});
					emit({
						type: "text-end",
						id,
						text
					});
				}
				if (asked) emit({
					type: "questions",
					questions: asked.questions
				});
				return;
			}
			case "error":
				if (phase === "completed") emit({
					type: "error",
					text: item.message
				});
				return;
			case "command_execution":
			case "file_change":
			case "mcp_tool_call":
			case "web_search": {
				const { name, title, detail } = describe(item);
				const id = startTool(item, name, title, detail);
				if (phase === "completed") emit({
					type: "tool-end",
					id,
					ok: ("status" in item ? item.status : "completed") !== "failed"
				});
				return;
			}
			default: return;
		}
	};
	return {
		get resultSeen() {
			return resultSeen;
		},
		handle(event) {
			if (!event || typeof event !== "object") return;
			switch (event.type) {
				case "thread.started":
					emit({
						type: "session-id",
						id: event.thread_id
					});
					return;
				case "item.started":
					handleItem("started", event.item);
					return;
				case "item.updated":
					handleItem("updated", event.item);
					return;
				case "item.completed":
					handleItem("completed", event.item);
					return;
				case "turn.failed":
					resultSeen = true;
					emit({
						type: "error",
						text: event.error.message
					});
					emit({
						type: "result",
						durationMs: null,
						costUsd: null
					});
					return;
				case "error":
					emit({
						type: "error",
						text: event.message
					});
					return;
				case "turn.completed":
					resultSeen = true;
					emit({
						type: "result",
						durationMs: null,
						costUsd: null
					});
					return;
				default: return;
			}
		}
	};
}
function createCodexProvider() {
	return {
		id: "codex",
		name: "Codex",
		sdkPackage: CODEX_SDK_PACKAGE,
		askInstruction: TEXT_QUESTIONS_INSTRUCTION,
		canRewind: false,
		cliCommand: "codex",
		models: readCodexModels,
		async run(opts) {
			const sdk = await importAgentPackage(opts.cwd, CODEX_SDK_PACKAGE);
			if (!sdk || typeof sdk.Codex !== "function") throw new ProviderUnavailableError(this);
			const localCli = findSpawnableCli("codex");
			const codex = new sdk.Codex(localCli ? { codexPathOverride: localCli } : {});
			const threadOptions = {
				workingDirectory: opts.cwd,
				skipGitRepoCheck: true,
				sandboxMode: CODEX_SANDBOXES[opts.permissionMode],
				approvalPolicy: "never",
				...opts.model ? { model: opts.model } : {},
				...opts.effort ? { modelReasoningEffort: opts.effort } : {}
			};
			const thread = opts.resume ? codex.resumeThread(opts.resume, threadOptions) : codex.startThread(threadOptions);
			const input = opts.resume ? opts.prompt : `${opts.systemPromptAppend}\n\n${opts.prompt}`;
			const mapper = createCodexMapper(opts.emit);
			const { events } = await thread.runStreamed(input, { signal: opts.signal });
			try {
				for await (const event of events) mapper.handle(event);
			} catch (err) {
				if (opts.signal.aborted || mapper.resultSeen) return;
				throw err;
			}
			if (thread.id) opts.emit({
				type: "session-id",
				id: thread.id
			});
		}
	};
}
//#endregion
//#region src/agent/providers/index.ts
function createProviders() {
	return {
		claude: createClaudeProvider(),
		codex: createCodexProvider()
	};
}
//#endregion
//#region src/agent/runner.ts
function cancelPrompt(prompt) {
	if (prompt.kind === "question") prompt.resolve(null);
	else prompt.resolve(false);
}
function createAgentRunner(opts) {
	const { userCwd, writableRoots, store, providers, onTurnEnd } = opts;
	const running = /* @__PURE__ */ new Map();
	const pending = /* @__PURE__ */ new Map();
	const lastOptions = /* @__PURE__ */ new Map();
	const turns = /* @__PURE__ */ new Set();
	const now = () => (/* @__PURE__ */ new Date()).toISOString();
	function isRunning(sessionId) {
		return running.has(sessionId);
	}
	async function send(sessionId, options) {
		const session = store.get(sessionId);
		if (!session) throw new Error(`unknown agent session: ${sessionId}`);
		if (running.has(sessionId)) throw new Error("session is already running");
		const text = options.text.trim();
		if (!text) throw new Error("empty prompt");
		const provider = providers[session.provider];
		let context = options.context;
		let promptText = text;
		let resumeAt = null;
		if (options.edit) {
			const index = session.items.findIndex((i) => i.id === options.edit);
			const target = session.items[index];
			if (target?.kind !== "user") throw new Error("unknown message");
			if (!session.trimmed && !session.items.slice(0, index).some((i) => i.kind === "user")) {
				store.patch(sessionId, {
					providerSessionId: null,
					providerCheckpoint: null
				});
				if (target.newDeck && context) context = {
					...context,
					newDeck: true
				};
			} else if (provider.canRewind && target.resumeAt) {
				resumeAt = target.resumeAt;
				store.patch(sessionId, { providerCheckpoint: resumeAt });
				promptText = rewoundPrompt(text);
			} else promptText = editedPrompt(target.text, text);
			store.truncateFrom(sessionId, target.id);
		}
		const controller = new AbortController();
		running.set(sessionId, controller);
		lastOptions.set(sessionId, {
			...options,
			context,
			edit: void 0
		});
		if (session.items.length === 0) store.patch(sessionId, { title: titleFromPrompt(text) });
		if (options.context?.slideId && !session.slideId) store.patch(sessionId, { slideId: options.context.slideId });
		for (const item of session.items) if (item.kind === "question" && item.status === "pending" && item.id !== options.answering) store.updateItem(sessionId, item.id, "question", { status: "cancelled" });
		const userItemId = options.answering ?? newId("u");
		if (!options.answering) store.appendItem(sessionId, {
			kind: "user",
			id: userItemId,
			ts: now(),
			text,
			...session.providerCheckpoint ? { resumeAt: session.providerCheckpoint } : {},
			...context?.newDeck ? { newDeck: true } : {}
		});
		store.patch(sessionId, { status: "running" });
		const openText = /* @__PURE__ */ new Set();
		const openTools = /* @__PURE__ */ new Set();
		const startedAt = Date.now();
		let resultSeen = false;
		const appendQuestion = (questions) => store.appendItem(sessionId, {
			kind: "question",
			id: newId("q"),
			ts: now(),
			questions,
			answers: null,
			status: "pending"
		});
		const emit = (event) => {
			if (!store.get(sessionId)) return;
			switch (event.type) {
				case "session-id":
					store.patch(sessionId, { providerSessionId: event.id });
					return;
				case "checkpoint":
					store.patch(sessionId, { providerCheckpoint: event.id });
					return;
				case "text-start":
					openText.add(event.id);
					store.appendItem(sessionId, {
						kind: "assistant",
						id: event.id,
						ts: now(),
						text: "",
						streaming: true
					});
					return;
				case "text-delta":
					if (!openText.has(event.id)) emit({
						type: "text-start",
						id: event.id
					});
					store.appendDelta(sessionId, event.id, event.text);
					return;
				case "text-end": {
					if (!openText.has(event.id)) {
						if (!event.text) return;
						emit({
							type: "text-start",
							id: event.id
						});
					}
					openText.delete(event.id);
					const changes = event.text !== null ? {
						streaming: false,
						text: event.text
					} : { streaming: false };
					store.updateItem(sessionId, event.id, "assistant", changes);
					return;
				}
				case "tool-start":
					openTools.add(event.id);
					store.appendItem(sessionId, {
						kind: "tool",
						id: event.id,
						ts: now(),
						name: event.name,
						title: event.title,
						detail: event.detail,
						status: "running"
					});
					return;
				case "tool-end":
					openTools.delete(event.id);
					store.updateItem(sessionId, event.id, "tool", { status: event.ok ? "done" : "error" });
					return;
				case "error":
					store.appendItem(sessionId, {
						kind: "error",
						id: newId("e"),
						ts: now(),
						text: event.text
					});
					return;
				case "questions":
					appendQuestion(event.questions);
					return;
				case "result":
					resultSeen = true;
					store.appendItem(sessionId, {
						kind: "result",
						id: newId("r"),
						ts: now(),
						durationMs: event.durationMs ?? Date.now() - startedAt,
						costUsd: event.costUsd,
						aborted: false
					});
					return;
			}
		};
		const askUser = (questions) => new Promise((resolve) => {
			if (controller.signal.aborted) return resolve(null);
			const item = appendQuestion(questions);
			pending.set(item.id, {
				kind: "question",
				resolve: (answers) => {
					pending.delete(item.id);
					store.updateItem(sessionId, item.id, "question", {
						answers,
						status: answers ? "answered" : "cancelled"
					});
					resolve(answers);
				}
			});
		});
		const permissionMode = options.permissionMode ?? "auto";
		const requestPermission = (request) => new Promise((resolve) => {
			if (controller.signal.aborted) return resolve(false);
			const item = store.appendItem(sessionId, {
				kind: "permission",
				id: newId("p"),
				ts: now(),
				tool: request.tool,
				title: request.title,
				detail: request.detail,
				status: "pending"
			});
			pending.set(item.id, {
				kind: "permission",
				resolve: (allow) => {
					pending.delete(item.id);
					store.updateItem(sessionId, item.id, "permission", { status: allow ? "allowed" : "denied" });
					resolve(allow);
				}
			});
		});
		const finish = () => {
			running.delete(sessionId);
			if (!store.get(sessionId)) return;
			for (const id of openText) store.updateItem(sessionId, id, "assistant", { streaming: false });
			for (const id of openTools) store.updateItem(sessionId, id, "tool", { status: "error" });
			if (!resultSeen) store.appendItem(sessionId, {
				kind: "result",
				id: newId("r"),
				ts: now(),
				durationMs: Date.now() - startedAt,
				costUsd: null,
				aborted: controller.signal.aborted
			});
			store.patch(sessionId, { status: "idle" });
			if (!onTurnEnd) return;
			return Promise.resolve().then(() => onTurnEnd({
				sessionId,
				userItemId
			})).catch((err) => {
				console.error("[open-slide] agent turn-end handler failed:", err);
			});
		};
		const prompt = buildTurnPrompt(promptText, context);
		const turn = provider.run({
			cwd: userCwd,
			writableRoots,
			prompt,
			systemPromptAppend: systemPromptAppend(provider.askInstruction),
			resume: session.providerSessionId,
			resumeAt,
			model: options.model ?? null,
			effort: options.effort ?? null,
			permissionMode,
			signal: controller.signal,
			emit,
			askUser,
			requestPermission
		}).catch((err) => {
			if (controller.signal.aborted) return;
			emit({
				type: "error",
				text: err instanceof Error ? err.message : String(err)
			});
		}).finally(finish);
		turns.add(turn);
		turn.finally(() => turns.delete(turn));
	}
	function stop(sessionId) {
		const controller = running.get(sessionId);
		if (!controller) return false;
		const session = store.get(sessionId);
		if (session) for (const item of session.items) {
			const prompt = pending.get(item.id);
			if (prompt) cancelPrompt(prompt);
		}
		controller.abort();
		return true;
	}
	function respond(sessionId, itemId, payload, next = {}) {
		if (!store.get(sessionId)?.items.some((i) => i.id === itemId)) return false;
		const prompt = pending.get(itemId);
		if (!prompt) return answerInNextTurn(sessionId, itemId, payload, next);
		if ("cancel" in payload) {
			cancelPrompt(prompt);
			return true;
		}
		if (prompt.kind === "question" && "answers" in payload) {
			prompt.resolve(payload.answers);
			return true;
		}
		if (prompt.kind === "permission" && "allow" in payload) {
			prompt.resolve(payload.allow);
			return true;
		}
		return false;
	}
	function answerInNextTurn(sessionId, itemId, payload, next) {
		const item = store.get(sessionId)?.items.find((i) => i.id === itemId);
		if (item?.kind !== "question" || item.status !== "pending" || running.has(sessionId)) return false;
		if (!("answers" in payload) && !("cancel" in payload)) return false;
		const answers = "answers" in payload ? payload.answers : null;
		store.updateItem(sessionId, itemId, "question", {
			answers,
			status: answers ? "answered" : "cancelled"
		});
		const previous = {
			...lastOptions.get(sessionId),
			...next
		};
		const context = previous.context ? {
			...previous.context,
			newDeck: void 0
		} : void 0;
		send(sessionId, {
			...previous,
			context,
			text: answersPrompt(item.questions, answers),
			answering: itemId
		}).catch((err) => {
			console.error("[open-slide] agent turn failed:", err);
		});
		return true;
	}
	async function stopAll() {
		for (const id of Array.from(running.keys())) stop(id);
		await Promise.allSettled(turns);
	}
	return {
		send,
		stop,
		respond,
		isRunning,
		stopAll
	};
}
//#endregion
//#region src/agent/status.ts
const INSTALL_TIMEOUT_MS = 6e5;
async function providerStatus(userCwd, provider) {
	const sdk = resolveAgentPackage(userCwd, provider.sdkPackage);
	const cliPath = findOnPath(provider.cliCommand);
	const [cliVersion, models] = await Promise.all([cliPath ? commandVersion(cliPath) : null, provider.models()]);
	return {
		id: provider.id,
		name: provider.name,
		sdkPackage: provider.sdkPackage,
		sdkVersion: sdk?.version ?? null,
		cliCommand: provider.cliCommand,
		cliFound: cliPath !== null,
		cliVersion,
		ready: sdk !== null,
		models
	};
}
async function agentStatus(userCwd, providers, packageManager) {
	return {
		enabled: true,
		packageManager,
		providers: await Promise.all(Object.values(providers).map((provider) => providerStatus(userCwd, provider)))
	};
}
function installCommandFor(packageManager, pkg) {
	switch (packageManager) {
		case "pnpm": return {
			cmd: "pnpm",
			args: [
				"add",
				"-D",
				pkg
			]
		};
		case "yarn": return {
			cmd: "yarn",
			args: [
				"add",
				"-D",
				pkg
			]
		};
		case "bun": return {
			cmd: "bun",
			args: [
				"add",
				"-d",
				pkg
			]
		};
		case "npm": return {
			cmd: "npm",
			args: [
				"install",
				"-D",
				pkg
			]
		};
	}
}
function installSdk(packageManager, pkg, cwd) {
	return runCommand(installCommandFor(packageManager, pkg), cwd, INSTALL_TIMEOUT_MS);
}
//#endregion
//#region src/vite/recent-writes.ts
const recentWrites = /* @__PURE__ */ new Map();
/** Record that `file` was just written by us. */
function recordWrite(file, now = Date.now()) {
	recentWrites.set(file, now);
}
/**
* True if `file` was recorded within the recent-write window. Expired entries
* are pruned so a stale path can no longer suppress a later genuine edit.
*/
function hasRecentWrite(file, now = Date.now()) {
	const ts = recentWrites.get(file);
	if (ts == null) return false;
	if (now - ts < 1500) return true;
	recentWrites.delete(file);
	return false;
}
//#endregion
//#region src/vite/open-slide-plugin.ts
const CONFIG_FILE = "open-slide.config.ts";
const SLIDES_VMOD = "virtual:open-slide/slides";
const CONFIG_VMOD = "virtual:open-slide/config";
const FOLDERS_VMOD = "virtual:open-slide/folders";
function resolved$1(id) {
	return `\0${id}`;
}
async function findSlides(userCwd, slidesDir) {
	const abs = path.resolve(userCwd, slidesDir);
	if (!existsSync(abs)) return [];
	return (await fg("*/index.{tsx,jsx,ts,js}", {
		cwd: abs,
		absolute: true,
		onlyFiles: true
	})).sort();
}
function toId(absFile, slidesRoot) {
	return path.relative(slidesRoot, absFile).split(path.sep)[0];
}
const META_THEME_RE = /(?:^|[\s,{])theme\s*:\s*['"]([^'"]+)['"]/;
const META_CREATED_AT_RE = /(?:^|[\s,{])createdAt\s*:\s*['"]([^'"]+)['"]/;
function extractMeta(src) {
	const empty = {
		theme: null,
		createdAt: null
	};
	const metaStart = src.search(/export\s+const\s+meta\b/);
	if (metaStart === -1) return empty;
	const eqIdx = src.indexOf("=", metaStart);
	if (eqIdx === -1) return empty;
	const openBrace = src.indexOf("{", eqIdx);
	if (openBrace === -1) return empty;
	let depth = 0;
	let closeBrace = -1;
	for (let i = openBrace; i < src.length; i++) {
		const ch = src[i];
		if (ch === "{") depth++;
		else if (ch === "}") {
			depth--;
			if (depth === 0) {
				closeBrace = i;
				break;
			}
		}
	}
	if (closeBrace === -1) return empty;
	const body = src.slice(openBrace + 1, closeBrace);
	const themeMatch = body.match(META_THEME_RE);
	const createdAtMatch = body.match(META_CREATED_AT_RE);
	return {
		theme: themeMatch ? themeMatch[1] : null,
		createdAt: createdAtMatch ? createdAtMatch[1] : null
	};
}
async function readSlideMeta(abs) {
	try {
		return extractMeta(await fs.readFile(abs, "utf8"));
	} catch {
		return {
			theme: null,
			createdAt: null
		};
	}
}
function parseCreatedAtMs(iso) {
	if (!iso) return null;
	const ms = Date.parse(iso);
	return Number.isFinite(ms) ? ms : null;
}
const warnedInvalidSlideIds = /* @__PURE__ */ new Set();
async function generateSlidesModule(files, slidesRoot, isDev) {
	const scanned = await Promise.all(files.map(async (abs) => {
		const id = toId(abs, slidesRoot);
		const importPath = isDev ? `@fs/${normalizePath(abs).replace(/^\/+/, "")}` : abs;
		const meta = await readSlideMeta(abs);
		return {
			id,
			importPath,
			theme: meta.theme,
			createdAt: parseCreatedAtMs(meta.createdAt)
		};
	}));
	const entries = scanned.filter((e) => SLIDE_ID_RE.test(e.id));
	const ignored = scanned.filter((e) => !SLIDE_ID_RE.test(e.id)).map((e) => e.id);
	const ids = JSON.stringify(entries.map((e) => e.id).sort());
	const themesMap = {};
	const createdAtMap = {};
	for (const e of entries) {
		if (e.theme) themesMap[e.id] = e.theme;
		if (e.createdAt !== null) createdAtMap[e.id] = e.createdAt;
	}
	const themesJson = JSON.stringify(themesMap);
	const createdAtJson = JSON.stringify(createdAtMap);
	const importTokens = JSON.stringify(Object.fromEntries(entries.map((e) => [e.id, 0])));
	return {
		code: `// virtual:open-slide/slides — generated
export const slideIds = ${ids};
export const slideThemes = ${themesJson};
export const slideCreatedAt = ${createdAtJson};
${isDev ? `
const slideImportTokens = ${importTokens};
if (import.meta.hot) {
  import.meta.hot.on('open-slide:slide-changed', (data) => {
    const ids = Array.isArray(data?.slideIds) ? data.slideIds : [];
    const token = Date.now();
    for (const id of ids) {
      if (Object.prototype.hasOwnProperty.call(slideImportTokens, id)) slideImportTokens[id] = token;
    }
  });
}
` : ""}

export async function loadSlide(id) {
  switch (id) {
${entries.map((e) => {
			const importExpr = isDev ? `import(/* @vite-ignore */ import.meta.env.BASE_URL + ${JSON.stringify(`${e.importPath}?t=`)} + slideImportTokens[${JSON.stringify(e.id)}])` : `import(${JSON.stringify(e.importPath)})`;
			return `    case ${JSON.stringify(e.id)}: return ${importExpr};`;
		}).join("\n")}
    default: throw new Error('Slide not found: ' + id);
  }
}
`,
		ignored
	};
}
function openSlidePlugin(opts) {
	const { userCwd, config, coreVersion } = opts;
	const slidesDir = config.slidesDir ?? "slides";
	const slidesRoot = path.resolve(userCwd, slidesDir);
	const manifestPath = foldersManifestPath(slidesRoot);
	let isDev = false;
	const slideIdForEntry = (p) => {
		const rel = path.relative(slidesRoot, p);
		if (rel.startsWith("..") || path.isAbsolute(rel)) return null;
		const parts = rel.split(path.sep);
		if (parts.length !== 2) return null;
		if (!/^index\.(tsx|jsx|ts|js)$/.test(parts[1])) return null;
		return parts[0];
	};
	let slideChangeTimer = null;
	const pendingSlideChanges = /* @__PURE__ */ new Set();
	const queueSlideChanged = (server, id) => {
		pendingSlideChanges.add(id);
		if (slideChangeTimer) clearTimeout(slideChangeTimer);
		slideChangeTimer = setTimeout(() => {
			slideChangeTimer = null;
			const mod = server.moduleGraph.getModuleById(resolved$1(SLIDES_VMOD));
			if (mod) server.moduleGraph.invalidateModule(mod);
			const slideIds = Array.from(pendingSlideChanges);
			pendingSlideChanges.clear();
			server.ws.send({
				type: "custom",
				event: "open-slide:slide-changed",
				data: { slideIds }
			});
		}, 100);
	};
	return {
		name: "open-slide",
		config(_c, env) {
			isDev = env.command === "serve";
		},
		resolveId(id) {
			if (id === SLIDES_VMOD) return resolved$1(SLIDES_VMOD);
			if (id === CONFIG_VMOD) return resolved$1(CONFIG_VMOD);
			if (id === FOLDERS_VMOD) return resolved$1(FOLDERS_VMOD);
			return null;
		},
		async load(id) {
			if (id === resolved$1(SLIDES_VMOD)) {
				const { code, ignored } = await generateSlidesModule(await findSlides(userCwd, slidesDir), slidesRoot, isDev);
				for (const slideId of ignored) {
					if (warnedInvalidSlideIds.has(slideId)) continue;
					warnedInvalidSlideIds.add(slideId);
					this.warn(`Ignoring slide folder "${slideId}": slide ids must match ${SLIDE_ID_RE} (lowercase/uppercase letters, digits, "-", "_"). Rename the folder under "${slidesDir}/" to a kebab-case id so it appears in the browser and can be moved into folders.`);
				}
				return code;
			}
			if (id === resolved$1(CONFIG_VMOD)) {
				const userBuild = config.build ?? {};
				const buildResolved = isDev ? {
					showSlideBrowser: true,
					showSlideUi: true,
					allowHtmlDownload: true
				} : {
					showSlideBrowser: userBuild.showSlideBrowser ?? true,
					showSlideUi: userBuild.showSlideUi ?? true,
					allowHtmlDownload: userBuild.allowHtmlDownload ?? true
				};
				const resolvedConfig = {
					...config,
					build: buildResolved,
					version: coreVersion
				};
				return `export default ${JSON.stringify(resolvedConfig)};\n`;
			}
			if (id === resolved$1(FOLDERS_VMOD)) {
				const manifest = await readManifest(manifestPath);
				return `export default ${JSON.stringify(manifest)};\n`;
			}
			return null;
		},
		handleHotUpdate(ctx) {
			const slideId = slideIdForEntry(ctx.file);
			if (!slideId) return;
			if (hasRecentWrite(ctx.file)) return [];
			queueSlideChanged(ctx.server, slideId);
			return [];
		},
		configureServer(server) {
			const isSlideEntry = (p) => slideIdForEntry(p) !== null;
			let reloadTimer = null;
			const reload = () => {
				if (reloadTimer) clearTimeout(reloadTimer);
				reloadTimer = setTimeout(() => {
					reloadTimer = null;
					const mod = server.moduleGraph.getModuleById(resolved$1(SLIDES_VMOD));
					if (mod) server.moduleGraph.invalidateModule(mod);
					server.ws.send({ type: "full-reload" });
				}, 150);
			};
			if (existsSync(slidesRoot)) server.watcher.add(slidesRoot);
			server.watcher.on("add", (p) => {
				if (isSlideEntry(p) && !hasRecentWrite(p)) reload();
			});
			server.watcher.on("unlink", (p) => {
				if (isSlideEntry(p) && !hasRecentWrite(p)) reload();
			});
			let foldersTimer = null;
			const invalidateFolders = () => {
				if (foldersTimer) clearTimeout(foldersTimer);
				foldersTimer = setTimeout(() => {
					foldersTimer = null;
					const mod = server.moduleGraph.getModuleById(resolved$1(FOLDERS_VMOD));
					if (mod) server.moduleGraph.invalidateModule(mod);
				}, 100);
			};
			server.watcher.add(manifestPath);
			server.watcher.on("change", (p) => {
				if (p === manifestPath) invalidateFolders();
			});
			server.watcher.on("add", (p) => {
				if (p === manifestPath) invalidateFolders();
			});
			server.watcher.on("unlink", (p) => {
				if (p === manifestPath) invalidateFolders();
			});
		}
	};
}
function invalidateSlidesModule(server) {
	const mod = server.moduleGraph.getModuleById(resolved$1(SLIDES_VMOD));
	if (mod) server.moduleGraph.invalidateModule(mod);
}
async function loadUserConfig(userCwd) {
	const file = path.join(userCwd, CONFIG_FILE);
	if (!existsSync(file)) return {};
	return (await loadConfigFromFile({
		command: "serve",
		mode: "development"
	}, file, userCwd, "silent"))?.config ?? {};
}
//#endregion
//#region src/vite/routes/agent-events.ts
function createAgentBroadcast(ws, enabled) {
	const sockets = /* @__PURE__ */ new Set();
	ws.on("connection", (socket, req) => {
		if (!enabled || !isLoopbackRequest(req)) return;
		sockets.add(socket);
		socket.on("close", () => sockets.delete(socket));
	});
	return (event) => {
		const frame = JSON.stringify({
			type: "custom",
			event: AGENT_EVENT,
			data: event
		});
		for (const socket of sockets) if (socket.readyState === socket.OPEN) socket.send(frame);
	};
}
//#endregion
//#region src/vite/routes/agent.ts
function parseContext(raw) {
	if (!raw || typeof raw !== "object") return void 0;
	const r = raw;
	const ctx = {};
	if (typeof r.slideId === "string" && SLIDE_ID_RE.test(r.slideId)) ctx.slideId = r.slideId;
	if (typeof r.slideTitle === "string") ctx.slideTitle = r.slideTitle.slice(0, 120);
	if (typeof r.pageNumber === "number" && Number.isFinite(r.pageNumber)) ctx.pageNumber = Math.max(1, Math.floor(r.pageNumber));
	if (typeof r.totalPages === "number" && Number.isFinite(r.totalPages)) ctx.totalPages = Math.max(1, Math.floor(r.totalPages));
	if (typeof r.pendingComments === "number" && Number.isFinite(r.pendingComments)) ctx.pendingComments = Math.max(0, Math.floor(r.pendingComments));
	if (r.newDeck === true) ctx.newDeck = true;
	const sel = r.selection;
	if (sel && typeof sel === "object") {
		const s = sel;
		if (typeof s.line === "number" && typeof s.column === "number") ctx.selection = {
			line: Math.max(1, Math.floor(s.line)),
			column: Math.max(0, Math.floor(s.column)),
			tagName: typeof s.tagName === "string" ? s.tagName.slice(0, 32) : "element",
			text: typeof s.text === "string" ? s.text.slice(0, 120) : ""
		};
	}
	return ctx;
}
const MODEL_RE = /^[\w.:[\]-]{1,80}$/;
function parseModel(raw) {
	return typeof raw === "string" && MODEL_RE.test(raw) ? raw : null;
}
async function renamePlaceholderDeck(server, ctx, store, broadcast, closing, turn) {
	const session = store.get(turn.sessionId);
	const slideId = session?.slideId;
	if (!session || !slideId || !UNTITLED_SLIDE_ID_RE.test(slideId)) return;
	const start = session.items.findIndex((i) => i.id === turn.userItemId);
	let marked = null;
	for (const item of session.items.slice(start + 1)) {
		if (item.kind !== "assistant") continue;
		const slug = extractDeckSlug(item.text);
		if (slug === null) continue;
		marked = slug;
		store.updateItem(session.id, item.id, "assistant", { text: stripDeckSlug(item.text) });
	}
	if (store.list().some((s) => s.slideId === slideId && s.status === "running")) return;
	const entry = resolveSlideEntry(ctx.slidesRoot, slideId);
	if (!entry) return;
	let source;
	try {
		source = await fs.readFile(entry, "utf8");
	} catch {
		return;
	}
	const meta = readMetaTitleInSource(source);
	if (meta.kind !== "found" || meta.title === "Untitled") return;
	const desired = slugifyTitle(marked ?? "") || slugifyTitle(meta.title);
	if (!desired || UNTITLED_SLIDE_ID_RE.test(desired)) return;
	if (store.list().some((s) => s.slideId === slideId && s.status === "running")) return;
	if (closing()) return;
	recordWrite(entry);
	const renamed = await renameSlideDir(ctx.slidesRoot, slideId, desired);
	if (!renamed.ok) return;
	recordWrite(path.join(renamed.to, "index.tsx"));
	const manifest = await readManifest(ctx.manifestPath);
	const folderId = manifest.assignments[slideId];
	if (folderId) {
		delete manifest.assignments[slideId];
		manifest.assignments[renamed.slideId] = folderId;
		await writeManifest(ctx.manifestPath, manifest);
	}
	for (const s of store.list()) if (s.slideId === slideId) store.patch(s.id, { slideId: renamed.slideId });
	invalidateSlidesModule(server);
	broadcast({
		type: "slide-renamed",
		from: slideId,
		to: renamed.slideId
	});
}
function parseRespond(raw) {
	if (!raw || typeof raw !== "object") return null;
	const r = raw;
	if (r.cancel === true) return { cancel: true };
	if (typeof r.allow === "boolean") return { allow: r.allow };
	if (r.answers && typeof r.answers === "object") {
		const answers = {};
		for (const [k, v] of Object.entries(r.answers)) if (typeof v === "string") answers[k] = v;
		return { answers };
	}
	return null;
}
function parseTurnSettings(raw) {
	const settings = {};
	const context = parseContext(raw.context);
	if (context) settings.context = context;
	if (isAgentPermissionMode(raw.permissionMode)) settings.permissionMode = raw.permissionMode;
	if ("model" in raw) settings.model = parseModel(raw.model);
	if ("effort" in raw) settings.effort = isAgentEffort(raw.effort) ? raw.effort : null;
	return settings;
}
const AGENT_BODY_LIMIT = 1048576;
const STOP_TIMEOUT_MS = SHUTDOWN_GRACE_MS - 1e3;
var ClosingError = class extends Error {};
function registerAgentRoutes(server, ctx) {
	const providers = createProviders();
	const store = createSessionStore({ file: path.join(ctx.userCwd, "node_modules", ".open-slide", "agent-sessions.json") });
	const broadcast = createAgentBroadcast(server.ws, ctx.agentEnabled);
	let closed = null;
	const runner = createAgentRunner({
		userCwd: ctx.userCwd,
		writableRoots: [ctx.slidesRoot, ctx.globalAssetsRoot],
		store,
		providers,
		onTurnEnd: (turn) => renamePlaceholderDeck(server, ctx, store, broadcast, () => closed !== null, turn)
	});
	store.subscribe(broadcast);
	const close = () => {
		closed ??= (async () => {
			let timer;
			const timeout = new Promise((resolve) => {
				timer = setTimeout(resolve, STOP_TIMEOUT_MS);
			});
			await Promise.race([runner.stopAll(), timeout]);
			clearTimeout(timer);
			await store.close();
		})();
		return closed;
	};
	const assertOpen = () => {
		if (closed) throw new ClosingError();
	};
	const installsInFlight = /* @__PURE__ */ new Map();
	server.middlewares.use("/__agent", async (req, res, next) => {
		const url = new URL(req.url ?? "/", "http://local");
		const method = req.method ?? "GET";
		const segments = url.pathname.split("/").filter(Boolean);
		const enabled = ctx.agentEnabled && isLoopbackRequest(req);
		try {
			if (method === "GET" && url.pathname === "/status") {
				res.setHeader("cache-control", "no-store");
				if (!enabled) return json(res, 200, {
					enabled: false,
					packageManager: "",
					providers: []
				});
				const pm = await detectPackageManager(ctx.userCwd);
				return json(res, 200, await agentStatus(ctx.userCwd, providers, pm));
			}
			if (!enabled) return json(res, 404, { error: "agent panel disabled" });
			if (method !== "GET") assertOpen();
			if (method === "POST" && url.pathname === "/install") {
				const guard = validateMutationRequest(req, { requireJsonBody: true });
				if (!guard.ok) return json(res, guard.status, { error: guard.error });
				const body = await readBody(req, AGENT_BODY_LIMIT);
				assertOpen();
				if (!isAgentProviderId(body.provider)) return json(res, 400, { error: "invalid provider" });
				const provider = providers[body.provider];
				const pm = await detectPackageManager(ctx.userCwd);
				const pkg = provider.sdkPackage;
				let install = installsInFlight.get(pkg);
				if (!install) {
					install = installSdk(pm, pkg, ctx.userCwd).finally(() => installsInFlight.delete(pkg));
					installsInFlight.set(pkg, install);
				}
				await install;
				return json(res, 200, { ok: true });
			}
			if (method === "GET" && url.pathname === "/sessions") {
				res.setHeader("cache-control", "no-store");
				return json(res, 200, {
					sessions: store.list(),
					rev: store.rev()
				});
			}
			if (method === "POST" && url.pathname === "/sessions") {
				const guard = validateMutationRequest(req, { requireJsonBody: true });
				if (!guard.ok) return json(res, guard.status, { error: guard.error });
				const body = await readBody(req, AGENT_BODY_LIMIT);
				assertOpen();
				if (!isAgentProviderId(body.provider)) return json(res, 400, { error: "invalid provider" });
				const slideId = typeof body.slideId === "string" && SLIDE_ID_RE.test(body.slideId) ? body.slideId : null;
				return json(res, 200, store.create(body.provider, slideId));
			}
			if (segments[0] === "sessions" && segments[1]) {
				const id = segments[1];
				const action = segments[2];
				const session = store.get(id);
				if (!session) return json(res, 404, { error: "session not found" });
				if (method === "GET" && !action) {
					res.setHeader("cache-control", "no-store");
					return json(res, 200, {
						...session,
						rev: store.rev()
					});
				}
				if (method === "DELETE" && !action) {
					const guard = validateMutationRequest(req);
					if (!guard.ok) return json(res, guard.status, { error: guard.error });
					runner.stop(id);
					store.remove(id);
					return json(res, 200, { ok: true });
				}
				if (method === "POST" && action === "messages") {
					const guard = validateMutationRequest(req, { requireJsonBody: true });
					if (!guard.ok) return json(res, guard.status, { error: guard.error });
					const body = await readBody(req, AGENT_BODY_LIMIT);
					assertOpen();
					if (typeof body.text !== "string" || !body.text.trim()) return json(res, 400, { error: "missing text" });
					if (runner.isRunning(id)) return json(res, 409, { error: "session is already running" });
					if (body.edit !== void 0 && !session.items.some((i) => i.id === body.edit && i.kind === "user")) return json(res, 400, { error: "unknown message" });
					await runner.send(id, {
						text: body.text,
						context: parseContext(body.context),
						permissionMode: isAgentPermissionMode(body.permissionMode) ? body.permissionMode : void 0,
						model: parseModel(body.model),
						effort: isAgentEffort(body.effort) ? body.effort : null,
						edit: typeof body.edit === "string" ? body.edit : void 0
					});
					return json(res, 202, { ok: true });
				}
				if (method === "POST" && action === "stop") {
					const guard = validateMutationRequest(req);
					if (!guard.ok) return json(res, guard.status, { error: guard.error });
					return json(res, 200, { ok: runner.stop(id) });
				}
				if (method === "POST" && action === "respond") {
					const guard = validateMutationRequest(req, { requireJsonBody: true });
					if (!guard.ok) return json(res, guard.status, { error: guard.error });
					const body = await readBody(req, AGENT_BODY_LIMIT);
					assertOpen();
					const payload = parseRespond(body);
					if (typeof body.itemId !== "string" || !payload) return json(res, 400, { error: "invalid response" });
					const ok = runner.respond(id, body.itemId, payload, parseTurnSettings(body));
					return json(res, ok ? 200 : 409, ok ? { ok } : { error: "nothing pending" });
				}
			}
			next();
		} catch (err) {
			if (err instanceof BodyTooLargeError) return json(res, 413, { error: err.message });
			if (err instanceof ClosingError) return json(res, 503, { error: "the dev server is shutting down" });
			json(res, 500, { error: String(err.message ?? err) });
		}
	});
	return close;
}
//#endregion
//#region src/editing/babel-walk.ts
const SKIP_KEYS = /* @__PURE__ */ new Set([
	"loc",
	"start",
	"end",
	"type",
	"extra",
	"leadingComments",
	"trailingComments",
	"innerComments"
]);
function walk(ast, visit, accept) {
	let stopped = false;
	const recurse = (node) => {
		if (stopped || !node || typeof node !== "object") return;
		if (Array.isArray(node)) {
			for (const c of node) recurse(c);
			return;
		}
		const n = node;
		if (typeof n.type !== "string") return;
		if (accept(n) && visit(n) === "stop") {
			stopped = true;
			return;
		}
		for (const key of Object.keys(n)) {
			if (SKIP_KEYS.has(key)) continue;
			recurse(n[key]);
		}
	};
	recurse(ast);
}
const isJsx = (n) => isJSXElement(n) || isJSXFragment(n);
const acceptAll = () => true;
function walkJsx(ast, visit) {
	walk(ast, visit, isJsx);
}
function walkAll(ast, visit) {
	walk(ast, visit, acceptAll);
}
/** Parse with error recovery; recoverable syntax errors are kept in `errors`. */
function tryParse(source) {
	try {
		return parse(source, {
			sourceType: "module",
			plugins: ["typescript", "jsx"],
			errorRecovery: true
		});
	} catch {
		return null;
	}
}
/** `tryParse`, but a source with any recovered error is rejected outright. */
function parseSource(source) {
	const ast = tryParse(source);
	if (!ast) return null;
	return ast.errors && ast.errors.length > 0 ? null : ast;
}
/** JSX nodes enclosing (line, column), innermost first. */
function findJsxAncestors(ast, line, column) {
	const hits = [];
	walkJsx(ast, (n) => {
		if (!n.loc || !isJSXElement(n) && !isJSXFragment(n)) return;
		const s = n.loc.start;
		const e = n.loc.end;
		const afterStart = line > s.line || line === s.line && column >= s.column;
		const beforeEnd = line < e.line || line === e.line && column < e.column;
		if (afterStart && beforeEnd) hits.push({
			node: n,
			size: (n.end ?? 0) - (n.start ?? 0)
		});
	});
	hits.sort((a, b) => a.size - b.size);
	return hits.map((h) => h.node);
}
//#endregion
//#region src/app/lib/text-diff.ts
function textDiff(prevText, nextText) {
	let start = 0;
	while (start < prevText.length && start < nextText.length && prevText[start] === nextText[start]) start += 1;
	let prevEnd = prevText.length;
	let nextEnd = nextText.length;
	while (prevEnd > start && nextEnd > start && prevText[prevEnd - 1] === nextText[nextEnd - 1]) {
		prevEnd -= 1;
		nextEnd -= 1;
	}
	return {
		start,
		end: prevEnd,
		value: nextText.slice(start, nextEnd)
	};
}
//#endregion
//#region src/editing/edit-ops.ts
function jsString(s) {
	return `'${s.replace(/\\/g, "\\\\").replace(/'/g, "\\'").replace(/\n/g, "\\n")}'`;
}
function spliceRange(node, text) {
	return {
		from: node.start ?? 0,
		to: node.end ?? 0,
		text
	};
}
function applySplices(source, splices) {
	const ordered = [...splices].sort((a, b) => b.from - a.from);
	let next = source;
	for (const sp of ordered) next = next.slice(0, sp.from) + sp.text + next.slice(sp.to);
	if (!parseSource(next)) return {
		ok: false,
		status: 422,
		error: "edit would produce invalid source"
	};
	return {
		ok: true,
		source: next
	};
}
function formatJsxAttrValue(value) {
	if (/^[^"\\<>&{}\n\r]*$/.test(value)) return `"${value}"`;
	return `{${jsString(value)}}`;
}
function jsxAttrName(attr) {
	return t.isJSXIdentifier(attr.name) ? attr.name.name : null;
}
function findJsxAttr(opening, name) {
	for (const attr of opening.attributes) if (t.isJSXAttribute(attr) && jsxAttrName(attr) === name) return attr;
	return null;
}
function readJsxStringAttr(opening, name) {
	const v = findJsxAttr(opening, name)?.value;
	if (!v) return null;
	if (t.isStringLiteral(v)) return v.value;
	if (t.isJSXExpressionContainer(v) && t.isStringLiteral(v.expression)) return v.expression.value;
	return null;
}
function readJsxNumberAttr(opening, name) {
	const v = findJsxAttr(opening, name)?.value;
	if (!v || !t.isJSXExpressionContainer(v)) return null;
	if (!t.isNumericLiteral(v.expression)) return null;
	const n = v.expression.value;
	return Number.isFinite(n) ? n : null;
}
function findImports$1(ast) {
	const out = [];
	for (const node of ast.program.body) {
		if (!t.isImportDeclaration(node)) continue;
		let def = null;
		for (const spec of node.specifiers) if (t.isImportDefaultSpecifier(spec)) {
			def = spec.local.name;
			break;
		}
		out.push({
			node,
			source: node.source.value,
			defaultIdent: def
		});
	}
	return out;
}
function collectTopLevelIdentifiers(ast) {
	const names = /* @__PURE__ */ new Set();
	for (const imp of findImports$1(ast)) {
		if (imp.defaultIdent) names.add(imp.defaultIdent);
		for (const spec of imp.node.specifiers) if (!t.isImportDefaultSpecifier(spec)) names.add(spec.local.name);
	}
	return names;
}
function safeAssetIdentifier(filename, taken) {
	const stem = filename.replace(/\.[^.]+$/, "");
	let camel = "";
	let upper = false;
	for (const ch of stem) if (/[A-Za-z0-9]/.test(ch)) {
		camel += upper ? ch.toUpperCase() : ch;
		upper = false;
	} else upper = camel.length > 0;
	let base = camel;
	if (!base || !/^[A-Za-z_$]/.test(base)) base = `asset${base.charAt(0).toUpperCase()}${base.slice(1)}` || "asset";
	base = base.charAt(0).toLowerCase() + base.slice(1);
	let candidate = base;
	let i = 2;
	while (taken.has(candidate)) {
		candidate = `${base}${i}`;
		i += 1;
	}
	return candidate;
}
function findJsxByStart(ast, line, column) {
	let hit = null;
	walkJsx(ast, (n) => {
		if (!t.isJSXElement(n) || !n.loc) return;
		const s = n.loc.start;
		if (s.line === line && s.column === column) {
			hit = n;
			return "stop";
		}
	});
	return hit;
}
function findInnermostJsxElement(ast, line, column) {
	const exact = findJsxByStart(ast, line, column);
	if (exact) return exact;
	for (const n of findJsxAncestors(ast, line, column)) if (t.isJSXElement(n)) return n;
	return null;
}
function findUniqueElementByText(ast, prevText) {
	const hits = [];
	walkJsx(ast, (n) => {
		if (!t.isJSXElement(n)) return;
		if (textRangeContent(collectTextRangeParts(n)) !== prevText) return;
		hits.push({
			node: n,
			size: (n.end ?? 0) - (n.start ?? 0)
		});
	});
	if (hits.length === 0) return null;
	hits.sort((a, b) => a.size - b.size);
	const best = hits[0];
	const bestStart = best.node.start ?? 0;
	const bestEnd = best.node.end ?? 0;
	return hits.slice(1).some(({ node }) => (node.start ?? 0) > bestStart || (node.end ?? 0) < bestEnd) ? null : best.node;
}
function fallbackTextForOps(ops) {
	for (const op of ops) if ((op.kind === "set-style" || op.kind === "set-text" || op.kind === "set-text-range-style") && op.prevText !== void 0) return op.prevText;
	return null;
}
function hasOnlyTextOps(ops) {
	return ops.length > 0 && ops.every((op) => op.kind === "set-text");
}
function elementTextMatches(element, prevText) {
	return textRangeContent(collectTextRangeParts(element)) === prevText;
}
function findElementForEdit(ast, line, column, ops) {
	if (ops.some((op) => op.kind === "remove-element")) return findJsxByStart(ast, line, column);
	const element = findInnermostJsxElement(ast, line, column);
	const prevText = fallbackTextForOps(ops);
	if (prevText === null) return element;
	if (hasOnlyTextOps(ops) && element && (elementTextMatches(element, prevText) || elementTextCandidateMatches(ast, element, prevText))) return element;
	return findUniqueElementByText(ast, prevText) ?? element;
}
function buildStyleSplice(source, element, ops) {
	const opening = element.openingElement;
	const existing = findJsxAttr(opening, "style");
	const entries = [];
	let hasRawEntry = false;
	if (existing) {
		const value = existing.value;
		if (!value || !t.isJSXExpressionContainer(value)) return { error: "style attribute has unsupported form" };
		const expr = value.expression;
		if (!t.isObjectExpression(expr)) {
			if (typeof expr.start !== "number" || typeof expr.end !== "number") return { error: "style value missing source range" };
			entries.push({
				kind: "raw",
				text: `...(${source.slice(expr.start, expr.end)})`
			});
			hasRawEntry = true;
		} else for (const prop of expr.properties) if (t.isObjectProperty(prop) && !prop.computed) {
			let keyName = null;
			if (t.isIdentifier(prop.key)) keyName = prop.key.name;
			else if (t.isStringLiteral(prop.key)) keyName = prop.key.value;
			if (!keyName) return { error: "style has unsupported key" };
			const v = prop.value;
			if (typeof prop.key.start !== "number" || typeof prop.key.end !== "number" || typeof v.start !== "number" || typeof v.end !== "number") return { error: "style value missing source range" };
			entries.push({
				kind: "prop",
				key: keyName,
				keyText: source.slice(prop.key.start, prop.key.end),
				valueText: source.slice(v.start, v.end)
			});
		} else {
			if (typeof prop.start !== "number" || typeof prop.end !== "number") return { error: "style value missing source range" };
			entries.push({
				kind: "raw",
				text: source.slice(prop.start, prop.end)
			});
			hasRawEntry = true;
		}
	}
	for (const op of ops) {
		const matching = entries.filter((entry) => entry.kind === "prop" && entry.key === op.key);
		if (op.value === null) {
			for (const entry of matching) entries.splice(entries.indexOf(entry), 1);
			if (hasRawEntry) entries.push({
				kind: "prop",
				key: op.key,
				keyText: op.key,
				valueText: "undefined"
			});
		} else if (matching.length > 0) matching[matching.length - 1].valueText = jsString(op.value);
		else entries.push({
			kind: "prop",
			key: op.key,
			keyText: op.key,
			valueText: jsString(op.value)
		});
	}
	if (entries.length === 0) {
		if (!existing) return null;
		let from = existing.start ?? 0;
		if (from > 0 && source[from - 1] === " ") from -= 1;
		return {
			from,
			to: existing.end ?? 0,
			text: ""
		};
	}
	const newAttr = `style={{ ${entries.map((entry) => entry.kind === "prop" ? `${entry.keyText}: ${entry.valueText}` : entry.text).join(", ")} }}`;
	if (existing) {
		const lastAttr = opening.attributes[opening.attributes.length - 1];
		if (lastAttr && lastAttr !== existing && typeof lastAttr.end === "number") {
			const attrsAfterStyle = source.slice(existing.end ?? 0, lastAttr.end).replace(/^[ \t]+/, "");
			return {
				from: existing.start ?? 0,
				to: lastAttr.end,
				text: `${attrsAfterStyle} ${newAttr}`
			};
		}
		return {
			from: existing.start ?? 0,
			to: existing.end ?? 0,
			text: newAttr
		};
	}
	const at = opening.attributes[opening.attributes.length - 1]?.end ?? opening.name.end ?? 0;
	return {
		from: at,
		to: at,
		text: ` ${newAttr}`
	};
}
function formatJsxText(value) {
	if (/[{}<>]/.test(value) || /^\s|\s$/.test(value) || value === "") return `{${jsString(value)}}`;
	return value;
}
function meaningfulChildren(parent) {
	return parent.children.filter((c) => {
		if (t.isJSXText(c)) return c.value.trim() !== "";
		return true;
	});
}
function isOnlyMeaningfulChild(parent, child) {
	const meaningful = meaningfulChildren(parent);
	return meaningful.length === 1 && meaningful[0] === child;
}
function wrapSplice(parent, text) {
	const first = parent.children[0];
	const last = parent.children[parent.children.length - 1];
	return {
		from: first.start ?? 0,
		to: last.end ?? 0,
		text
	};
}
function splitLinesWithOffsets(value) {
	const lines = [];
	let start = 0;
	for (let i = 0; i < value.length; i++) {
		const ch = value[i];
		if (ch !== "\n" && ch !== "\r") continue;
		lines.push({
			text: value.slice(start, i),
			start
		});
		if (ch === "\r" && value[i + 1] === "\n") i += 1;
		start = i + 1;
	}
	lines.push({
		text: value.slice(start),
		start
	});
	return lines;
}
function cleanJsxTextWithOffsets(value) {
	const lines = splitLinesWithOffsets(value);
	let lastNonEmptyLine = 0;
	for (let i = 0; i < lines.length; i++) if (lines[i].text.trim()) lastNonEmptyLine = i;
	let text = "";
	const offsets = [];
	for (let i = 0; i < lines.length; i++) {
		const chars = Array.from(lines[i].text, (ch, j) => ({
			ch: ch === "	" ? " " : ch,
			offset: lines[i].start + j
		}));
		let from = 0;
		let to = chars.length;
		if (i !== 0) while (from < to && chars[from].ch === " ") from += 1;
		if (i !== lines.length - 1) while (to > from && chars[to - 1].ch === " ") to -= 1;
		if (from >= to) continue;
		for (const item of chars.slice(from, to)) {
			text += item.ch;
			offsets.push(item.offset);
		}
		if (i !== lastNonEmptyLine) {
			text += " ";
			offsets.push(null);
		}
	}
	return {
		text,
		offsets
	};
}
function isJsxBrElement(node) {
	if (!t.isJSXElement(node)) return false;
	const name = node.openingElement.name;
	return t.isJSXIdentifier(name) && name.name.toLowerCase() === "br";
}
function collectTextCandidates(element, out) {
	const meaningful = meaningfulChildren(element);
	const isSole = meaningful.length === 1;
	for (const child of meaningful) if (t.isJSXText(child)) {
		const current = child.value.trim();
		if (!current) continue;
		out.push({
			current,
			splice: (v) => isSole ? wrapSplice(element, formatJsxText(v)) : {
				from: child.start ?? 0,
				to: child.end ?? 0,
				text: formatJsxText(v)
			}
		});
	} else if (t.isJSXExpressionContainer(child)) {
		const expr = child.expression;
		if (t.isStringLiteral(expr) || t.isNumericLiteral(expr)) {
			const current = String(expr.value);
			out.push({
				current,
				splice: (v) => isSole ? wrapSplice(element, `{${jsString(v)}}`) : {
					from: child.start ?? 0,
					to: child.end ?? 0,
					text: `{${jsString(v)}}`
				}
			});
		}
	} else if (t.isJSXElement(child) || t.isJSXFragment(child)) collectTextCandidates(child, out);
}
function collectTextRangeParts(element) {
	const parts = [];
	collectTextRangePartsRaw(element, parts);
	return normalizeTextRangeParts(parts);
}
function collectTextRangePartsRaw(element, out) {
	for (const child of element.children) if (t.isJSXText(child)) {
		const { text: current, offsets } = cleanJsxTextWithOffsets(child.value);
		if (current) out.push({
			node: child,
			parent: element,
			current,
			raw: child.value,
			text: formatJsxText,
			offsets
		});
	} else if (t.isJSXExpressionContainer(child)) {
		const expression = child.expression;
		if (t.isStringLiteral(expression) || t.isNumericLiteral(expression)) {
			const raw = String(expression.value);
			const current = raw;
			if (current) out.push({
				node: child,
				parent: element,
				current,
				raw,
				text: (value) => `{${jsString(value)}}`,
				offsets: Array.from({ length: current.length }, (_, i) => i)
			});
		}
	} else if (isJsxBrElement(child)) out.push({
		node: child,
		current: "\n"
	});
	else if (t.isJSXElement(child) || t.isJSXFragment(child)) collectTextRangePartsRaw(child, out);
}
function normalizeTextRangeParts(parts) {
	return parts.flatMap((part, index) => {
		if (!("raw" in part)) return [part];
		let start = 0;
		let end = part.current.length;
		if (parts[index - 1]?.current === "\n") while (start < end && /\s/.test(part.current[start] ?? "")) start++;
		if (parts[index + 1]?.current === "\n") while (end > start && /\s/.test(part.current[end - 1] ?? "")) end--;
		if (start === 0 && end === part.current.length) return [part];
		if (start >= end) return [];
		return [{
			...part,
			current: part.current.slice(start, end),
			offsets: part.offsets.slice(start, end)
		}];
	});
}
function resetValueForRangeStyle(key) {
	if (key === "fontWeight") return "400";
	if (key === "fontStyle") return "normal";
	return null;
}
function styleSpanForText(text, key, value) {
	const styleValue = value ?? resetValueForRangeStyle(key);
	if (styleValue === null) return formatJsxText(text);
	return `<span style={{ ${key}: ${jsString(styleValue)} }}>${formatJsxText(text)}</span>`;
}
function textRangeContent(parts) {
	return parts.map((part) => part.current).join("");
}
function compactText(value) {
	return value.replace(/\s+/g, "");
}
function textMatchesExpected(current, expected) {
	return current === expected || compactText(current) === compactText(expected);
}
function formatRichText(value, formatText = formatJsxText) {
	return value.split("\n").map((part) => formatText(part)).join("<br />");
}
function formatOptionalText(value, formatText) {
	return value ? formatText(value) : "";
}
function textLeafSplice(part, value) {
	const rawRange = textLeafRawRange(part, 0, part.current.length);
	if (!rawRange) return spliceRange(part.node, part.text(value));
	const { rawStart, rawEnd } = rawRange;
	return {
		from: part.node.start ?? 0,
		to: part.node.end ?? 0,
		text: `${part.raw.slice(0, rawStart)}${formatRichText(value, part.text)}${part.raw.slice(rawEnd)}`
	};
}
function textLeafRawRange(part, start, end) {
	if (start >= end) return null;
	let first = null;
	let last = null;
	for (let i = start; i < end; i++) {
		const offset = part.offsets[i];
		if (offset === void 0) return null;
		if (offset === null) continue;
		first ??= offset;
		last = offset;
	}
	if (first === null || last === null) return null;
	return {
		rawStart: first,
		rawEnd: last + 1
	};
}
function buildTextRangeReplaceSplices(parts, start, end, value) {
	const splices = [];
	let offset = 0;
	let inserted = false;
	for (const part of parts) {
		const partStart = offset;
		const partEnd = partStart + part.current.length;
		offset = partEnd;
		const overlaps = start < partEnd && end > partStart;
		const insertsHere = start === end && !inserted && start >= partStart && start <= partEnd;
		if (!overlaps && !insertsHere) continue;
		if ("raw" in part) {
			const localStart = Math.max(start, partStart) - partStart;
			const localEnd = overlaps ? Math.min(end, partEnd) - partStart : localStart;
			const nextText = `${part.current.slice(0, localStart)}${inserted ? "" : value}${part.current.slice(localEnd)}`;
			splices.push(textLeafSplice(part, nextText));
		} else if (overlaps) splices.push(spliceRange(part.node, inserted ? "" : formatRichText(value)));
		else if (insertsHere) {
			const at = start === partStart ? part.node.start ?? 0 : part.node.end ?? 0;
			splices.push({
				from: at,
				to: at,
				text: formatRichText(value)
			});
		}
		inserted = true;
	}
	if (!inserted && start === end && start === offset) {
		const last = parts[parts.length - 1];
		if (!last) return { error: "element has no editable text" };
		if ("raw" in last) splices.push(textLeafSplice(last, `${last.current}${value}`));
		else splices.push({
			from: last.node.end ?? 0,
			to: last.node.end ?? 0,
			text: formatRichText(value)
		});
	}
	return splices;
}
function buildTextContentSplices(element, value, prevText) {
	const parts = collectTextRangeParts(element);
	const current = textRangeContent(parts);
	if (!textMatchesExpected(current, prevText)) return { error: "no text candidate matches the current value" };
	const diff = textDiff(current, value);
	if (diff.start === diff.end && diff.value === "") return [];
	return buildTextRangeReplaceSplices(parts, diff.start, diff.end, diff.value);
}
function buildTextRangeStyleSplices(ast, source, element, start, end, op, prevText) {
	if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end <= start) return { error: "invalid text range" };
	const parts = collectTextRangeParts(element);
	const renderedText = textRangeContent(parts);
	const current = prevText ?? renderedText;
	if (!current) return { error: "element has no editable text" };
	if (end > current.length) return { error: "text range is out of bounds" };
	if (prevText !== void 0 && renderedText !== prevText) {
		if (elementTextCandidateMatches(ast, element, prevText)) {
			const result = buildStyleSplice(source, element, [op]);
			if (result && "error" in result) return result;
			return result ? [result] : [];
		}
		return { error: "no text candidate matches the current value" };
	}
	const splices = [];
	let leafStart = 0;
	for (const leaf of parts) {
		const leafEnd = leafStart + leaf.current.length;
		if (!("raw" in leaf)) {
			leafStart = leafEnd;
			continue;
		}
		const selectedStart = Math.max(start, leafStart);
		const selectedEnd = Math.min(end, leafEnd);
		if (selectedStart >= selectedEnd) {
			leafStart = leafEnd;
			continue;
		}
		if (selectedStart === leafStart && selectedEnd === leafEnd && t.isJSXElement(leaf.parent) && leaf.parent !== element && isOnlyMeaningfulChild(leaf.parent, leaf.node)) {
			const result = buildStyleSplice(source, leaf.parent, [op]);
			if (result && "error" in result) return result;
			if (result) splices.push(result);
			leafStart = leafEnd;
			continue;
		}
		const localStart = selectedStart - leafStart;
		const localEnd = selectedEnd - leafStart;
		const rawRange = textLeafRawRange(leaf, localStart, localEnd);
		if (!rawRange) return { error: "text range source mismatch" };
		const raw = leaf.raw;
		const { rawStart, rawEnd } = rawRange;
		const before = raw.slice(0, rawStart);
		const selected = leaf.current.slice(localStart, localEnd);
		const after = raw.slice(rawEnd);
		const beforeText = t.isJSXText(leaf.node) ? before : formatOptionalText(before, leaf.text);
		const afterText = t.isJSXText(leaf.node) ? after : formatOptionalText(after, leaf.text);
		splices.push(spliceRange(leaf.node, `${beforeText}${styleSpanForText(selected, op.key, op.value)}${afterText}`));
		leafStart = leafEnd;
	}
	return splices.length > 0 ? splices : null;
}
function propPassthroughName(element) {
	const meaningful = meaningfulChildren(element);
	if (meaningful.length !== 1) return null;
	const child = meaningful[0];
	if (!t.isJSXExpressionContainer(child)) return null;
	return t.isIdentifier(child.expression) ? child.expression.name : null;
}
function findEnclosingComponent(ast, target) {
	let best = null;
	let bestSize = Number.POSITIVE_INFINITY;
	const targetStart = target.start ?? 0;
	const targetEnd = target.end ?? 0;
	const consider = (name, fn) => {
		if (!/^[A-Z]/.test(name)) return;
		const fnStart = fn.start ?? 0;
		const fnEnd = fn.end ?? 0;
		if (fnStart > targetStart || fnEnd < targetEnd) return;
		const size = fnEnd - fnStart;
		if (size < bestSize) {
			best = {
				name,
				fn
			};
			bestSize = size;
		}
	};
	const visitDecl = (decl) => {
		if (t.isFunctionDeclaration(decl) && decl.id) consider(decl.id.name, decl);
		else if (t.isVariableDeclaration(decl)) for (const d of decl.declarations) {
			if (!t.isVariableDeclarator(d) || !t.isIdentifier(d.id) || !d.init) continue;
			if (t.isArrowFunctionExpression(d.init) || t.isFunctionExpression(d.init)) consider(d.id.name, d.init);
		}
	};
	for (const decl of ast.program.body) {
		visitDecl(decl);
		if (t.isExportNamedDeclaration(decl) || t.isExportDefaultDeclaration(decl)) {
			const inner = decl.declaration;
			if (inner && (t.isStatement(inner) || t.isFunctionDeclaration(inner))) visitDecl(inner);
		}
	}
	return best;
}
function componentDestructuresProp(fn, propName) {
	if (fn.params.length === 0) return false;
	let first = fn.params[0];
	if (t.isAssignmentPattern(first)) first = first.left;
	if (!t.isObjectPattern(first)) return false;
	for (const prop of first.properties) {
		if (!t.isObjectProperty(prop)) continue;
		if (t.isIdentifier(prop.key) && prop.key.name === propName) return true;
		if (t.isStringLiteral(prop.key) && prop.key.value === propName) return true;
	}
	return false;
}
function collectCallSiteCandidates(ast, componentName) {
	const out = [];
	walkJsx(ast, (n) => {
		if (!t.isJSXElement(n)) return;
		const elName = n.openingElement.name;
		if (t.isJSXIdentifier(elName) && elName.name === componentName) collectTextCandidates(n, out);
	});
	return out;
}
function collectPropCallSiteCandidates(ast, componentName, propName) {
	const out = [];
	walkJsx(ast, (n) => {
		if (!t.isJSXElement(n)) return;
		const elName = n.openingElement.name;
		if (!t.isJSXIdentifier(elName) || elName.name !== componentName) return;
		const attr = findJsxAttr(n.openingElement, propName);
		if (!attr?.value) return;
		const v = attr.value;
		if (t.isStringLiteral(v)) out.push({
			current: v.value,
			splice: (s) => spliceRange(v, formatJsxAttrValue(s))
		});
		else if (t.isJSXExpressionContainer(v)) {
			const expr = v.expression;
			if (t.isStringLiteral(expr) || t.isNumericLiteral(expr)) out.push({
				current: String(expr.value),
				splice: (s) => spliceRange(v, formatJsxAttrValue(s))
			});
		}
	});
	return out;
}
function findEnclosingMapCallback(ast, target) {
	let best = null;
	const targetStart = target.start ?? 0;
	const targetEnd = target.end ?? 0;
	walkAll(ast, (node) => {
		if (!t.isCallExpression(node)) return;
		const callee = node.callee;
		if (!t.isMemberExpression(callee) || callee.computed) return;
		if (!t.isIdentifier(callee.property)) return;
		if (callee.property.name !== "map" && callee.property.name !== "flatMap") return;
		const fn = node.arguments[0];
		if (!fn || !t.isArrowFunctionExpression(fn) && !t.isFunctionExpression(fn)) return;
		const fnStart = fn.start ?? 0;
		const fnEnd = fn.end ?? 0;
		if (fnStart > targetStart || fnEnd < targetEnd) return;
		if (!t.isExpression(callee.object)) return;
		const size = fnEnd - fnStart;
		if (!best || size < best.size) best = {
			fn,
			arrayArg: callee.object,
			size
		};
	});
	if (!best) return null;
	const found = best;
	return {
		fn: found.fn,
		arrayArg: found.arrayArg
	};
}
function resolveArrayLiteralElements(ast, expr) {
	const dropHoles = (arr) => arr.elements.filter((e) => e != null);
	if (t.isArrayExpression(expr)) return dropHoles(expr);
	if (!t.isIdentifier(expr)) return null;
	const name = expr.name;
	const useStart = expr.start ?? 0;
	let init = null;
	walkAll(ast, (node) => {
		if (!t.isVariableDeclarator(node)) return;
		if (!t.isIdentifier(node.id) || node.id.name !== name) return;
		if (!node.init || !t.isArrayExpression(node.init)) return;
		if ((node.init.start ?? 0) > useStart) return;
		init = node.init;
	});
	return init ? dropHoles(init) : null;
}
function findObjectProperty(obj, name) {
	if (!t.isObjectExpression(obj)) return null;
	for (const prop of obj.properties) {
		if (!t.isObjectProperty(prop) || prop.computed) continue;
		if (t.isIdentifier(prop.key) && prop.key.name === name) return prop;
		if (t.isStringLiteral(prop.key) && prop.key.value === name) return prop;
	}
	return null;
}
function decodeMapPassthrough(element, callbackParam) {
	const meaningful = meaningfulChildren(element);
	if (meaningful.length !== 1) return null;
	const child = meaningful[0];
	if (!t.isJSXExpressionContainer(child)) return null;
	const expr = child.expression;
	if (t.isMemberExpression(expr)) {
		if (expr.computed) return null;
		if (!t.isIdentifier(expr.object) || !t.isIdentifier(expr.property)) return null;
		if (!callbackParam || !t.isIdentifier(callbackParam)) return null;
		if (callbackParam.name !== expr.object.name) return null;
		return expr.property.name;
	}
	if (t.isIdentifier(expr)) {
		const fieldName = expr.name;
		if (!callbackParam || !t.isObjectPattern(callbackParam)) return null;
		for (const prop of callbackParam.properties) {
			if (!t.isObjectProperty(prop) || prop.computed) continue;
			if (!t.isIdentifier(prop.key) || prop.key.name !== fieldName) continue;
			return t.isIdentifier(prop.value) && prop.value.name === fieldName ? fieldName : null;
		}
	}
	return null;
}
function collectArrayMapCandidates(ast, element) {
	const ctx = findEnclosingMapCallback(ast, element);
	if (!ctx) return [];
	const fieldName = decodeMapPassthrough(element, ctx.fn.params[0]);
	if (!fieldName) return [];
	const elements = resolveArrayLiteralElements(ast, ctx.arrayArg);
	if (!elements) return [];
	const out = [];
	for (const obj of elements) {
		const prop = findObjectProperty(obj, fieldName);
		if (!prop) continue;
		const v = prop.value;
		if (t.isStringLiteral(v)) out.push({
			current: v.value,
			splice: (s) => spliceRange(v, jsString(s))
		});
		else if (t.isNumericLiteral(v)) out.push({
			current: String(v.value),
			splice: (s) => spliceRange(v, jsString(s))
		});
	}
	return out;
}
function collectElementTextCandidates(ast, element) {
	const candidates = [];
	collectTextCandidates(element, candidates);
	if (candidates.length === 0) {
		const passthrough = propPassthroughName(element);
		const enclosing = passthrough ? findEnclosingComponent(ast, element) : null;
		if (passthrough === "children" && enclosing) candidates.push(...collectCallSiteCandidates(ast, enclosing.name));
		else if (passthrough && enclosing && componentDestructuresProp(enclosing.fn, passthrough)) candidates.push(...collectPropCallSiteCandidates(ast, enclosing.name, passthrough));
	}
	if (candidates.length === 0) candidates.push(...collectArrayMapCandidates(ast, element));
	return candidates;
}
function elementTextCandidateMatches(ast, element, prevText) {
	const norm = prevText.trim();
	return collectElementTextCandidates(ast, element).some((candidate) => candidate.current === norm);
}
function buildTextSplice(ast, element, value, prevText) {
	const candidates = collectElementTextCandidates(ast, element);
	if (candidates.length === 0) return { error: "element has no editable text" };
	if (candidates.length === 1) return candidates[0].splice(value);
	if (prevText === void 0) return { error: "element has multiple text candidates; missing prevText" };
	const norm = prevText.trim();
	const matches = candidates.filter((c) => c.current === norm);
	if (matches.length === 0) return { error: "no text candidate matches the current value" };
	if (matches.length > 1) return { error: "multiple text candidates share the same value; cannot disambiguate" };
	return matches[0].splice(value);
}
function planAssetImport(ast, assetPath) {
	const imports = findImports$1(ast);
	for (const imp of imports) if (imp.source === assetPath && imp.defaultIdent) return {
		identifier: imp.defaultIdent,
		importSplice: null
	};
	const identifier = safeAssetIdentifier(assetPath.slice(assetPath.lastIndexOf("/") + 1), collectTopLevelIdentifiers(ast));
	const importStmt = `import ${identifier} from '${assetPath.replace(/'/g, "\\'")}';\n`;
	const last = imports[imports.length - 1];
	const insertAt = last ? last.node.end ?? 0 : 0;
	return {
		identifier,
		importSplice: {
			from: insertAt,
			to: insertAt,
			text: (last ? "\n" : "") + importStmt
		}
	};
}
function planAssetAttr(ast, element, attr, assetPath) {
	if (!attr || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(attr)) return { error: "invalid attribute name" };
	if (!assetPath.startsWith("./assets/") && !assetPath.startsWith("@assets/")) return { error: "asset path must start with ./assets/ or @assets/" };
	const { identifier, importSplice } = planAssetImport(ast, assetPath);
	const opening = element.openingElement;
	const newAttr = `${attr}={${identifier}}`;
	const existing = findJsxAttr(opening, attr);
	return {
		importSplice,
		attrSplice: existing ? {
			from: existing.start ?? 0,
			to: existing.end ?? 0,
			text: newAttr
		} : {
			from: opening.name.end ?? 0,
			to: opening.name.end ?? 0,
			text: ` ${newAttr}`
		}
	};
}
function planReplacePlaceholder(ast, element, assetPath) {
	const opening = element.openingElement;
	if (!t.isJSXIdentifier(opening.name) || opening.name.name !== "ImagePlaceholder") return { error: "not a placeholder" };
	if (!assetPath.startsWith("./assets/") && !assetPath.startsWith("@assets/")) return { error: "asset path must start with ./assets/ or @assets/" };
	const hint = readJsxStringAttr(opening, "hint") ?? "";
	const width = readJsxNumberAttr(opening, "width");
	const height = readJsxNumberAttr(opening, "height");
	const { identifier, importSplice } = planAssetImport(ast, assetPath);
	const styleParts = [];
	if (width != null) styleParts.push(`width: ${width}`);
	else if (height != null) styleParts.push(`width: '100%'`);
	if (height != null) styleParts.push(`height: ${height}`);
	else if (width != null) styleParts.push(`height: '100%'`);
	styleParts.push(`objectFit: 'cover'`);
	styleParts.push(`objectPosition: '50% 50%'`);
	return {
		importSplice,
		elementSplice: spliceRange(element, `<img src={${identifier}} alt=${jsString(hint)} style={{ ${styleParts.join(", ")} }} />`)
	};
}
function isJsxChild(ast, element) {
	let found = false;
	walkJsx(ast, (n) => {
		if ((t.isJSXElement(n) || t.isJSXFragment(n)) && n.children.includes(element)) {
			found = true;
			return "stop";
		}
	});
	return found;
}
function planRemoveElement(ast, source, element) {
	if (!isJsxChild(ast, element)) return spliceRange(element, "null");
	const start = element.start ?? 0;
	const end = element.end ?? 0;
	const lineStart = source.lastIndexOf("\n", start - 1) + 1;
	const newline = source.indexOf("\n", end);
	const lineEnd = newline === -1 ? source.length : newline;
	if (source.slice(lineStart, start).trim() || source.slice(end, lineEnd).trim()) return {
		from: start,
		to: end,
		text: ""
	};
	return {
		from: lineStart,
		to: newline === -1 ? lineEnd : newline + 1,
		text: ""
	};
}
function applyEdit(source, line, column, ops) {
	const plan = planEdit(source, line, column, ops);
	if (!plan.ok) return plan;
	return plan.splices.length ? applySplices(source, plan.splices) : {
		ok: true,
		source
	};
}
function planEdit(source, line, column, ops, exactLocation = false) {
	if (ops.length === 0) return {
		ok: true,
		splices: []
	};
	const ast = parseSource(source);
	if (!ast) return {
		ok: false,
		status: 422,
		error: "could not parse source"
	};
	const element = exactLocation ? findJsxByStart(ast, line, column) : findElementForEdit(ast, line, column, ops);
	if (!element) return {
		ok: false,
		status: 422,
		error: "no JSX element at location"
	};
	if (ops.some((op) => op.kind === "remove-element")) return {
		ok: true,
		splices: [planRemoveElement(ast, source, element)]
	};
	const splices = [];
	const styleOps = ops.flatMap((op) => op.kind === "set-style" ? [{
		key: op.key,
		value: op.value
	}] : []);
	if (styleOps.length > 0) {
		const result = buildStyleSplice(source, element, styleOps);
		if (result && "error" in result) return {
			ok: false,
			status: 422,
			error: result.error
		};
		if (result) splices.push(result);
	}
	for (const op of ops) {
		if (op.kind !== "set-text-range-style") continue;
		const result = buildTextRangeStyleSplices(ast, source, element, op.start, op.end, {
			key: op.key,
			value: op.value
		}, op.prevText);
		if (result && "error" in result) return {
			ok: false,
			status: 422,
			error: result.error
		};
		if (result) splices.push(...result);
	}
	for (const op of ops) {
		if (op.kind !== "set-text") continue;
		if (op.prevText !== void 0 && (op.value.includes("\n") || op.prevText.includes("\n"))) {
			const richResult = buildTextContentSplices(element, op.value, op.prevText);
			if (!("error" in richResult)) {
				splices.push(...richResult);
				continue;
			}
		}
		const result = buildTextSplice(ast, element, op.value, op.prevText);
		if ("error" in result) {
			if (op.prevText === void 0) return {
				ok: false,
				status: 422,
				error: result.error
			};
			const richResult = buildTextContentSplices(element, op.value, op.prevText);
			if ("error" in richResult) return {
				ok: false,
				status: 422,
				error: result.error
			};
			splices.push(...richResult);
		} else splices.push(result);
	}
	const assetOps = ops.flatMap((op) => op.kind === "set-attr-asset" ? [op] : []);
	const placeholderOps = ops.flatMap((op) => op.kind === "replace-placeholder-with-image" ? [op] : []);
	if (assetOps.length > 0 || placeholderOps.length > 0) {
		const importSplices = [];
		for (const op of assetOps) {
			const plan = planAssetAttr(ast, element, op.attr, op.assetPath);
			if ("error" in plan) return {
				ok: false,
				status: 422,
				error: plan.error
			};
			splices.push(plan.attrSplice);
			if (plan.importSplice) importSplices.push(plan.importSplice);
		}
		for (const op of placeholderOps) {
			const plan = planReplacePlaceholder(ast, element, op.assetPath);
			if ("error" in plan) return {
				ok: false,
				status: 422,
				error: plan.error
			};
			splices.push(plan.elementSplice);
			if (plan.importSplice) importSplices.push(plan.importSplice);
		}
		if (importSplices.length > 0) {
			const from = importSplices[0].from;
			const to = importSplices[0].to;
			const text = importSplices.map((s) => s.text).join("");
			splices.push({
				from,
				to,
				text
			});
		}
	}
	return {
		ok: true,
		splices
	};
}
//#endregion
//#region src/editing/revert-asset.ts
function collectImgSrcUses(ast, identifier) {
	const uses = [];
	walkJsx(ast, (n) => {
		if (!t.isJSXElement(n)) return;
		const opening = n.openingElement;
		if (!t.isJSXIdentifier(opening.name) || opening.name.name !== "img") return;
		const src = findJsxAttr(opening, "src");
		if (!src?.value) return;
		if (!t.isJSXExpressionContainer(src.value)) return;
		const expr = src.value.expression;
		if (!t.isIdentifier(expr) || expr.name !== identifier) return;
		uses.push({
			element: n,
			identNode: expr
		});
	});
	return uses;
}
function readStyleNumericDim(opening, key) {
	const style = findJsxAttr(opening, "style");
	if (!style?.value) return null;
	if (!t.isJSXExpressionContainer(style.value)) return null;
	const obj = style.value.expression;
	if (!t.isObjectExpression(obj)) return null;
	for (const prop of obj.properties) {
		if (!t.isObjectProperty(prop)) continue;
		if (prop.computed) continue;
		const k = prop.key;
		if ((t.isIdentifier(k) ? k.name : t.isStringLiteral(k) ? k.value : null) !== key) continue;
		const v = prop.value;
		if (t.isNumericLiteral(v) && Number.isFinite(v.value)) return v.value;
		return null;
	}
	return null;
}
function buildPlaceholderReplacement(hint, width, height) {
	const parts = [`hint=${formatJsxAttrValue(hint)}`];
	if (width != null) parts.push(`width={${width}}`);
	if (height != null) parts.push(`height={${height}}`);
	return `<ImagePlaceholder ${parts.join(" ")} />`;
}
function planEnsureImagePlaceholderImport(ast) {
	const readKind = (n) => n.importKind === "type";
	const imports = findImports$1(ast);
	let valueImport = null;
	for (const imp of imports) {
		if (imp.source !== "@open-slide/core") continue;
		const declIsTypeOnly = readKind(imp.node);
		for (const spec of imp.node.specifiers) {
			if (!t.isImportSpecifier(spec)) continue;
			const imported = spec.imported;
			if ((t.isIdentifier(imported) ? imported.name : imported.value) !== "ImagePlaceholder") continue;
			if (!(readKind(spec) || declIsTypeOnly)) return null;
		}
		if (!declIsTypeOnly && !valueImport) valueImport = imp;
	}
	if (valueImport) {
		const node = valueImport.node;
		const lastSpec = node.specifiers[node.specifiers.length - 1];
		if (lastSpec && t.isImportSpecifier(lastSpec)) {
			const insertAt = lastSpec.end ?? 0;
			return {
				from: insertAt,
				to: insertAt,
				text: ", ImagePlaceholder"
			};
		}
		if (lastSpec && t.isImportDefaultSpecifier(lastSpec)) {
			const insertAt = lastSpec.end ?? 0;
			return {
				from: insertAt,
				to: insertAt,
				text: ", { ImagePlaceholder }"
			};
		}
		const insertAt = (node.source.start ?? 0) - 5;
		return {
			from: insertAt,
			to: insertAt,
			text: "{ ImagePlaceholder } "
		};
	}
	return {
		from: 0,
		to: 0,
		text: "import { ImagePlaceholder } from '@open-slide/core';\n"
	};
}
function findAssetUsages(source, assetPath) {
	const ast = parseSource(source);
	if (!ast) return 0;
	const target = findImports$1(ast).find((imp) => imp.source === assetPath && imp.defaultIdent);
	if (!target?.defaultIdent) return 0;
	return collectImgSrcUses(ast, target.defaultIdent).length;
}
function findReferencedAssets(source, assetPaths) {
	const referenced = /* @__PURE__ */ new Set();
	if (assetPaths.length === 0) return referenced;
	const ast = parseSource(source);
	if (!ast) return referenced;
	const wanted = new Set(assetPaths);
	const identToPath = /* @__PURE__ */ new Map();
	const importLocals = /* @__PURE__ */ new Set();
	for (const imp of findImports$1(ast)) {
		if (!imp.defaultIdent) continue;
		if (!wanted.has(imp.source)) continue;
		identToPath.set(imp.defaultIdent, imp.source);
		for (const spec of imp.node.specifiers) if (t.isImportDefaultSpecifier(spec) && spec.local.name === imp.defaultIdent) importLocals.add(spec.local);
	}
	if (identToPath.size === 0) return referenced;
	walkAll(ast, (n) => {
		if (!t.isIdentifier(n)) return;
		const p = identToPath.get(n.name);
		if (!p) return;
		if (importLocals.has(n)) return;
		referenced.add(p);
	});
	return referenced;
}
function applyRevertAsset(source, assetPath) {
	const ast = parseSource(source);
	if (!ast) return {
		ok: false,
		status: 422,
		error: "could not parse source"
	};
	const target = findImports$1(ast).find((imp) => imp.source === assetPath && imp.defaultIdent);
	if (!target?.defaultIdent) return {
		ok: true,
		source
	};
	const identifier = target.defaultIdent;
	const importLocal = (() => {
		for (const spec of target.node.specifiers) if (t.isImportDefaultSpecifier(spec) && spec.local.name === identifier) return spec.local;
		return null;
	})();
	const imgUses = collectImgSrcUses(ast, identifier);
	const allowed = new Set(imgUses.map((u) => u.identNode));
	if (importLocal) allowed.add(importLocal);
	let foreign = false;
	walkAll(ast, (n) => {
		if (!t.isIdentifier(n) || n.name !== identifier) return;
		if (!allowed.has(n)) foreign = true;
	});
	if (foreign) return {
		ok: false,
		status: 422,
		error: `cannot revert: '${identifier}' is referenced outside <img src={${identifier}}>`
	};
	const splices = [];
	for (const use of imgUses) {
		const opening = use.element.openingElement;
		const hint = readJsxStringAttr(opening, "alt") ?? "";
		const width = readStyleNumericDim(opening, "width");
		const height = readStyleNumericDim(opening, "height");
		splices.push(spliceRange(use.element, buildPlaceholderReplacement(hint, width, height)));
	}
	const importNode = target.node;
	const importFrom = importNode.start ?? 0;
	let importTo = importNode.end ?? 0;
	if (source[importTo] === "\n") importTo += 1;
	splices.push({
		from: importFrom,
		to: importTo,
		text: ""
	});
	const ensureSplice = planEnsureImagePlaceholderImport(ast);
	if (ensureSplice) splices.push(ensureSplice);
	return applySplices(source, splices);
}
//#endregion
//#region src/files/assets.ts
const GLOBAL_SCOPE = "@global";
const ASSET_FORBIDDEN_RE = /[\x00-\x1F\x7F/\\:*?"<>|]/;
const MIME_BY_EXT = {
	png: "image/png",
	jpg: "image/jpeg",
	jpeg: "image/jpeg",
	gif: "image/gif",
	svg: "image/svg+xml",
	webp: "image/webp",
	avif: "image/avif",
	ico: "image/x-icon",
	mp4: "video/mp4",
	webm: "video/webm",
	mov: "video/quicktime",
	woff: "font/woff",
	woff2: "font/woff2",
	ttf: "font/ttf",
	otf: "font/otf",
	json: "application/json",
	txt: "text/plain; charset=utf-8",
	md: "text/markdown; charset=utf-8"
};
function mimeForFilename(name) {
	const dot = name.lastIndexOf(".");
	if (dot < 0) return "application/octet-stream";
	const ext = name.slice(dot + 1).toLowerCase();
	return MIME_BY_EXT[ext] ?? "application/octet-stream";
}
function assetCreatedAt(birthtimeMs, mtimeMs) {
	return Number.isFinite(birthtimeMs) && birthtimeMs > 0 ? birthtimeMs : mtimeMs;
}
function validateAssetName(v) {
	if (typeof v !== "string") return null;
	const trimmed = v.trim();
	if (trimmed.length < 1 || trimmed.length > 120) return null;
	if (ASSET_FORBIDDEN_RE.test(trimmed)) return null;
	if (trimmed.startsWith(".") || trimmed.startsWith("~")) return null;
	if (trimmed === ".." || trimmed.split(/[/\\]/).includes("..")) return null;
	const dot = trimmed.lastIndexOf(".");
	if (dot <= 0 || dot === trimmed.length - 1) return null;
	return trimmed;
}
function resolveAssetsDir(slidesRoot, slideId) {
	if (!SLIDE_ID_RE.test(slideId)) return null;
	const slideDir = path.resolve(slidesRoot, slideId);
	if (!slideDir.startsWith(slidesRoot + path.sep)) return null;
	return path.join(slideDir, "assets");
}
function resolveScopedAssetsDir(slidesRoot, globalAssetsRoot, scope) {
	if (scope === "@global") return globalAssetsRoot;
	return resolveAssetsDir(slidesRoot, scope);
}
function resolveScopedAssetFile(slidesRoot, globalAssetsRoot, scope, filename) {
	const assetsDir = resolveScopedAssetsDir(slidesRoot, globalAssetsRoot, scope);
	if (!assetsDir) return null;
	if (!validateAssetName(filename)) return null;
	const file = path.resolve(assetsDir, filename);
	if (!file.startsWith(assetsDir + path.sep)) return null;
	return file;
}
//#endregion
//#region src/vite/routes/assets.ts
function registerAssetRoutes(server, ctx) {
	server.middlewares.use("/__assets", async (req, res, next) => {
		const url = new URL(req.url ?? "/", "http://local");
		const method = req.method ?? "GET";
		try {
			const listMatch = url.pathname.match(/^\/([^/]+)\/?$/);
			const fileMatch = url.pathname.match(/^\/([^/]+)\/([^/]+)$/);
			const usagesMatch = url.pathname.match(/^\/([^/]+)\/([^/]+)\/usages$/);
			if (usagesMatch && method === "GET") {
				const scope = usagesMatch[1];
				const filename = decodeURIComponent(usagesMatch[2]);
				if (!validateAssetName(filename)) return json(res, 400, { error: "invalid path" });
				const isGlobal = scope === GLOBAL_SCOPE;
				const assetPath = isGlobal ? `@assets/${filename}` : `./assets/${filename}`;
				let slideIds;
				if (isGlobal) try {
					slideIds = (await fs.readdir(ctx.slidesRoot, { withFileTypes: true })).filter((e) => e.isDirectory() && SLIDE_ID_RE.test(e.name)).map((e) => e.name);
				} catch {
					slideIds = [];
				}
				else {
					if (!SLIDE_ID_RE.test(scope)) return json(res, 400, { error: "invalid slideId" });
					slideIds = [scope];
				}
				const usages = [];
				let totalCount = 0;
				for (const sid of slideIds) {
					const entry = resolveSlideEntry(ctx.slidesRoot, sid);
					if (!entry) continue;
					let source;
					try {
						source = await fs.readFile(entry, "utf8");
					} catch {
						continue;
					}
					const count = findAssetUsages(source, assetPath);
					if (count > 0) {
						usages.push({
							slideId: sid,
							count
						});
						totalCount += count;
					}
				}
				return json(res, 200, {
					usages,
					totalCount
				});
			}
			if (listMatch && method === "GET") {
				const slideId = listMatch[1];
				const scopedDir = resolveScopedAssetsDir(ctx.slidesRoot, ctx.globalAssetsRoot, slideId);
				if (!scopedDir) return json(res, 400, { error: "invalid slideId" });
				let entries;
				try {
					entries = await fs.readdir(scopedDir);
				} catch (err) {
					if (err.code === "ENOENT") return json(res, 200, { assets: [] });
					throw err;
				}
				const assets = [];
				for (const name of entries) {
					if (!validateAssetName(name)) continue;
					const stat = await fs.stat(path.join(scopedDir, name));
					if (!stat.isFile()) continue;
					assets.push({
						name,
						size: stat.size,
						createdAt: assetCreatedAt(stat.birthtimeMs, stat.mtimeMs),
						mtime: stat.mtimeMs,
						mime: mimeForFilename(name),
						url: `/__assets/${slideId}/${encodeURIComponent(name)}`,
						unused: true
					});
				}
				assets.sort((a, b) => a.name.localeCompare(b.name));
				if (assets.length > 0) {
					const isGlobal = slideId === GLOBAL_SCOPE;
					let scanIds;
					if (isGlobal) try {
						scanIds = (await fs.readdir(ctx.slidesRoot, { withFileTypes: true })).filter((e) => e.isDirectory() && SLIDE_ID_RE.test(e.name)).map((e) => e.name);
					} catch {
						scanIds = [];
					}
					else scanIds = SLIDE_ID_RE.test(slideId) ? [slideId] : [];
					const paths = assets.map((a) => isGlobal ? `@assets/${a.name}` : `./assets/${a.name}`);
					const pathToAsset = new Map(paths.map((p, i) => [p, assets[i]]));
					for (const sid of scanIds) {
						const entry = resolveSlideEntry(ctx.slidesRoot, sid);
						if (!entry) continue;
						let source;
						try {
							source = await fs.readFile(entry, "utf8");
						} catch {
							continue;
						}
						for (const p of findReferencedAssets(source, paths)) {
							const a = pathToAsset.get(p);
							if (a) a.unused = false;
						}
					}
				}
				return json(res, 200, { assets });
			}
			if (fileMatch) {
				const slideId = fileMatch[1];
				const filename = decodeURIComponent(fileMatch[2]);
				const file = resolveScopedAssetFile(ctx.slidesRoot, ctx.globalAssetsRoot, slideId, filename);
				if (!file) return json(res, 400, { error: "invalid path" });
				if (method === "GET") try {
					const buf = await fs.readFile(file);
					res.statusCode = 200;
					res.setHeader("content-type", mimeForFilename(filename));
					res.setHeader("cache-control", "no-store");
					res.end(buf);
					return;
				} catch (err) {
					if (err.code === "ENOENT") return json(res, 404, { error: "asset not found" });
					throw err;
				}
				if (method === "POST") {
					const requestCheck = validateMutationRequest(req);
					if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
					const overwrite = url.searchParams.get("overwrite") === "1";
					const lenHeader = req.headers["content-length"];
					const len = typeof lenHeader === "string" ? Number(lenHeader) : NaN;
					if (Number.isFinite(len) && len > 26214400) return json(res, 413, { error: "file too large" });
					if (!overwrite) try {
						await fs.access(file);
						return json(res, 409, { error: "asset exists" });
					} catch {}
					const scopedDir = resolveScopedAssetsDir(ctx.slidesRoot, ctx.globalAssetsRoot, slideId);
					if (!scopedDir) return json(res, 400, { error: "invalid slideId" });
					await fs.mkdir(scopedDir, { recursive: true });
					const chunks = [];
					let total = 0;
					let oversized = false;
					await new Promise((resolve, reject) => {
						req.on("data", (c) => {
							total += c.length;
							if (total > 26214400) {
								oversized = true;
								req.destroy();
								return;
							}
							chunks.push(c);
						});
						req.on("end", () => resolve());
						req.on("error", reject);
					});
					if (oversized) return json(res, 413, { error: "file too large" });
					await fs.writeFile(file, Buffer.concat(chunks));
					const stat = await fs.stat(file);
					return json(res, 200, {
						ok: true,
						name: filename,
						size: stat.size,
						createdAt: assetCreatedAt(stat.birthtimeMs, stat.mtimeMs),
						mtime: stat.mtimeMs,
						mime: mimeForFilename(filename),
						url: `/__assets/${slideId}/${encodeURIComponent(filename)}`
					});
				}
				if (method === "PATCH") {
					const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
					if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
					const target = validateAssetName((await readBody(req)).name);
					if (!target) return json(res, 400, { error: "invalid name" });
					if (target === filename) return json(res, 200, {
						ok: true,
						name: filename
					});
					const dest = resolveScopedAssetFile(ctx.slidesRoot, ctx.globalAssetsRoot, slideId, target);
					if (!dest) return json(res, 400, { error: "invalid name" });
					try {
						await fs.access(dest);
						return json(res, 409, { error: "target exists" });
					} catch {}
					try {
						await fs.rename(file, dest);
					} catch (err) {
						if (err.code === "ENOENT") return json(res, 404, { error: "asset not found" });
						throw err;
					}
					return json(res, 200, {
						ok: true,
						name: target
					});
				}
				if (method === "DELETE") {
					const requestCheck = validateMutationRequest(req);
					if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
					try {
						await fs.unlink(file);
					} catch (err) {
						if (err.code === "ENOENT") return json(res, 404, { error: "asset not found" });
						throw err;
					}
					return json(res, 200, { ok: true });
				}
			}
			return next();
		} catch (err) {
			json(res, 500, { error: String(err.message ?? err) });
		}
	});
}
//#endregion
//#region src/editing/comments.ts
const MARKER_RE = /\{\/\*\s*@slide-comment\s+id="(c-[a-f0-9]+)"\s+ts="([^"]+)"\s+text="([A-Za-z0-9_-]+={0,2})"\s*\*\/\}/;
function b64urlEncode(s) {
	return Buffer.from(s, "utf8").toString("base64").replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}
function b64urlDecode(s) {
	const pad = s.length % 4 === 0 ? "" : "=".repeat(4 - s.length % 4);
	return Buffer.from(s.replace(/-/g, "+").replace(/_/g, "/") + pad, "base64").toString("utf8");
}
function isFiniteNumber(value) {
	return typeof value === "number" && Number.isFinite(value);
}
function parseCommentRect(value) {
	if (!value || typeof value !== "object") return void 0;
	const { x, y, w, h } = value;
	if (!isFiniteNumber(x) || !isFiniteNumber(y) || !isFiniteNumber(w) || !isFiniteNumber(h)) return void 0;
	if (w <= 0 || h <= 0) return void 0;
	return {
		x: Math.round(x),
		y: Math.round(y),
		w: Math.round(w),
		h: Math.round(h)
	};
}
function parseCommentPage(value) {
	return isFiniteNumber(value) && value >= 0 ? Math.floor(value) : void 0;
}
function parseMarkers(source) {
	const comments = [];
	const lines = source.split("\n");
	for (let i = 0; i < lines.length; i++) {
		const m = lines[i].match(MARKER_RE);
		if (!m) continue;
		const [, id, ts, textB64] = m;
		try {
			const payload = JSON.parse(b64urlDecode(textB64));
			comments.push({
				id,
				line: i + 1,
				ts,
				note: payload.note,
				hint: payload.hint,
				rect: parseCommentRect(payload.rect),
				page: parseCommentPage(payload.page)
			});
		} catch {}
	}
	return comments;
}
function markerColumn(source, line) {
	const index = (source.split("\n")[line - 1] ?? "").search(/\{\/\*\s*@slide-comment/);
	return index === -1 ? 0 : index;
}
function resolveTargets(source, comments) {
	const ast = parseSource(source);
	return comments.map((comment) => {
		if (!ast) return {
			...comment,
			target: null
		};
		const column = markerColumn(source, comment.line);
		const start = findJsxAncestors(ast, comment.line, column).find((node) => t.isJSXElement(node))?.loc?.start;
		return {
			...comment,
			target: start ? {
				line: start.line,
				column: start.column
			} : null
		};
	});
}
function newCommentId() {
	return shortId("c");
}
function markerDeleteRegex(id) {
	return new RegExp(`\\{\\/\\*\\s*@slide-comment\\s+id="${id}"\\s+ts="[^"]+"\\s+text="[A-Za-z0-9_\\-]+={0,2}"\\s*\\*\\/\\}`);
}
function lineToOffset(source, line) {
	let off = 0;
	for (let l = 1; l < line; l++) {
		const nl = source.indexOf("\n", off);
		if (nl === -1) return source.length;
		off = nl + 1;
	}
	return off;
}
function lineIndent(source, lineNumber) {
	const start = lineToOffset(source, lineNumber);
	return source.slice(start, start + 200).match(/^[ \t]*/)?.[0] ?? "";
}
function planInsertion(source, target) {
	if (t.isJSXElement(target) && target.openingElement.selfClosing) return null;
	const offset = (t.isJSXFragment(target) ? target.openingFragment : target.openingElement).end ?? 0;
	return {
		offset,
		indent: `${lineIndent(source, target.loc?.start.line ?? 1)}  `,
		breakAfter: !/^[ \t]*\r?\n/.test(source.slice(offset))
	};
}
function buildMarker(plan, id, ts, encodedText) {
	const marker = `\n${plan.indent}{/* @slide-comment id="${id}" ts="${ts}" text="${encodedText}" */}`;
	return plan.breakAfter ? `${marker}\n${plan.indent}` : marker;
}
function updateMarkerNote(source, id, note) {
	const re = new RegExp(`(\\{\\/\\*\\s*@slide-comment\\s+id="${id}"\\s+ts="[^"]+"\\s+text=")([A-Za-z0-9_\\-]+={0,2})("\\s*\\*\\/\\})`);
	const m = source.match(re);
	if (!m) return null;
	let payload;
	try {
		payload = JSON.parse(b64urlDecode(m[2]));
	} catch {
		return null;
	}
	const encoded = b64urlEncode(JSON.stringify({
		...payload,
		note
	}));
	return source.replace(re, `$1${encoded}$3`);
}
function removeMarker(source, id) {
	const lines = source.split("\n");
	const idRe = markerDeleteRegex(id);
	const hit = lines.findIndex((line) => idRe.test(line));
	if (hit === -1) return null;
	const stripped = lines[hit].replace(idRe, "");
	if (stripped.trim() === "") lines.splice(hit, 1);
	else lines[hit] = stripped;
	return lines.join("\n");
}
function findInsertion(source, line, column) {
	const ast = parseSource(source);
	if (!ast) return null;
	const ancestors = findJsxAncestors(ast, line, column ?? 0);
	for (const node of ancestors) {
		const plan = planInsertion(source, node);
		if (plan) return plan;
	}
	return null;
}
function offsetToLine(source, offset) {
	return source.slice(0, offset).split("\n").length;
}
//#endregion
//#region src/vite/routes/comments.ts
function registerCommentRoutes(server, ctx) {
	server.middlewares.use("/__comments", async (req, res, next) => {
		const url = new URL(req.url ?? "/", "http://local");
		const method = req.method ?? "GET";
		try {
			if (method === "GET" && url.pathname === "/") {
				const slideId = url.searchParams.get("slideId") ?? "";
				const file = resolveSlideEntryPath(ctx, slideId);
				if (!file) return json(res, 400, { error: "invalid slideId" });
				const source = await readSlideSource(file);
				if (source === null) return json(res, 404, { error: "slide not found" });
				return json(res, 200, { comments: resolveTargets(source, parseMarkers(source)) });
			}
			if (method === "POST" && url.pathname === "/add") {
				const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const body = await readBody(req);
				const slideId = body.slideId ?? "";
				const file = resolveSlideEntryPath(ctx, slideId);
				if (!file) return json(res, 400, { error: "invalid slideId" });
				if (!body.line || body.line < 1) return json(res, 400, { error: "invalid line" });
				if (!body.text || typeof body.text !== "string") return json(res, 400, { error: "missing text" });
				const source = await readSlideSource(file);
				if (source === null) return json(res, 404, { error: "slide not found" });
				const plan = findInsertion(source, body.line, body.column);
				if (!plan) return json(res, 422, { error: `could not find a JSX container around line ${body.line}. Try clicking a different element.` });
				const id = newCommentId();
				const ts = (/* @__PURE__ */ new Date()).toISOString();
				const payload = {
					note: body.text,
					hint: body.hint,
					rect: parseCommentRect(body.rect),
					page: parseCommentPage(body.page)
				};
				const marker = buildMarker(plan, id, ts, b64urlEncode(JSON.stringify(payload)));
				const next = source.slice(0, plan.offset) + marker + source.slice(plan.offset);
				await fs.writeFile(file, next, "utf8");
				const markerLine = offsetToLine(next, plan.offset + 1);
				return json(res, 200, {
					id,
					line: markerLine
				});
			}
			if (method === "PUT" && url.pathname.startsWith("/")) {
				const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const id = url.pathname.slice(1);
				if (!/^c-[a-f0-9]+$/.test(id)) return json(res, 400, { error: "invalid id" });
				const body = await readBody(req);
				const file = resolveSlideEntryPath(ctx, body.slideId ?? "");
				if (!file) return json(res, 400, { error: "invalid slideId" });
				if (!body.text || typeof body.text !== "string") return json(res, 400, { error: "missing text" });
				const source = await readSlideSource(file);
				if (source === null) return json(res, 404, { error: "slide not found" });
				const next = updateMarkerNote(source, id, body.text);
				if (next === null) return json(res, 404, { error: "marker not found" });
				await fs.writeFile(file, next, "utf8");
				return json(res, 200, { ok: true });
			}
			if (method === "DELETE" && url.pathname.startsWith("/")) {
				const requestCheck = validateMutationRequest(req);
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const id = url.pathname.slice(1);
				if (!/^c-[a-f0-9]+$/.test(id)) return json(res, 400, { error: "invalid id" });
				const slideId = url.searchParams.get("slideId") ?? "";
				const file = resolveSlideEntryPath(ctx, slideId);
				if (!file) return json(res, 400, { error: "invalid slideId" });
				const source = await readSlideSource(file);
				if (source === null) return json(res, 404, { error: "slide not found" });
				const next = removeMarker(source, id);
				if (next === null) return json(res, 404, { error: "marker not found" });
				await fs.writeFile(file, next, "utf8");
				return json(res, 200, { ok: true });
			}
			next();
		} catch (err) {
			json(res, 500, { error: String(err.message ?? err) });
		}
	});
}
//#endregion
//#region src/editing/batch-edit.ts
function rebaseOffset(offset, splices, target) {
	let shift = 0;
	for (const splice of splices) {
		if (offset < splice.from) break;
		if (offset >= splice.to) shift += splice.text.length - (splice.to - splice.from);
		else if (offset === splice.from && offset === target) return offset + shift;
		else return null;
	}
	return offset + shift;
}
function applyEditBatch(source, edits) {
	const ast = parseSource(source);
	const targets = /* @__PURE__ */ new Map();
	const textTargets = /* @__PURE__ */ new Map();
	const tracked = edits.map((edit, index) => {
		if (!edit || !Number.isInteger(edit.line) || (edit.line ?? 0) < 1 || !Number.isInteger(edit.column ?? 0) || (edit.column ?? 0) < 0 || !Array.isArray(edit.ops) || edit.dependsOn !== void 0 && (!Number.isInteger(edit.dependsOn) || edit.dependsOn < 0 || edit.dependsOn >= index)) return {
			offset: null,
			ops: [],
			error: "invalid edit"
		};
		if (!edit.ops.length) return {
			offset: null,
			ops: [],
			dependsOn: edit.dependsOn
		};
		if (!ast) return {
			offset: null,
			ops: edit.ops,
			error: "could not parse source"
		};
		const location = `${edit.line}:${edit.column ?? 0}:`;
		const textOp = edit.ops.find((op) => "prevText" in op && op.prevText !== void 0);
		const prevText = textOp && "prevText" in textOp ? textOp.prevText : void 0;
		const offset = (edit.dependsOn === void 0 ? void 0 : targets.get(edit.dependsOn)) ?? (prevText === void 0 ? void 0 : textTargets.get(`${location}${prevText}`)) ?? findElementForEdit(ast, edit.line ?? 0, edit.column ?? 0, edit.ops)?.start ?? null;
		if (offset !== null) {
			targets.set(index, offset);
			for (const op of edit.ops) if (op.kind === "set-text") textTargets.set(`${location}${op.value}`, offset);
		}
		return {
			offset,
			ops: edit.ops,
			dependsOn: edit.dependsOn,
			...offset === null ? { error: "no JSX element at location" } : {}
		};
	});
	let next = source;
	const results = [];
	for (const edit of tracked) {
		if (edit.dependsOn !== void 0 && !results[edit.dependsOn]?.ok) {
			results.push({
				ok: false,
				error: "an earlier edit for this text failed"
			});
			continue;
		}
		if (edit.error) {
			results.push({
				ok: false,
				error: edit.error
			});
			continue;
		}
		if (!edit.ops.length) {
			results.push({ ok: true });
			continue;
		}
		if (edit.offset === null) {
			results.push({
				ok: false,
				error: "target was removed by an earlier edit"
			});
			continue;
		}
		const before = next.slice(0, edit.offset);
		const line = before.split("\n").length;
		const column = edit.offset - before.lastIndexOf("\n") - 1;
		const plan = planEdit(next, line, column, edit.ops, true);
		if (!plan.ok) {
			results.push({
				ok: false,
				error: plan.error
			});
			continue;
		}
		const result = plan.splices.length ? applySplices(next, plan.splices) : {
			ok: true,
			source: next
		};
		if (!result.ok) {
			results.push({
				ok: false,
				error: result.error
			});
			continue;
		}
		const target = edit.offset;
		const splices = [...plan.splices].sort((a, b) => a.from - b.from || a.to - b.to);
		for (const pending of tracked) if (pending.offset !== null) pending.offset = rebaseOffset(pending.offset, splices, target);
		next = result.source;
		results.push({ ok: true });
	}
	return {
		source: next,
		results
	};
}
//#endregion
//#region src/vite/routes/edit.ts
function registerEditRoutes(server, ctx) {
	server.middlewares.use("/__edit", async (req, res, next) => {
		const url = new URL(req.url ?? "/", "http://local");
		if ((req.method ?? "GET") !== "POST") return next();
		const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
		if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
		try {
			if (url.pathname === "/") {
				const body = await readBody(req);
				const slideId = body.slideId ?? "";
				const file = resolveSlideEntryPath(ctx, slideId);
				if (!file) return json(res, 400, { error: "invalid slideId" });
				if (!body.line || body.line < 1) return json(res, 400, { error: "invalid line" });
				if (!Array.isArray(body.ops)) return json(res, 400, { error: "missing ops" });
				const source = await readSlideSource(file);
				if (source === null) return json(res, 404, { error: "slide not found" });
				const result = applyEdit(source, body.line, body.column ?? 0, body.ops);
				if (!result.ok) return json(res, result.status, { error: result.error });
				const changed = result.source !== source;
				if (changed) await fs.writeFile(file, result.source, "utf8");
				return json(res, 200, {
					ok: true,
					changed
				});
			}
			if (url.pathname === "/revert-asset") {
				const body = await readBody(req);
				const slideId = body.slideId ?? "";
				const assetPath = body.assetPath;
				const file = resolveSlideEntryPath(ctx, slideId);
				if (!file) return json(res, 400, { error: "invalid slideId" });
				if (typeof assetPath !== "string" || !assetPath) return json(res, 400, { error: "missing assetPath" });
				if (!assetPath.startsWith("./assets/") && !assetPath.startsWith("@assets/")) return json(res, 400, { error: "asset path must start with ./assets/ or @assets/" });
				const source = await readSlideSource(file);
				if (source === null) return json(res, 404, { error: "slide not found" });
				const result = applyRevertAsset(source, assetPath);
				if (!result.ok) return json(res, result.status, { error: result.error });
				const changed = result.source !== source;
				if (changed) await fs.writeFile(file, result.source, "utf8");
				return json(res, 200, {
					ok: true,
					changed
				});
			}
			if (url.pathname === "/batch") {
				const body = await readBody(req);
				const slideId = body.slideId ?? "";
				const file = resolveSlideEntryPath(ctx, slideId);
				if (!file) return json(res, 400, { error: "invalid slideId" });
				if (!Array.isArray(body.edits)) return json(res, 400, { error: "missing edits" });
				const source = await readSlideSource(file);
				if (source === null) return json(res, 404, { error: "slide not found" });
				const { source: updated, results } = applyEditBatch(source, body.edits);
				const changed = updated !== source;
				if (changed) await fs.writeFile(file, updated, "utf8");
				return json(res, 200, {
					ok: true,
					changed,
					results
				});
			}
			return next();
		} catch (err) {
			json(res, 500, { error: String(err.message ?? err) });
		}
	});
}
//#endregion
//#region src/vite/routes/folders.ts
function registerFolderRoutes(server, ctx) {
	server.middlewares.use("/__folders", async (req, res, next) => {
		const url = new URL(req.url ?? "/", "http://local");
		const method = req.method ?? "GET";
		try {
			if (method === "GET" && url.pathname === "/") {
				const manifest = await readManifest(ctx.manifestPath);
				return json(res, 200, manifest);
			}
			if (method === "POST" && url.pathname === "/") {
				const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const body = await readBody(req);
				const name = validateName(body.name);
				if (!name) return json(res, 400, { error: "invalid name" });
				const icon = validateIcon(body.icon);
				if (!icon) return json(res, 400, { error: "invalid icon" });
				const manifest = await readManifest(ctx.manifestPath);
				const folder = {
					id: newFolderId(),
					name,
					icon
				};
				manifest.folders.push(folder);
				await writeManifest(ctx.manifestPath, manifest);
				return json(res, 200, folder);
			}
			if (method === "PUT" && url.pathname === "/assign") {
				const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const body = await readBody(req);
				if (typeof body.slideId !== "string" || !SLIDE_ID_RE.test(body.slideId)) return json(res, 400, { error: "invalid slideId" });
				const slideId = body.slideId;
				let folderId;
				if (body.folderId === null) folderId = null;
				else if (typeof body.folderId === "string" && FOLDER_ID_RE.test(body.folderId)) folderId = body.folderId;
				else return json(res, 400, { error: "invalid folderId" });
				const manifest = await readManifest(ctx.manifestPath);
				if (folderId && !manifest.folders.some((f) => f.id === folderId)) return json(res, 404, { error: "folder not found" });
				if (folderId === null) delete manifest.assignments[slideId];
				else manifest.assignments[slideId] = folderId;
				await writeManifest(ctx.manifestPath, manifest);
				return json(res, 200, { ok: true });
			}
			if (method === "PUT" && url.pathname === "/reorder") {
				const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const body = await readBody(req);
				const manifest = await readManifest(ctx.manifestPath);
				const ids = validateReorder(body.ids, manifest.folders);
				if (!ids) return json(res, 400, { error: "invalid ids" });
				const byId = new Map(manifest.folders.map((f) => [f.id, f]));
				manifest.folders = ids.map((id) => byId.get(id));
				await writeManifest(ctx.manifestPath, manifest);
				return json(res, 200, { ok: true });
			}
			const idMatch = url.pathname.match(/^\/([^/]+)$/);
			if (idMatch) {
				const id = idMatch[1];
				if (!FOLDER_ID_RE.test(id)) return json(res, 400, { error: "invalid id" });
				if (method === "PATCH") {
					const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
					if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
					const body = await readBody(req);
					const manifest = await readManifest(ctx.manifestPath);
					const folder = manifest.folders.find((f) => f.id === id);
					if (!folder) return json(res, 404, { error: "folder not found" });
					if (body.name !== void 0) {
						const name = validateName(body.name);
						if (!name) return json(res, 400, { error: "invalid name" });
						folder.name = name;
					}
					if (body.icon !== void 0) {
						const icon = validateIcon(body.icon);
						if (!icon) return json(res, 400, { error: "invalid icon" });
						folder.icon = icon;
					}
					await writeManifest(ctx.manifestPath, manifest);
					return json(res, 200, folder);
				}
				if (method === "DELETE") {
					const requestCheck = validateMutationRequest(req);
					if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
					const manifest = await readManifest(ctx.manifestPath);
					const before = manifest.folders.length;
					manifest.folders = manifest.folders.filter((f) => f.id !== id);
					if (manifest.folders.length === before) return json(res, 404, { error: "folder not found" });
					for (const [slideId, folderId] of Object.entries(manifest.assignments)) if (folderId === id) delete manifest.assignments[slideId];
					await writeManifest(ctx.manifestPath, manifest);
					return json(res, 200, { ok: true });
				}
			}
			next();
		} catch (err) {
			json(res, 500, { error: String(err.message ?? err) });
		}
	});
}
//#endregion
//#region src/vite/routes/gfonts.ts
const CATALOG_URL = "https://fonts.google.com/metadata/fonts";
const CATALOG_TTL = 36e5;
const LEGACY_UA = "Mozilla/5.0";
const FONT_EXTS = /* @__PURE__ */ new Set([
	"ttf",
	"otf",
	"woff",
	"woff2"
]);
let catalogCache = null;
let catalogInflight = null;
async function loadCatalog() {
	if (catalogCache && Date.now() - catalogCache.at < CATALOG_TTL) return catalogCache.entries;
	if (catalogInflight) return catalogInflight;
	catalogInflight = (async () => {
		const res = await fetch(CATALOG_URL);
		if (!res.ok) throw new Error(`metadata ${res.status}`);
		const text = await res.text();
		const start = text.indexOf("{");
		const entries = (JSON.parse(start > 0 ? text.slice(start) : text).familyMetadataList ?? []).map((f) => ({
			family: f.family,
			category: f.category ?? "",
			variants: Object.keys(f.fonts ?? {}),
			popularity: typeof f.popularity === "number" ? f.popularity : Number.MAX_SAFE_INTEGER
		}));
		catalogCache = {
			at: Date.now(),
			entries
		};
		return entries;
	})();
	try {
		return await catalogInflight;
	} finally {
		catalogInflight = null;
	}
}
function cssFamilyParam(family) {
	return encodeURIComponent(family).replace(/%20/g, "+");
}
async function resolveFontFile(family, variant) {
	const italic = /i(talic)?$/.test(variant);
	const weight = variant.replace(/i(talic)?$/, "") || "400";
	const style = italic ? `${weight}italic` : weight;
	const cssUrl = `https://fonts.googleapis.com/css?family=${cssFamilyParam(family)}:${style}`;
	const css = await fetch(cssUrl, { headers: { "user-agent": LEGACY_UA } });
	if (!css.ok) return null;
	const match = (await css.text()).match(/url\((https:\/\/[^)]+)\)/);
	if (!match) return null;
	let parsed;
	try {
		parsed = new URL(match[1]);
	} catch {
		return null;
	}
	if (!parsed.hostname.toLowerCase().endsWith("gstatic.com")) return null;
	const rawExt = parsed.pathname.split(".").pop()?.toLowerCase() ?? "";
	const ext = FONT_EXTS.has(rawExt) ? rawExt : "ttf";
	return {
		url: parsed.toString(),
		ext
	};
}
function registerGfontsRoutes(server) {
	server.middlewares.use("/__gfonts", async (req, res, next) => {
		const reqUrl = new URL(req.url ?? "/", "http://local");
		if ((req.method ?? "GET") !== "GET") return next();
		try {
			if (reqUrl.pathname === "/search") {
				const q = (reqUrl.searchParams.get("q") ?? "").trim().toLowerCase();
				const limit = Number(reqUrl.searchParams.get("limit")) || 30;
				let entries = await loadCatalog();
				if (q) entries = entries.filter((e) => e.family.toLowerCase().includes(q));
				const items = entries.slice().sort((a, b) => a.popularity - b.popularity).slice(0, limit).map((e) => ({
					family: e.family,
					category: e.category,
					variants: e.variants
				}));
				return json(res, 200, items);
			}
			if (reqUrl.pathname === "/download") {
				const family = reqUrl.searchParams.get("family");
				const variant = reqUrl.searchParams.get("variant") || "400";
				if (!family) return json(res, 400, { error: "missing family" });
				const resolved = await resolveFontFile(family, variant);
				if (!resolved) return json(res, 404, { error: "font not found" });
				const upstream = await fetch(resolved.url);
				if (!upstream.ok) return json(res, 502, { error: `gstatic ${upstream.status}` });
				res.statusCode = 200;
				res.setHeader("content-type", upstream.headers.get("content-type") ?? "font/ttf");
				res.setHeader("x-font-ext", resolved.ext);
				res.setHeader("cache-control", "no-store");
				res.end(Buffer.from(await upstream.arrayBuffer()));
				return;
			}
			return next();
		} catch (err) {
			json(res, 502, { error: String(err.message ?? err) });
		}
	});
}
//#endregion
//#region src/vite/file-lock.ts
const tails = /* @__PURE__ */ new Map();
function withFileLock(file, task) {
	const result = (tails.get(file) ?? Promise.resolve()).then(task);
	const tail = result.catch(() => {});
	tails.set(file, tail);
	tail.then(() => {
		if (tails.get(file) === tail) tails.delete(file);
	});
	return result;
}
//#endregion
//#region src/vite/routes/slides.ts
function editSlideSource(entry, edit) {
	return withFileLock(entry, async () => {
		let source;
		try {
			source = await fs.readFile(entry, "utf8");
		} catch {
			return {
				ok: false,
				status: 404,
				error: "slide not found"
			};
		}
		const result = edit(source);
		if (result.ok && result.source !== source) await fs.writeFile(entry, result.source, "utf8");
		return result;
	});
}
function registerSlideRoutes(server, ctx) {
	server.middlewares.use("/__slides", async (req, res, next) => {
		const url = new URL(req.url ?? "/", "http://local");
		const method = req.method ?? "GET";
		try {
			if (url.pathname === "/" && method === "POST") {
				const requestCheck = validateMutationRequest(req);
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const created = await createBlankSlideDir(ctx.slidesRoot);
				if (!created.ok) return json(res, created.status, { error: created.error });
				recordWrite(created.file);
				invalidateSlidesModule(server);
				return json(res, 200, {
					ok: true,
					slideId: created.slideId
				});
			}
			const reorderMatch = url.pathname.match(/^\/([^/]+)\/reorder$/);
			if (reorderMatch && method === "PUT") {
				const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const slideId = reorderMatch[1];
				if (!SLIDE_ID_RE.test(slideId)) return json(res, 400, { error: "invalid slideId" });
				const body = await readBody(req);
				if (!Array.isArray(body.order)) return json(res, 400, { error: "invalid order" });
				const order = [];
				for (const v of body.order) {
					if (!Number.isInteger(v)) return json(res, 400, { error: "invalid order" });
					order.push(v);
				}
				const entry = resolveSlideEntry(ctx.slidesRoot, slideId);
				if (!entry) return json(res, 400, { error: "invalid slideId" });
				const result = await editSlideSource(entry, (source) => {
					const reordered = reorderDefaultExportPagesInSource(source, order);
					if (reordered === null) return {
						ok: false,
						status: 422,
						error: "could not reorder pages — order must be a permutation of the existing array"
					};
					const withNotes = reorderNotesArrayInSource(reordered, order);
					if (withNotes === null) return {
						ok: false,
						status: 422,
						error: "could not reorder pages — `notes` export has an unexpected shape"
					};
					return {
						ok: true,
						source: withNotes
					};
				});
				if (!result.ok) return json(res, result.status, { error: result.error });
				return json(res, 200, {
					ok: true,
					slideId,
					order,
					layout: pageLayoutOfSource(result.source)
				});
			}
			const pageOpMatch = url.pathname.match(/^\/([^/]+)\/pages\/(\d+)(?:\/([a-z]+))?$/);
			if (pageOpMatch) {
				const slideId = pageOpMatch[1];
				const pageIndex = Number.parseInt(pageOpMatch[2], 10);
				const op = pageOpMatch[3];
				if (!SLIDE_ID_RE.test(slideId)) return json(res, 400, { error: "invalid slideId" });
				if (!Number.isInteger(pageIndex) || pageIndex < 0) return json(res, 400, { error: "invalid page index" });
				const isDelete = method === "DELETE" && !op;
				if (!isDelete && !(method === "POST" && op === "duplicate")) return next();
				const requestCheck = validateMutationRequest(req);
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const entry = resolveSlideEntry(ctx.slidesRoot, slideId);
				if (!entry) return json(res, 400, { error: "invalid slideId" });
				const result = await editSlideSource(entry, (source) => {
					const updated = isDelete ? removePageFromDefaultExportInSource(source, pageIndex) : duplicatePageInDefaultExportInSource(source, pageIndex);
					if (updated === null) return {
						ok: false,
						status: 422,
						error: isDelete ? "could not delete page — index out of range or default export is not an array" : "could not duplicate page — index out of range or default export is not an array"
					};
					const withNotes = isDelete ? removeNotesElementInSource(updated, pageIndex) : duplicateNotesElementInSource(updated, pageIndex);
					if (withNotes === null) return {
						ok: false,
						status: 422,
						error: isDelete ? "could not delete page — `notes` export has an unexpected shape" : "could not duplicate page — `notes` export has an unexpected shape"
					};
					return {
						ok: true,
						source: withNotes
					};
				});
				if (!result.ok) return json(res, result.status, { error: result.error });
				return json(res, 200, {
					ok: true,
					slideId,
					index: pageIndex,
					layout: pageLayoutOfSource(result.source)
				});
			}
			const duplicateMatch = url.pathname.match(/^\/([^/]+)\/duplicate$/);
			if (duplicateMatch && method === "POST") {
				const requestCheck = validateMutationRequest(req);
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const slideId = duplicateMatch[1];
				if (!SLIDE_ID_RE.test(slideId)) return json(res, 400, { error: "invalid slideId" });
				const body = await readBody(req);
				if (body.newId !== void 0 && typeof body.newId !== "string") return json(res, 400, { error: "invalid newId" });
				const duplicated = await duplicateSlideDir(ctx.slidesRoot, slideId, body.newId);
				if (!duplicated.ok) return json(res, duplicated.status, { error: duplicated.error });
				const manifest = await readManifest(ctx.manifestPath);
				const folderId = manifest.assignments[slideId];
				if (folderId) {
					manifest.assignments[duplicated.slideId] = folderId;
					await writeManifest(ctx.manifestPath, manifest);
				}
				return json(res, 200, {
					ok: true,
					slideId: duplicated.slideId
				});
			}
			const idMatch = url.pathname.match(/^\/([^/]+)$/);
			if (!idMatch) return next();
			const slideId = idMatch[1];
			if (!SLIDE_ID_RE.test(slideId)) return json(res, 400, { error: "invalid slideId" });
			if (method === "PATCH") {
				const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				const body = await readBody(req);
				const name = validateSlideName(body.name);
				if (!name) return json(res, 400, { error: "invalid name" });
				const entry = resolveSlideEntry(ctx.slidesRoot, slideId);
				if (!entry) return json(res, 400, { error: "invalid slideId" });
				const result = await editSlideSource(entry, (source) => {
					const updated = updateMetaTitleInSource(source, name);
					if (updated === null) return {
						ok: false,
						status: 422,
						error: "could not locate a safe place to write meta.title in index.tsx"
					};
					return {
						ok: true,
						source: updated
					};
				});
				if (!result.ok) return json(res, result.status, { error: result.error });
				server.ws.send({ type: "full-reload" });
				return json(res, 200, {
					ok: true,
					slideId,
					name
				});
			}
			if (method === "DELETE") {
				const requestCheck = validateMutationRequest(req);
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				if (!await rmSlideDir(ctx.slidesRoot, slideId)) return json(res, 404, { error: "slide not found" });
				const manifest = await readManifest(ctx.manifestPath);
				delete manifest.assignments[slideId];
				await writeManifest(ctx.manifestPath, manifest);
				return json(res, 200, { ok: true });
			}
			return next();
		} catch (err) {
			json(res, 500, { error: String(err.message ?? err) });
		}
	});
}
//#endregion
//#region src/vite/routes/svgl.ts
function registerSvglRoutes(server) {
	server.middlewares.use("/__svgl", async (req, res, next) => {
		const reqUrl = new URL(req.url ?? "/", "http://local");
		if ((req.method ?? "GET") !== "GET") return next();
		try {
			let target = null;
			if (reqUrl.pathname === "/search") {
				const params = new URLSearchParams();
				const q = reqUrl.searchParams.get("q");
				const limit = reqUrl.searchParams.get("limit");
				if (q) params.set("search", q);
				if (limit) params.set("limit", limit);
				const qs = params.toString();
				target = `https://api.svgl.app/${qs ? `?${qs}` : ""}`;
			} else if (reqUrl.pathname === "/svg") {
				const u = reqUrl.searchParams.get("u");
				if (!u) return json(res, 400, { error: "missing u" });
				let parsed;
				try {
					parsed = new URL(u);
				} catch {
					return json(res, 400, { error: "invalid u" });
				}
				if (parsed.protocol !== "https:") return json(res, 400, { error: "https only" });
				const host = parsed.hostname.toLowerCase();
				if (host !== "svgl.app" && !host.endsWith(".svgl.app")) return json(res, 400, { error: "host not allowed" });
				target = parsed.toString();
			} else return next();
			const upstream = await fetch(target);
			const ct = upstream.headers.get("content-type") ?? "application/octet-stream";
			res.statusCode = upstream.status;
			res.setHeader("content-type", ct);
			res.setHeader("cache-control", "no-store");
			const buf = Buffer.from(await upstream.arrayBuffer());
			res.end(buf);
		} catch (err) {
			json(res, 502, { error: String(err.message ?? err) });
		}
	});
}
//#endregion
//#region src/vite/routes/watchers.ts
function registerWatchers(server, ctx) {
	server.watcher.add(ctx.manifestPath);
	server.watcher.on("change", (p) => {
		if (p === ctx.manifestPath) server.ws.send({
			type: "custom",
			event: "open-slide:files-changed"
		});
	});
	server.watcher.add(ctx.globalAssetsRoot);
	const onAssetChange = (p) => {
		if (p.startsWith(ctx.globalAssetsRoot + path.sep) || p === ctx.globalAssetsRoot) {
			server.ws.send({
				type: "custom",
				event: "open-slide:assets-changed",
				data: { slideId: GLOBAL_SCOPE }
			});
			return;
		}
		if (!p.startsWith(ctx.slidesRoot + path.sep)) return;
		const parts = p.slice(ctx.slidesRoot.length + 1).split(path.sep);
		if (parts.length < 3 || parts[1] !== "assets") return;
		const slideId = parts[0];
		if (!SLIDE_ID_RE.test(slideId)) return;
		server.ws.send({
			type: "custom",
			event: "open-slide:assets-changed",
			data: { slideId }
		});
	};
	server.watcher.on("add", onAssetChange);
	server.watcher.on("change", onAssetChange);
	server.watcher.on("unlink", onAssetChange);
}
//#endregion
//#region src/vite/api-plugin.ts
function apiPlugin(opts) {
	const agents = /* @__PURE__ */ new WeakMap();
	let running = null;
	return {
		name: "open-slide:api",
		apply: "serve",
		async configureServer(server) {
			await running?.();
			const ctx = makeContext(opts);
			registerWatchers(server, ctx);
			registerEditRoutes(server, ctx);
			registerCommentRoutes(server, ctx);
			registerSlideRoutes(server, ctx);
			registerAssetRoutes(server, ctx);
			registerSvglRoutes(server);
			registerGfontsRoutes(server);
			registerFolderRoutes(server, ctx);
			registerUpdateRoutes(server, ctx);
			registerRestartRoutes(server);
			const closeAgent = registerAgentRoutes(server, ctx);
			running = closeAgent;
			for (const environment of Object.values(server.environments)) agents.set(environment, closeAgent);
		},
		async closeBundle() {
			await agents.get(this.environment)?.();
		}
	};
}
//#endregion
//#region src/vite/current-plugin.ts
const TEXT_SNIPPET_MAX = 120;
function parseSelection(raw) {
	if (raw == null || typeof raw !== "object") return null;
	const sel = raw;
	if (typeof sel.line !== "number" || !Number.isFinite(sel.line)) return null;
	if (typeof sel.column !== "number" || !Number.isFinite(sel.column)) return null;
	const tagName = typeof sel.tagName === "string" ? sel.tagName.toLowerCase().slice(0, 32) : "unknown";
	const text = typeof sel.text === "string" ? sel.text.replace(/\s+/g, " ").trim().slice(0, TEXT_SNIPPET_MAX) : "";
	return {
		line: Math.max(1, Math.floor(sel.line)),
		column: Math.max(0, Math.floor(sel.column)),
		tagName,
		text
	};
}
function currentPlugin(opts) {
	const userCwd = opts.userCwd;
	const slidesDir = opts.slidesDir ?? "slides";
	const outDir = path.join(userCwd, "node_modules", ".open-slide");
	const outFile = path.join(outDir, "current.json");
	const tmpFile = `${outFile}.tmp`;
	let cached = null;
	return {
		name: "open-slide:current",
		apply: "serve",
		configureServer(server) {
			server.ws.on("open-slide:current", async (raw) => {
				const next = cached ? { ...cached } : {
					slideId: "",
					pageIndex: 0,
					pageNumber: 1,
					totalPages: 1,
					slideTitle: "",
					view: "slides",
					pagePath: "",
					selection: null
				};
				if (typeof raw?.slideId === "string") {
					if (!SLIDE_ID_RE.test(raw.slideId)) return;
					const totalPages = typeof raw.totalPages === "number" && Number.isFinite(raw.totalPages) && raw.totalPages > 0 ? Math.floor(raw.totalPages) : 1;
					const rawIndex = typeof raw.pageIndex === "number" && Number.isFinite(raw.pageIndex) ? Math.floor(raw.pageIndex) : 0;
					const pageIndex = Math.max(0, Math.min(totalPages - 1, rawIndex));
					const slideTitle = typeof raw.slideTitle === "string" ? raw.slideTitle : raw.slideId;
					const view = raw.view === "assets" ? "assets" : "slides";
					const pagePath = path.join(slidesDir, raw.slideId, "index.tsx").split(path.sep).join("/");
					if (cached?.slideId !== raw.slideId || cached?.pageIndex !== pageIndex) next.selection = null;
					next.slideId = raw.slideId;
					next.pageIndex = pageIndex;
					next.pageNumber = pageIndex + 1;
					next.totalPages = totalPages;
					next.slideTitle = slideTitle;
					next.view = view;
					next.pagePath = pagePath;
				}
				if ("selection" in raw) next.selection = parseSelection(raw.selection);
				if (!next.slideId) return;
				cached = next;
				const body = {
					...next,
					updatedAt: (/* @__PURE__ */ new Date()).toISOString()
				};
				try {
					await fs.mkdir(outDir, { recursive: true });
					await fs.writeFile(tmpFile, `${JSON.stringify(body, null, 2)}\n`, "utf8");
					await fs.rename(tmpFile, outFile);
				} catch {}
			});
		}
	};
}
//#endregion
//#region src/vite/design-plugin.ts
function parseLoose(source) {
	return tryParse(source);
}
function parseStrict(source) {
	return parseSource(source);
}
function findDesignDecl(ast) {
	const body = ast.program?.body ?? [];
	for (const node of body) {
		let varDecl = null;
		if (node.type === "VariableDeclaration") varDecl = node;
		else if (node.type === "ExportNamedDeclaration") {
			const decl = node.declaration;
			if (decl?.type === "VariableDeclaration") varDecl = decl;
		}
		if (!varDecl) continue;
		const declarations = varDecl.declarations ?? [];
		for (const d of declarations) {
			const id = d.id;
			if (id?.type !== "Identifier" || id.name !== "design") continue;
			const init = d.init;
			if (!init) return null;
			let inner = init;
			if (inner.type === "TSSatisfiesExpression" || inner.type === "TSAsExpression") {
				const expr = inner.expression;
				if (expr) inner = expr;
			}
			if (inner.type !== "ObjectExpression") return null;
			return {
				declStart: node.start,
				declEnd: node.end,
				objectStart: inner.start,
				objectEnd: inner.end
			};
		}
	}
	return null;
}
function literalToValue(node) {
	switch (node.type) {
		case "StringLiteral": return node.value;
		case "NumericLiteral": return node.value;
		case "BooleanLiteral": return node.value;
		case "NullLiteral": return null;
		case "UnaryExpression": {
			const op = node.operator;
			const arg = node.argument;
			const v = literalToValue(arg);
			if (op === "-" && typeof v === "number") return -v;
			if (op === "+" && typeof v === "number") return v;
			throw new Error(`unsupported unary operator ${op}`);
		}
		case "TemplateLiteral": {
			const quasis = node.quasis;
			if (node.expressions.length > 0) throw new Error("template literal has expressions");
			return quasis[0].value.cooked ?? quasis[0].value.raw;
		}
		case "ArrayExpression": return node.elements.map((el) => {
			if (!el) throw new Error("array has hole");
			return literalToValue(el);
		});
		case "ObjectExpression": {
			const properties = node.properties;
			const out = {};
			for (const prop of properties) {
				if (prop.type !== "ObjectProperty") throw new Error("object has spread or method");
				const p = prop;
				if (p.computed) throw new Error("object has computed key");
				let key;
				if (p.key.type === "Identifier" && typeof p.key.name === "string") key = p.key.name;
				else if (p.key.type === "StringLiteral" && typeof p.key.value === "string") key = p.key.value;
				else throw new Error("unsupported object key");
				out[key] = literalToValue(p.value);
			}
			return out;
		}
		default: throw new Error(`unsupported node type ${node.type}`);
	}
}
function isPlainObject(v) {
	return typeof v === "object" && v !== null && !Array.isArray(v);
}
function mergeDesign(base, patch) {
	const out = JSON.parse(JSON.stringify(base));
	const apply = (target, src) => {
		for (const [k, v] of Object.entries(src)) if (isPlainObject(v) && isPlainObject(target[k])) apply(target[k], v);
		else target[k] = v;
	};
	if (isPlainObject(patch)) apply(out, patch);
	return out;
}
function indent(level) {
	return "  ".repeat(level);
}
function isValidIdentifier(name) {
	return /^[A-Za-z_$][A-Za-z0-9_$]*$/.test(name);
}
function serializeValue(value, level) {
	if (value === null) return "null";
	if (typeof value === "string") return jsString(value);
	if (typeof value === "number") {
		if (!Number.isFinite(value)) throw new Error("non-finite number");
		return String(value);
	}
	if (typeof value === "boolean") return value ? "true" : "false";
	if (Array.isArray(value)) {
		if (value.length === 0) return "[]";
		return `[${value.map((el) => serializeValue(el, level + 1)).join(", ")}]`;
	}
	if (isPlainObject(value)) {
		const entries = Object.entries(value);
		if (entries.length === 0) return "{}";
		const childIndent = indent(level + 1);
		return `{\n${entries.map(([k, v]) => {
			const key = isValidIdentifier(k) ? k : jsString(k);
			return `${childIndent}${key}: ${serializeValue(v, level + 1)},`;
		}).join("\n")}\n${indent(level)}}`;
	}
	throw new Error(`unsupported value type ${typeof value}`);
}
function serializeDesign(design) {
	return serializeValue(design, 0);
}
function parseSlideDesign(source) {
	const ast = parseLoose(source);
	if (!ast) return {
		ok: false,
		exists: true,
		error: "could not parse slide source"
	};
	const loc = findDesignDecl(ast);
	if (!loc) return {
		ok: false,
		exists: false
	};
	const objectNode = findDesignObjectNode(ast);
	if (!objectNode) return {
		ok: false,
		exists: true,
		error: "design has unsupported initializer"
	};
	let value;
	try {
		value = literalToValue(objectNode);
	} catch (err) {
		return {
			ok: false,
			exists: true,
			error: err.message
		};
	}
	return {
		ok: true,
		design: mergeDesign(defaultDesign, value),
		loc
	};
}
function findDesignObjectNode(ast) {
	const body = ast.program?.body ?? [];
	for (const node of body) {
		let varDecl = null;
		if (node.type === "VariableDeclaration") varDecl = node;
		else if (node.type === "ExportNamedDeclaration") {
			const decl = node.declaration;
			if (decl?.type === "VariableDeclaration") varDecl = decl;
		}
		if (!varDecl) continue;
		const declarations = varDecl.declarations ?? [];
		for (const d of declarations) {
			const id = d.id;
			if (id?.type !== "Identifier" || id.name !== "design") continue;
			const init = d.init;
			if (!init) return null;
			let inner = init;
			if (inner.type === "TSSatisfiesExpression" || inner.type === "TSAsExpression") {
				const expr = inner.expression;
				if (expr) inner = expr;
			}
			if (inner.type !== "ObjectExpression") return null;
			return inner;
		}
	}
	return null;
}
function findImports(ast) {
	const body = ast.program?.body ?? [];
	const out = [];
	for (const node of body) {
		if (node.type !== "ImportDeclaration") continue;
		const src = node.source?.value;
		if (typeof src !== "string") continue;
		const specs = node.specifiers ?? [];
		out.push({
			node,
			source: src,
			specifiers: specs
		});
	}
	return out;
}
function addDesignSystemImport(source, imports) {
	const stmt = `import type { DesignSystem } from '@open-slide/core';\n`;
	if (imports.length > 0) {
		const insertAt = imports[imports.length - 1].node.end;
		const trail = source[insertAt] === "\n" ? "" : "\n";
		return {
			source: `${source.slice(0, insertAt)}\n${stmt.slice(0, -1)}${trail}${source.slice(insertAt)}`,
			offsetShift: 1 + stmt.length - (trail ? 0 : 1)
		};
	}
	return {
		source: `${stmt}\n${source}`,
		offsetShift: stmt.length + 1
	};
}
function ensureDesignSystemImport(source, ast) {
	const imports = findImports(ast);
	const coreImport = imports.find((imp) => imp.source === "@open-slide/core");
	if (!coreImport) return addDesignSystemImport(source, imports);
	if (coreImport.specifiers.some((spec) => {
		if (spec.type !== "ImportSpecifier") return false;
		return spec.imported?.name === "DesignSystem";
	})) return {
		source,
		offsetShift: 0
	};
	const node = coreImport.node;
	const specifier = node.importKind === "type" ? "DesignSystem" : "type DesignSystem";
	const named = coreImport.specifiers.filter((spec) => spec.type === "ImportSpecifier");
	const lastNamed = named[named.length - 1];
	if (lastNamed) {
		const insertText = `, ${specifier}`;
		return {
			source: `${source.slice(0, lastNamed.end)}${insertText}${source.slice(lastNamed.end)}`,
			offsetShift: insertText.length
		};
	}
	const braceClose = source.slice(node.start, node.end).lastIndexOf("}");
	if (braceClose === -1) return addDesignSystemImport(source, imports);
	const absoluteBrace = node.start + braceClose;
	return {
		source: `${source.slice(0, absoluteBrace)}${specifier}${source.slice(absoluteBrace)}`,
		offsetShift: specifier.length
	};
}
function findInsertionPoint(source, ast) {
	const imports = findImports(ast);
	if (imports.length === 0) return 0;
	let off = imports[imports.length - 1].node.end;
	while (off < source.length && source[off] !== "\n") off++;
	if (off < source.length) off++;
	return off;
}
function applyDesignWrite(source, next) {
	let body;
	try {
		body = serializeDesign(next);
	} catch (err) {
		return {
			ok: false,
			status: 422,
			error: `serialize failed: ${err.message}`
		};
	}
	const ast = parseStrict(source);
	if (!ast) return {
		ok: false,
		status: 422,
		error: "could not parse slide source"
	};
	const loc = findDesignDecl(ast);
	if (loc) return {
		ok: true,
		source: source.slice(0, loc.objectStart) + body + source.slice(loc.objectEnd),
		created: false
	};
	const withImport = ensureDesignSystemImport(source, ast);
	const ast2 = parseStrict(withImport.source);
	if (!ast2) return {
		ok: false,
		status: 422,
		error: "failed to re-parse after adding import"
	};
	const insertAt = findInsertionPoint(withImport.source, ast2);
	const block = `\nconst design: DesignSystem = ${body};\n`;
	return {
		ok: true,
		source: withImport.source.slice(0, insertAt) + block + withImport.source.slice(insertAt),
		created: true
	};
}
function designPlugin(opts) {
	const slidesRoot = path.resolve(opts.userCwd, opts.slidesDir ?? "slides");
	return {
		name: "open-slide:design",
		apply: "serve",
		configureServer(server) {
			server.middlewares.use("/__design", async (req, res, next) => {
				const url = new URL(req.url ?? "/", "http://local");
				const method = req.method ?? "GET";
				const slideId = url.searchParams.get("slideId") ?? "";
				const file = resolveSlideEntry(slidesRoot, slideId);
				if (!file) return json(res, 400, { error: "invalid slideId" });
				try {
					if (method === "GET" && url.pathname === "/") {
						let source;
						try {
							source = await fs.readFile(file, "utf8");
						} catch {
							return json(res, 404, { error: "slide not found" });
						}
						const parsed = parseSlideDesign(source);
						if (parsed.ok) return json(res, 200, {
							design: parsed.design,
							exists: true,
							warning: null
						});
						if (parsed.exists === false) return json(res, 200, {
							design: defaultDesign,
							exists: false,
							warning: null
						});
						return json(res, 200, {
							design: defaultDesign,
							exists: true,
							warning: parsed.error
						});
					}
					if (method === "PUT" && url.pathname === "/") {
						const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
						if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
						const patch = (await readBody(req)).patch;
						if (!patch || typeof patch !== "object") return json(res, 400, { error: "missing patch object" });
						let source;
						try {
							source = await fs.readFile(file, "utf8");
						} catch {
							return json(res, 404, { error: "slide not found" });
						}
						const parsed = parseSlideDesign(source);
						const baseDesign = parsed.ok ? parsed.design : defaultDesign;
						if (!parsed.ok && parsed.exists) return json(res, 422, { error: parsed.error });
						const merged = mergeDesign(baseDesign, patch);
						const written = applyDesignWrite(source, merged);
						if (!written.ok) return json(res, written.status, { error: written.error });
						if (written.source !== source) await fs.writeFile(file, written.source, "utf8");
						return json(res, 200, {
							ok: true,
							design: merged,
							created: written.created
						});
					}
					if (method === "POST" && url.pathname === "/reset") {
						const requestCheck = validateMutationRequest(req);
						if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
						let source;
						try {
							source = await fs.readFile(file, "utf8");
						} catch {
							return json(res, 404, { error: "slide not found" });
						}
						const written = applyDesignWrite(source, defaultDesign);
						if (!written.ok) return json(res, written.status, { error: written.error });
						if (written.source !== source) await fs.writeFile(file, written.source, "utf8");
						return json(res, 200, {
							ok: true,
							design: defaultDesign,
							created: written.created
						});
					}
					return next();
				} catch (err) {
					json(res, 500, { error: String(err.message ?? err) });
				}
			});
		}
	};
}
//#endregion
//#region src/vite/loc-tags-plugin.ts
const FORWARDING_COMPONENTS = /* @__PURE__ */ new Set(["ImagePlaceholder"]);
function isTaggableJsxName(name) {
	if (!t.isJSXIdentifier(name)) return false;
	return /^[a-z]/.test(name.name) || FORWARDING_COMPONENTS.has(name.name);
}
function alreadyTagged(opening) {
	return opening.attributes.some((attr) => t.isJSXAttribute(attr) && t.isJSXIdentifier(attr.name) && attr.name.name === "data-slide-loc");
}
function injectLocTags(code) {
	const ast = tryParse(code);
	if (!ast) return null;
	const insertions = [];
	walkJsx(ast, (node) => {
		if (!t.isJSXElement(node) || !node.loc) return;
		const opening = node.openingElement;
		const name = opening.name;
		if (!isTaggableJsxName(name) || alreadyTagged(opening)) return;
		insertions.push({
			offset: name.end ?? 0,
			text: ` data-slide-loc="${node.loc.start.line}:${node.loc.start.column}"`
		});
	});
	if (insertions.length === 0) return null;
	insertions.sort((a, b) => b.offset - a.offset);
	let next = code;
	for (const ins of insertions) next = next.slice(0, ins.offset) + ins.text + next.slice(ins.offset);
	return next;
}
function isSlideSourceFile(id, slidesRootPosix) {
	const filePath = id.split(/[?#]/)[0].replace(/\\/g, "/");
	if (!filePath.startsWith(`${slidesRootPosix}/`)) return false;
	if (!filePath.endsWith(".tsx")) return false;
	if (filePath.endsWith(".d.ts") || filePath.endsWith(".test.tsx")) return false;
	return filePath.slice(slidesRootPosix.length + 1).includes("/");
}
function locTagsPlugin(opts) {
	const slidesRoot = path.resolve(opts.userCwd, opts.slidesDir ?? "slides").replace(/\\/g, "/");
	return {
		name: "open-slide:loc-tags",
		apply: "serve",
		enforce: "pre",
		transform(code, id) {
			if (!isSlideSourceFile(id, slidesRoot)) return null;
			const next = injectLocTags(code);
			if (next === null) return null;
			return {
				code: next,
				map: null
			};
		}
	};
}
//#endregion
//#region src/vite/notes-plugin.ts
function findNotesExport(ast) {
	for (const stmt of ast.program.body) {
		if (!t.isExportNamedDeclaration(stmt)) continue;
		const decl = stmt.declaration;
		if (!decl || !t.isVariableDeclaration(decl)) continue;
		for (const d of decl.declarations) {
			if (!t.isVariableDeclarator(d)) continue;
			if (!t.isIdentifier(d.id) || d.id.name !== "notes") continue;
			if (!d.init) return { error: "`notes` export has no initializer" };
			if (!t.isArrayExpression(d.init)) return { error: "`notes` export is not an array literal" };
			const arr = d.init;
			if (typeof stmt.start !== "number" || typeof stmt.end !== "number") return { error: "`notes` export missing source range" };
			if (typeof arr.start !== "number" || typeof arr.end !== "number") return { error: "`notes` array missing source range" };
			return {
				declStart: stmt.start,
				declEnd: stmt.end,
				arrayStart: arr.start,
				arrayEnd: arr.end,
				elements: arr.elements
			};
		}
	}
	return null;
}
function renderNoteLiteral(text) {
	if (text === "") return "undefined";
	if (/\n/.test(text)) return `\`${text.replace(/\\/g, "\\\\").replace(/`/g, "\\`").replace(/\$\{/g, "\\${")}\``;
	return JSON.stringify(text);
}
function findInsertionOffset(ast, source) {
	let lastImportEnd = -1;
	for (const stmt of ast.program.body) if (t.isImportDeclaration(stmt) && typeof stmt.end === "number") lastImportEnd = Math.max(lastImportEnd, stmt.end);
	if (lastImportEnd >= 0) return lastImportEnd;
	return source.length;
}
function applyNotesEdit(source, index, text) {
	if (!Number.isInteger(index) || index < 0) return {
		ok: false,
		status: 400,
		error: "invalid index"
	};
	const ast = parseSource(source);
	if (!ast) return {
		ok: false,
		status: 422,
		error: "could not parse source"
	};
	const found = findNotesExport(ast);
	if (found && "error" in found) return {
		ok: false,
		status: 422,
		error: found.error
	};
	const literal = renderNoteLiteral(text);
	if (!found) {
		if (text === "") return {
			ok: true,
			source
		};
		const block = [
			"",
			"",
			"export const notes: (string | undefined)[] = [",
			...[...Array.from({ length: index }, () => "undefined"), literal].map((s) => `  ${s},`),
			"];",
			""
		].join("\n");
		const offset = findInsertionOffset(ast, source);
		return {
			ok: true,
			source: source.slice(0, offset) + block + source.slice(offset)
		};
	}
	const elementTexts = [];
	for (const el of found.elements) {
		if (el === null) {
			elementTexts.push("undefined");
			continue;
		}
		if (typeof el.start !== "number" || typeof el.end !== "number") return {
			ok: false,
			status: 422,
			error: "`notes` element missing source range"
		};
		elementTexts.push(source.slice(el.start, el.end));
	}
	while (elementTexts.length <= index) elementTexts.push("undefined");
	elementTexts[index] = literal;
	while (elementTexts.length > 0 && elementTexts[elementTexts.length - 1] === "undefined") elementTexts.pop();
	const replacement = elementTexts.length === 0 ? "[]" : `[\n${elementTexts.map((s) => `  ${s},`).join("\n")}\n]`;
	return {
		ok: true,
		source: source.slice(0, found.arrayStart) + replacement + source.slice(found.arrayEnd)
	};
}
function readPageLayout(file) {
	return withFileLock(file, async () => {
		const source = await readSlideSource(file);
		return source === null ? null : pageLayoutOfSource(source);
	});
}
function saveNotes(file, index, text, layout) {
	return withFileLock(file, async () => {
		const source = await readSlideSource(file);
		if (source === null) return {
			ok: false,
			status: 404,
			error: "slide not found"
		};
		if (layout !== void 0) {
			const current = pageLayoutOfSource(source);
			if (current !== layout) return {
				ok: false,
				status: 409,
				error: "pages changed since these notes were edited",
				layout: current
			};
		}
		const result = applyNotesEdit(source, index, text);
		if (!result.ok) return result;
		const changed = result.source !== source;
		if (changed) {
			recordWrite(file);
			await fs.writeFile(file, result.source, "utf8");
		}
		return {
			ok: true,
			changed
		};
	});
}
function notesPlugin(opts) {
	const slidesRoot = path.resolve(opts.userCwd, opts.slidesDir ?? "slides");
	return {
		name: "open-slide:notes",
		apply: "serve",
		handleHotUpdate(ctx) {
			if (hasRecentWrite(ctx.file)) return [];
		},
		configureServer(server) {
			server.middlewares.use("/__notes", async (req, res, next) => {
				const url = new URL(req.url ?? "/", "http://local");
				const method = req.method ?? "GET";
				if (url.pathname !== "/") return next();
				if (method === "GET") try {
					const file = resolveSlideEntry(slidesRoot, url.searchParams.get("slideId") ?? "");
					if (!file) return json(res, 400, { error: "invalid slideId" });
					const layout = await readPageLayout(file);
					if (layout === null) return json(res, 404, { error: "slide not found" });
					return json(res, 200, { layout });
				} catch (err) {
					return json(res, 500, { error: String(err.message ?? err) });
				}
				if (method !== "PUT") return next();
				const requestCheck = validateMutationRequest(req, { requireJsonBody: true });
				if (!requestCheck.ok) return json(res, requestCheck.status, { error: requestCheck.error });
				try {
					const body = await readBody(req);
					const slideId = body.slideId ?? "";
					const file = resolveSlideEntry(slidesRoot, slideId);
					if (!file) return json(res, 400, { error: "invalid slideId" });
					if (typeof body.index !== "number") return json(res, 400, { error: "missing index" });
					if (typeof body.text !== "string") return json(res, 400, { error: "missing text" });
					if (body.layout !== void 0 && typeof body.layout !== "string") return json(res, 400, { error: "invalid layout" });
					const result = await saveNotes(file, body.index, body.text, body.layout);
					if (!result.ok) return json(res, result.status, {
						error: result.error,
						layout: result.layout
					});
					return json(res, 200, {
						ok: true,
						changed: result.changed
					});
				} catch (err) {
					json(res, 500, { error: String(err.message ?? err) });
				}
			});
		}
	};
}
//#endregion
//#region src/vite/server-info-plugin.ts
function serverInfoUrl(address, https, base) {
	let host = address.address === "::" || address.address === "0.0.0.0" ? "localhost" : address.address;
	if (host.includes(":")) host = `[${host}]`;
	const pathname = base.startsWith("/") ? base : "/";
	return `${https ? "https" : "http"}://${host}:${address.port}${pathname}`;
}
function serverInfoPlugin(opts) {
	const outDir = path.join(opts.userCwd, "node_modules", ".open-slide");
	const outFile = path.join(outDir, "server.json");
	return {
		name: "open-slide:server-info",
		apply: "serve",
		configureServer(server) {
			const httpServer = server.httpServer;
			if (!httpServer) return;
			let publication = Promise.resolve(null);
			httpServer.on("listening", () => {
				const address = httpServer.address();
				if (!address || typeof address === "string") return;
				const token = randomUUID();
				const body = {
					url: serverInfoUrl(address, Boolean(server.config.server.https), server.config.base),
					port: address.port,
					pid: process.pid,
					startedAt: (/* @__PURE__ */ new Date()).toISOString(),
					token
				};
				const tmpFile = `${outFile}.${token}.tmp`;
				publication = (async () => {
					try {
						await fs.mkdir(outDir, { recursive: true });
						await fs.writeFile(tmpFile, `${JSON.stringify(body, null, 2)}\n`, "utf8");
						await fs.rename(tmpFile, outFile);
						return token;
					} catch {
						await fs.rm(tmpFile, { force: true }).catch(() => {});
						return null;
					}
				})();
			});
			httpServer.on("close", async () => {
				const token = await publication;
				if (!token) return;
				try {
					if (JSON.parse(readFileSync(outFile, "utf8")).token === token) rmSync(outFile, { force: true });
				} catch {}
			});
		}
	};
}
//#endregion
//#region src/vite/themes-plugin.ts
const THEMES_VMOD = "virtual:open-slide/themes";
function resolved(id) {
	return `\0${id}`;
}
const FM_RE = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/;
function parseFrontmatter(raw, themeId) {
	const match = raw.match(FM_RE);
	const fmText = match ? match[1] : "";
	const body = match ? match[2] : raw;
	const data = {};
	for (const line of fmText.split(/\r?\n/)) {
		const m = line.match(/^([A-Za-z0-9_-]+)\s*:\s*(.*)$/);
		if (!m) continue;
		let value = m[2].trim();
		if (value.startsWith("\"") && value.endsWith("\"") || value.startsWith("'") && value.endsWith("'")) value = value.slice(1, -1);
		data[m[1]] = value;
	}
	return {
		fm: {
			name: data.name || themeId,
			description: data.description || "",
			mode: data.mode === "dark" || data.mode === "light" ? data.mode : null
		},
		body: body.trim()
	};
}
async function findThemes(userCwd, themesDir) {
	const abs = path.resolve(userCwd, themesDir);
	if (!existsSync(abs)) return [];
	return (await fg("*.md", {
		cwd: abs,
		absolute: true,
		onlyFiles: true
	})).sort();
}
async function readTheme(mdAbs, themesRoot, userCwd) {
	const id = path.basename(mdAbs, ".md");
	const { fm, body } = parseFrontmatter(await fs.readFile(mdAbs, "utf8"), id);
	const demoCandidates = [
		`${id}.demo.tsx`,
		`${id}.demo.jsx`,
		`${id}.demo.ts`,
		`${id}.demo.js`
	];
	let demoAbs = null;
	for (const cand of demoCandidates) {
		const p = path.join(themesRoot, cand);
		if (existsSync(p)) {
			demoAbs = p;
			break;
		}
	}
	return {
		id,
		file: normalizePath(path.relative(userCwd, mdAbs)),
		frontmatter: fm,
		body,
		demoAbs
	};
}
function generateThemesModule(themes, isDev) {
	const meta = themes.map((t) => ({
		id: t.id,
		name: t.frontmatter.name,
		description: t.frontmatter.description,
		mode: t.frontmatter.mode,
		file: t.file,
		body: t.body,
		hasDemo: t.demoAbs !== null
	}));
	const cases = themes.flatMap((t) => {
		const abs = t.demoAbs;
		if (!abs) return [];
		const importPath = isDev ? `@fs/${normalizePath(abs).replace(/^\/+/, "")}` : abs;
		const importExpr = isDev ? `import(/* @vite-ignore */ import.meta.env.BASE_URL + ${JSON.stringify(importPath)})` : `import(${JSON.stringify(importPath)})`;
		return [`    case ${JSON.stringify(t.id)}: return ${importExpr};`];
	}).join("\n");
	return `// virtual:open-slide/themes — generated
export const themes = ${JSON.stringify(meta)};

export async function loadThemeDemo(id) {
  switch (id) {
${cases}
    default: throw new Error('Theme demo not found: ' + id);
  }
}
`;
}
function themesPlugin(opts) {
	const { userCwd, config } = opts;
	const themesDir = config.themesDir ?? "themes";
	const themesRoot = path.resolve(userCwd, themesDir);
	let isDev = false;
	return {
		name: "open-slide:themes",
		config(_c, env) {
			isDev = env.command === "serve";
		},
		resolveId(id) {
			if (id === THEMES_VMOD) return resolved(THEMES_VMOD);
			return null;
		},
		async load(id) {
			if (id !== resolved(THEMES_VMOD)) return null;
			const files = await findThemes(userCwd, themesDir);
			return generateThemesModule(await Promise.all(files.map((f) => readTheme(f, themesRoot, userCwd))), isDev);
		},
		configureServer(server) {
			const isThemeFile = (p) => {
				const rel = path.relative(themesRoot, p);
				if (rel.startsWith("..") || path.isAbsolute(rel)) return false;
				if (rel.includes(path.sep)) return false;
				return /\.(md|demo\.(tsx|jsx|ts|js))$/.test(rel);
			};
			let reloadTimer = null;
			const reload = () => {
				if (reloadTimer) clearTimeout(reloadTimer);
				reloadTimer = setTimeout(() => {
					reloadTimer = null;
					const mod = server.moduleGraph.getModuleById(resolved(THEMES_VMOD));
					if (mod) server.moduleGraph.invalidateModule(mod);
					server.ws.send({ type: "full-reload" });
				}, 150);
			};
			if (existsSync(themesRoot)) server.watcher.add(themesRoot);
			server.watcher.on("add", (p) => {
				if (isThemeFile(p)) reload();
			});
			server.watcher.on("unlink", (p) => {
				if (isThemeFile(p)) reload();
			});
			server.watcher.on("change", (p) => {
				if (isThemeFile(p)) reload();
			});
		}
	};
}
//#endregion
//#region src/vite/config.ts
function findPackageRoot(fromFile) {
	let dir = path.dirname(fromFile);
	while (dir !== path.dirname(dir)) {
		if (existsSync(path.join(dir, "package.json"))) return dir;
		dir = path.dirname(dir);
	}
	throw new Error(`Could not find package.json walking up from ${fromFile}`);
}
const PKG_ROOT = findPackageRoot(fileURLToPath(import.meta.url));
const APP_ROOT = path.join(PKG_ROOT, "src", "app");
function readCoreVersion() {
	try {
		const raw = readFileSync(path.join(PKG_ROOT, "package.json"), "utf8");
		return JSON.parse(raw).version ?? "0.0.0";
	} catch {
		return "0.0.0";
	}
}
const CORE_VERSION = readCoreVersion();
const RUNTIME_ASSET_ROOTS = resolveRuntimeAssetRoots();
function resolveRuntimeAssetRoots() {
	const require = createRequire(import.meta.url);
	const roots = [];
	for (const pkg of ["@fontsource-variable/geist"]) try {
		roots.push(path.dirname(require.resolve(`${pkg}/package.json`)));
	} catch {}
	return roots;
}
async function createViteConfig(opts) {
	const userCwd = path.resolve(opts.userCwd);
	const config = opts.config ?? await loadUserConfig(userCwd);
	const slidesDir = config.slidesDir ?? "slides";
	const themesDir = config.themesDir ?? "themes";
	const assetsDir = config.assetsDir ?? "assets";
	const slidesAbs = path.resolve(userCwd, slidesDir);
	const themesAbs = path.resolve(userCwd, themesDir);
	const assetsAbs = path.resolve(userCwd, assetsDir);
	return {
		base: isManagedCore() ? "/" : config.base ?? "/",
		root: APP_ROOT,
		configFile: false,
		envDir: userCwd,
		plugins: [
			locTagsPlugin({
				userCwd,
				slidesDir
			}),
			react(),
			tailwindcss(),
			openSlidePlugin({
				userCwd,
				config,
				coreVersion: CORE_VERSION
			}),
			themesPlugin({
				userCwd,
				config
			}),
			designPlugin({ userCwd }),
			apiPlugin({
				userCwd,
				slidesDir,
				assetsDir,
				coreVersion: CORE_VERSION,
				agentEnabled: config.agent?.enabled ?? true
			}),
			notesPlugin({
				userCwd,
				slidesDir
			}),
			currentPlugin({
				userCwd,
				slidesDir
			}),
			serverInfoPlugin({ userCwd })
		],
		cacheDir: process.env["OPEN_SLIDE_CACHE_DIR"] || void 0,
		resolve: {
			alias: [
				{
					find: "@",
					replacement: APP_ROOT
				},
				{
					find: "@assets",
					replacement: assetsAbs
				},
				{
					find: /^@open-slide\/core$/,
					replacement: path.join(PKG_ROOT, "dist", "index.js")
				},
				{
					find: /^@open-slide\/core\/locale$/,
					replacement: path.join(PKG_ROOT, "dist", "locale", "index.js")
				}
			],
			dedupe: ["react", "react-dom"]
		},
		optimizeDeps: {
			entries: [path.join(APP_ROOT, "main.tsx")],
			include: [
				"react",
				"react-dom",
				"react-dom/client",
				"next-themes",
				"react-router-dom",
				"@base-ui/react",
				"use-sync-external-store/shim",
				"use-sync-external-store/shim/with-selector",
				"lucide-react",
				"clsx",
				"tailwind-merge",
				"class-variance-authority",
				"emoji-picker-react"
			],
			rolldownOptions: { plugins: [{
				name: "open-slide:virtual-externals",
				resolveId(id) {
					return id.startsWith("virtual:open-slide/") ? {
						id,
						external: true
					} : null;
				}
			}] }
		},
		server: {
			port: config.port ?? 5173,
			...config.allowedHosts !== void 0 ? { allowedHosts: config.allowedHosts } : {},
			fs: { allow: [
				APP_ROOT,
				...RUNTIME_ASSET_ROOTS,
				userCwd,
				slidesAbs,
				themesAbs,
				assetsAbs
			] }
		},
		build: {
			outDir: path.resolve(userCwd, "dist"),
			emptyOutDir: true
		}
	};
}
//#endregion
export { createViteConfig as t };
