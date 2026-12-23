// Home Assistant serves every ingress add-on from the same origin, so they all
// share one localStorage. Zigbee2MQTT also uses the plain "theme" key (#63).
export const THEME_KEY = 'broadlink_manager_theme'

const THEMES = ['light', 'medium', 'dark']

export function saveTheme(theme, storage = localStorage) {
  storage.setItem(THEME_KEY, theme)
}

export function loadTheme(storage = localStorage) {
  const saved = storage.getItem(THEME_KEY)
  if (THEMES.includes(saved)) return saved

  // Migrate from the older keys. Never write to or remove them: "theme" may
  // belong to another add-on. (Zigbee2MQTT stores its value JSON-quoted, so its
  // themes don't match here.)
  const shared = storage.getItem('theme')
  let theme = 'light'
  if (THEMES.includes(shared)) theme = shared
  else if (storage.getItem('darkMode') === 'true') theme = 'dark'

  saveTheme(theme, storage)
  return theme
}
