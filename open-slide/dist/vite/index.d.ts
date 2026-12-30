import { n as OpenSlideConfig } from "../config-99ppNd30.js";
import { InlineConfig } from "vite";
//#region src/vite/config.d.ts
type CreateViteConfigOptions = {
  userCwd: string;
  config?: OpenSlideConfig;
  mode?: 'serve' | 'build';
};
declare function createViteConfig(opts: CreateViteConfigOptions): Promise<InlineConfig>;
//#endregion
export { createViteConfig };