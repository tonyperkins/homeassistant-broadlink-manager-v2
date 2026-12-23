import test from 'node:test'
import assert from 'node:assert/strict'

import { THEME_KEY, loadTheme, saveTheme } from '../src/utils/theme.js'

function fakeStorage(initial = {}) {
  const data = new Map(Object.entries(initial))
  return {
    getItem: key => (data.has(key) ? data.get(key) : null),
    setItem: (key, value) => data.set(key, String(value))
  }
}

test('saving and loading leaves the theme key used by Zigbee2MQTT alone', () => {
  const storage = fakeStorage({ theme: '"dracula"' })
  assert.equal(loadTheme(storage), 'light')
  saveTheme('dark', storage)
  assert.equal(storage.getItem('theme'), '"dracula"')
  assert.equal(loadTheme(storage), 'dark')
})

test('theme survives another add-on overwriting the shared key', () => {
  const storage = fakeStorage()
  saveTheme('dark', storage)
  storage.setItem('theme', '"light"')
  assert.equal(loadTheme(storage), 'dark')
})

test('migrates the previous theme once', () => {
  const storage = fakeStorage({ theme: 'medium' })
  assert.equal(loadTheme(storage), 'medium')
  assert.equal(storage.getItem(THEME_KEY), 'medium')
  storage.setItem('theme', 'dark')
  assert.equal(loadTheme(storage), 'medium')
})

test('migrates the legacy darkMode setting', () => {
  const storage = fakeStorage({ darkMode: 'true' })
  assert.equal(loadTheme(storage), 'dark')
  assert.equal(storage.getItem('theme'), null)
})

test('defaults to light', () => {
  assert.equal(loadTheme(fakeStorage()), 'light')
})
