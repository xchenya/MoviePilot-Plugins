import { readFileSync } from 'node:fs'
import federation from '@originjs/vite-plugin-federation'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

const version = readFileSync(new URL('./__init__.py', import.meta.url), 'utf8')
  .match(/plugin_version = "([0-9.]+)"/)[1]

export default defineConfig({
  plugins: [vue(), federation({
    name: 'KeepFrdsChristmas',
    filename: 'remoteEntry.js',
    exposes: { './Page': './src/Page.vue', './Config': './src/Config.vue' },
    shared: { vue: { requiredVersion: false, generate: false } },
  })],
  build: {
    target: 'esnext',
    assetsDir: `assets-v${version}`,
    rollupOptions: { input: new URL('./src/entry.js', import.meta.url).pathname },
  },
})
