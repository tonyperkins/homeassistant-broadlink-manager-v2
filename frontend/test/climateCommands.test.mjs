import test from 'node:test'
import assert from 'node:assert/strict'

import {
  buildClimateCommands,
  filterCommands,
  getClimateColumns,
  sortCommands
} from '../src/utils/climateCommands.js'

const config = {
  modes: ['off', 'cool', 'auto'],
  minTemp: 18,
  maxTemp: 20,
  fanModes: ['low', 'medium', 'high'],
  swingModes: ['stop', 'vertical']
}
const commands = buildClimateCommands(config)
const columns = getClimateColumns(commands)
const keys = list => list.map(cmd => cmd.key)

test('temperature changes fastest, then swing, fan and mode (#64)', () => {
  assert.deepEqual(keys(commands).slice(0, 8), [
    'off',
    'cool_18_low_stop', 'cool_19_low_stop', 'cool_20_low_stop',
    'cool_18_low_vertical', 'cool_19_low_vertical', 'cool_20_low_vertical',
    'cool_18_medium_stop'
  ])
  assert.equal(commands.length, 1 + 2 * 3 * 3 * 2)
  assert.equal(new Set(keys(commands)).size, commands.length)
})

test('keys and labels include swing and preset only when configured', () => {
  const one = { modes: ['cool'], minTemp: 18, maxTemp: 18, fanModes: ['low'] }
  assert.deepEqual(keys(buildClimateCommands(one)), ['cool_18_low'])
  const [cmd] = buildClimateCommands({ ...one, swingModes: ['stop'], presetModes: ['eco'] })
  assert.equal(cmd.key, 'cool_18_low_stop_eco')
  assert.equal(cmd.label, 'COOL 18°C low stop [eco]')
})

test('a standalone off command is listed first, once', () => {
  const list = buildClimateCommands({ ...config, modes: ['cool'] }, { hasOffCommand: true })
  assert.equal(list[0].key, 'off')
  const both = buildClimateCommands(config, { hasOffCommand: true })
  assert.equal(both.filter(cmd => cmd.key === 'off').length, 1)
})

test('columns are only those the AC uses', () => {
  assert.deepEqual(columns.map(c => c.field), ['mode', 'temp', 'fanMode', 'swingMode'])
  assert.deepEqual(columns[1].values, [18, 19, 20])
})

test('filters combine, and an empty filter matches everything', () => {
  assert.equal(filterCommands(commands, { mode: '', temp: '' }).length, commands.length)
  assert.deepEqual(
    keys(filterCommands(commands, { mode: 'cool', temp: '', fanMode: 'high', swingMode: 'stop' })),
    ['cool_18_high_stop', 'cool_19_high_stop', 'cool_20_high_stop']
  )
})

test('sorting uses profile order and leaves Power Off last both ways', () => {
  const ascending = sortCommands(commands, columns, { field: 'fanMode', descending: false })
  assert.equal(ascending[0].fanMode, 'low')
  assert.equal(ascending.at(-2).fanMode, 'high')
  assert.equal(ascending.at(-1).key, 'off')
  const descending = sortCommands(commands, columns, { field: 'temp', descending: true })
  assert.equal(descending[0].temp, 20)
  assert.equal(descending.at(-1).key, 'off')
})

test('no sort field keeps learning order', () => {
  assert.deepEqual(sortCommands(commands, columns, { field: '', descending: false }), commands)
})
