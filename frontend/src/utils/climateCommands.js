// Pure helpers for listing, filtering and sorting AC commands in the learning wizard.

const orNone = list => (list && list.length > 0 ? list : [null])

// Every mode/fan/swing/preset/temperature combination, in learning order.
// Temperature changes fastest, so each learning step is usually a single press
// of the remote's temperature button (#64).
export function buildClimateCommands(config, { hasOffCommand = false } = {}) {
  const modes = config.modes || []
  const minTemp = config.minTemp || 16
  const maxTemp = config.maxTemp || 30
  const list = []

  // SmartIR profiles can have a standalone 'off' command that isn't in the modes
  if (hasOffCommand && !modes.includes('off')) {
    list.push(offCommand('Turn device off (standalone command)'))
  }

  for (const mode of modes) {
    if (mode === 'off') {
      list.push(offCommand('Turn device off'))
      continue
    }
    for (const fanMode of config.fanModes || []) {
      for (const swingMode of orNone(config.swingModes)) {
        for (const presetMode of orNone(config.presetModes)) {
          for (let temp = minTemp; temp <= maxTemp; temp++) {
            list.push(stateCommand({ mode, temp, fanMode, swingMode, presetMode }))
          }
        }
      }
    }
  }
  return list
}

function offCommand(description) {
  return { key: 'off', label: 'Power Off', description, mode: 'off' }
}

function stateCommand({ mode, temp, fanMode, swingMode, presetMode }) {
  let key = `${mode}_${temp}_${fanMode}`
  let label = `${mode.toUpperCase()} ${temp}°C ${fanMode}`
  let description = `Mode: ${mode}, Temp: ${temp}°C, Fan: ${fanMode}`
  if (swingMode) {
    key += `_${swingMode}`
    label += ` ${swingMode}`
    description += `, Swing: ${swingMode}`
  }
  if (presetMode) {
    key += `_${presetMode}`
    label += ` [${presetMode}]`
    description += `, Preset: ${presetMode}`
  }
  return { key, label, description, mode, temp, fanMode, swingMode, presetMode }
}

const COLUMNS = [
  { field: 'mode', label: 'Mode' },
  { field: 'temp', label: 'Temp' },
  { field: 'fanMode', label: 'Fan' },
  { field: 'swingMode', label: 'Swing' },
  { field: 'presetMode', label: 'Preset' }
]

// Table columns that apply to this AC, each with its distinct values.
// Temperatures are ascending; other values keep the order set in the profile.
export function getClimateColumns(commands) {
  return COLUMNS.map(column => {
    const values = [...new Set(commands.map(cmd => cmd[column.field]).filter(v => v != null))]
    if (column.field === 'temp') values.sort((a, b) => a - b)
    return { ...column, values }
  }).filter(column => column.values.length > 0)
}

// filters: { field: value }, where '' means any value.
export function filterCommands(commands, filters) {
  const active = Object.entries(filters).filter(([, value]) => value !== '')
  return commands.filter(cmd => active.every(([field, value]) => cmd[field] === value))
}

// Sorts by the column's value order (low, medium, high rather than alphabetical).
// Ties keep learning order, and commands without a value (Power Off) go last.
export function sortCommands(commands, columns, { field, descending }) {
  const column = columns.find(c => c.field === field)
  if (!column) return commands
  const rank = new Map(column.values.map((value, index) => [value, index]))
  const direction = descending ? -1 : 1
  return [...commands].sort((a, b) => {
    const rankA = rank.get(a[field])
    const rankB = rank.get(b[field])
    if (rankA === rankB) return 0
    if (rankA === undefined) return 1
    if (rankB === undefined) return -1
    return (rankA - rankB) * direction
  })
}
