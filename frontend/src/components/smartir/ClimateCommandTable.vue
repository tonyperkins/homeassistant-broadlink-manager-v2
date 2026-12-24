<template>
  <div class="table-section">
    <div class="filters">
      <label v-for="column in columns" :key="column.field">
        {{ column.label }}
        <select :value="filters[column.field]" @change="setFilter(column, $event.target.selectedIndex)">
          <option value="">All</option>
          <option v-for="value in column.values" :key="value" :value="value">
            {{ formatValue(column.field, value) }}
          </option>
        </select>
      </label>
      <button v-if="hasFilters" type="button" class="reset-btn" @click="resetFilters">
        <i class="mdi mdi-filter-off"></i> Reset
      </button>
      <span class="row-count">{{ rows.length }} shown</span>
    </div>

    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th v-for="column in columns" :key="column.field" :aria-sort="ariaSort(column.field)">
              <button type="button" class="sort-btn" @click="toggleSort(column.field)">
                {{ column.label }}
                <i class="mdi" :class="sortIcon(column.field)"></i>
              </button>
            </th>
            <th>Status</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="cmd in rows"
            :key="cmd.key"
            :class="{ learned: commands[cmd.key], learning: learningCommand === cmd.key }"
          >
            <td v-for="column in columns" :key="column.field">
              {{ formatValue(column.field, cmd[column.field]) }}
            </td>
            <td>
              <span v-if="commands[cmd.key] === 'pending'" class="status pending">
                <i class="mdi mdi-clock-outline"></i> Pending
              </span>
              <span v-else-if="commands[cmd.key]" class="status learned">
                <i class="mdi mdi-check-circle"></i> Learned
              </span>
              <span v-else class="status">Not learned</span>
            </td>
            <td>
              <div class="actions">
                <template v-if="commands[cmd.key]">
                  <button
                    type="button"
                    class="action-btn"
                    title="Test command"
                    :aria-label="`Test ${cmd.label}`"
                    :disabled="testingCommand === cmd.key || commands[cmd.key] === 'pending'"
                    @click="$emit('test', cmd.key)"
                  >
                    <i class="mdi mdi-play" :class="{ 'mdi-spin': testingCommand === cmd.key }"></i>
                  </button>
                  <button
                    type="button"
                    class="action-btn danger"
                    title="Delete and re-learn"
                    :aria-label="`Delete ${cmd.label}`"
                    @click="$emit('delete', cmd.key)"
                  >
                    <i class="mdi mdi-delete"></i>
                  </button>
                </template>
                <button
                  v-else
                  type="button"
                  class="action-btn learn"
                  :aria-label="`Learn ${cmd.label}`"
                  :disabled="learningCommand !== null"
                  @click="$emit('learn', cmd)"
                >
                  <i class="mdi mdi-radio-tower"></i>
                  {{ learningCommand === cmd.key ? 'Listening...' : 'Learn' }}
                </button>
              </div>
            </td>
          </tr>
          <tr v-if="rows.length === 0">
            <td class="empty" :colspan="columns.length + 2">No commands match these filters</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  // Commands to show, already filtered and sorted
  rows: { type: Array, required: true },
  columns: { type: Array, required: true },
  // Learned codes by command key
  commands: { type: Object, required: true },
  learningCommand: { type: String, default: null },
  testingCommand: { type: String, default: null },
  filters: { type: Object, required: true },
  sort: { type: Object, required: true }
})

const emit = defineEmits(['update:filters', 'update:sort', 'learn', 'test', 'delete'])

const hasFilters = computed(() => Object.values(props.filters).some(value => value !== ''))

function formatValue(field, value) {
  if (value == null) return '—'
  if (field === 'temp') return `${value}°C`
  return field === 'mode' ? value.toUpperCase() : value
}

// Index 0 is "All". Reading from column.values keeps temperatures as numbers.
function setFilter(column, index) {
  const value = index === 0 ? '' : column.values[index - 1]
  emit('update:filters', { ...props.filters, [column.field]: value })
}

function resetFilters() {
  emit('update:filters', Object.fromEntries(Object.keys(props.filters).map(field => [field, ''])))
}

// Ascending, then descending, then back to learning order
function toggleSort(field) {
  if (props.sort.field !== field) emit('update:sort', { field, descending: false })
  else if (!props.sort.descending) emit('update:sort', { field, descending: true })
  else emit('update:sort', { field: '', descending: false })
}

function ariaSort(field) {
  if (props.sort.field !== field) return 'none'
  return props.sort.descending ? 'descending' : 'ascending'
}

function sortIcon(field) {
  if (props.sort.field !== field) return 'mdi-unfold-more-horizontal'
  return props.sort.descending ? 'mdi-arrow-down' : 'mdi-arrow-up'
}
</script>

<style scoped>
.table-section {
  margin-bottom: 24px;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
  margin-bottom: 12px;
}

.filters label {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  font-weight: 600;
  color: var(--ha-text-secondary-color);
}

.filters select {
  min-width: 90px;
  padding: 6px 8px;
  background: var(--ha-card-background);
  border: 1px solid var(--ha-border-color);
  border-radius: 6px;
  color: var(--ha-text-primary-color);
  font-size: 13px;
}

.row-count {
  margin-left: auto;
  padding: 7px 0;
  font-size: 13px;
  color: var(--ha-text-secondary-color);
}

.table-scroll {
  max-height: 400px;
  overflow: auto;
  border: 1px solid var(--ha-border-color);
  border-radius: 8px;
}

/* Collapsed borders don't move with a sticky header */
table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 14px;
  color: var(--ha-text-primary-color);
}

th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 10px 12px;
  text-align: left;
  font-size: 13px;
  font-weight: 600;
  background: var(--ha-card-background);
  border-bottom: 2px solid var(--ha-border-color);
}

td {
  padding: 6px 12px;
  white-space: nowrap;
  border-bottom: 1px solid var(--ha-border-color);
}

tbody tr:last-child td {
  border-bottom: none;
}

tr.learned td {
  background: rgba(76, 175, 80, 0.05);
}

tr.learning td {
  background: rgba(3, 169, 244, 0.15);
}

.empty {
  padding: 24px;
  text-align: center;
  color: var(--ha-text-secondary-color);
}

.sort-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0;
  background: none;
  border: none;
  color: inherit;
  font: inherit;
  cursor: pointer;
}

.status {
  color: var(--ha-text-secondary-color);
}

.status.learned {
  color: #4caf50;
}

.status.pending {
  color: #ff9800;
}

.actions {
  display: flex;
  gap: 6px;
}

.action-btn,
.reset-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 5px 10px;
  background: var(--ha-card-background);
  border: 1px solid var(--ha-border-color);
  border-radius: 6px;
  color: var(--ha-text-primary-color);
  font-size: 13px;
  cursor: pointer;
}

.action-btn.learn,
.action-btn:hover:not(:disabled) {
  background: var(--ha-primary-color);
  border-color: var(--ha-primary-color);
  color: white;
}

.action-btn.danger:hover:not(:disabled) {
  background: var(--ha-error-color);
  border-color: var(--ha-error-color);
}

.action-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
