/// <reference types="vitest/config" />
// Vite builds the static site into site/dist/; `base: "./"` makes every
// asset path relative, so the site works under GitHub Pages' /<repo>/ path.
import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  test: {
    include: ["src/**/*.test.ts"],
  },
});
