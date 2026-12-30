import { a as en, i as es, n as zhCN, r as ja, t as zhTW } from "../zh-tw-BYLaj3Fp.js";
//#region src/locale/format.ts
function format(template, vars) {
	return template.replace(/\{(\w+)\}/g, (m, key) => {
		const v = vars[key];
		return v === void 0 ? m : String(v);
	});
}
function plural(count, forms) {
	return count === 1 ? forms.one : forms.other;
}
//#endregion
export { en, es, format, ja, plural, zhCN, zhTW };
