import { t as Locale } from "./types-DwxTa0Ox.js";
//#region src/config.d.ts
type OpenSlideBuildConfig = {
  showSlideBrowser?: boolean;
  showSlideUi?: boolean;
  allowHtmlDownload?: boolean;
};
type OpenSlideAgentConfig = {
  enabled?: boolean;
};
type OpenSlideConfig = {
  base?: string;
  slidesDir?: string;
  themesDir?: string;
  assetsDir?: string;
  port?: number;
  allowedHosts?: string[] | true;
  /**
   * @deprecated Pick the UI language from the language switcher in the slide UI
   * instead. When set, this only seeds the initial language until the user
   * chooses one (their choice is then remembered locally).
   */
  locale?: Locale;
  build?: OpenSlideBuildConfig;
  agent?: OpenSlideAgentConfig;
};
//#endregion
export { OpenSlideConfig as n, OpenSlideAgentConfig as t };