/// <reference types="vitest/config" />
import { fileURLToPath, URL } from "node:url"

import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  build: {
    rollupOptions: {
      output: {
        // The stable vendor libraries split into their own cached chunk, so editing app
        // code no longer invalidates the bytes that never changed.
        manualChunks: {
          vendor: ["react", "react-dom", "react-router-dom", "@tanstack/react-query"],
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./tests/setup.ts"],
    css: false,
    // The suite runs in a shuffled order under a seed the run prints, so a test that leans on
    // its neighbor fails on the day it is written; replay a run with --sequence.seed=<printed>.
    sequence: { shuffle: true },
    // A case has a minute, room for a busy machine and for the linter's suite, whose first case
    // loads the whole lint configuration. It lies well above the limit the setup gives a wait, so
    // a wait that runs out fails by its own message before the runner ends the case.
    testTimeout: 60_000,
    env: {
      VITE_API_MODE: "mock",
      VITE_API_BASE_URL: "http://localhost:3000/api",
    },
  },
})
