import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createRequire } from 'node:module'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..')
const plugin = path.join(root, 'plugins.v3/siqimowanlife')
const require = createRequire(path.join(plugin, 'package.json'))
const { parse, compileScript, compileTemplate } = require('@vue/compiler-sfc')

for (const name of ['Config', 'Page']) {
  test(`${name} compiles with the host Vue component contract`, () => {
    const filename = path.join(plugin, 'src/components', `${name}.vue`)
    const { descriptor, errors } = parse(fs.readFileSync(filename, 'utf8'), { filename })
    assert.deepEqual(errors, [])
    const script = compileScript(descriptor, { id: name })
    const template = compileTemplate({ source: descriptor.template.content, filename, id: name, compilerOptions: { bindingMetadata: script.bindings } })
    assert.deepEqual(template.errors, [])
  })
}

test('Config uses the daily 09:00 default and published version', () => {
  const config = fs.readFileSync(path.join(plugin, 'src/components/Config.vue'), 'utf8')
  const page = fs.readFileSync(path.join(plugin, 'src/components/Page.vue'), 'utf8')
  assert.match(config, /cron:'0 9 \* \* \*'/)
  assert.match(config, /1\.0\.1/)
  assert.match(page, /1\.0\.1/)
})
