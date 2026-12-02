<template>
  <div class="modal-overlay" @click.self="$emit('cancel')">
    <div class="modal-content">
      <div class="modal-header">
        <h2>{{ isSmartIR ? 'Commands for' : 'Learn Commands for' }} {{ device.name }}</h2>
        <button @click="$emit('cancel')" class="close-btn">
          <i class="mdi mdi-close"></i>
        </button>
      </div>

      <div class="modal-body">
        <!-- SmartIR Info Message -->
        <div v-if="isSmartIR" class="smartir-info">
          <i class="mdi mdi-information"></i>
          <div>
            <h3>SmartIR Device</h3>
            <p>This device uses SmartIR code file <strong>{{ device.device_code }}</strong>. Commands are pre-configured and cannot be learned.</p>
            <p v-if="device.entity_type === 'climate'" class="climate-note">
              <i class="mdi mdi-alert-circle-outline"></i>
              <strong>Note:</strong> Climate device commands are temperature-based. Testing individual modes may not work as expected. Use the Home Assistant climate card to control your device.
            </p>
          </div>
        </div>

        <form v-else ref="commandForm" @submit.prevent="startLearning">
          <!-- Broadlink Device (Read-only) -->
          <div class="form-group">
            <label for="broadlink-entity">Broadlink Device</label>
            <input
              id="broadlink-entity"
              :value="broadlinkFriendlyName"
              type="text"
              readonly
              disabled
            />
            <small>Commands will be learned using this device. To change it, edit the device.</small>
          </div>

        <!-- Command Type -->
        <div class="form-group">
          <label>Command Type</label>
          <div class="radio-card-group">
            <label class="radio-card" :class="{ active: commandType === 'ir', disabled: learning }">
              <input type="radio" v-model="commandType" value="ir" :disabled="learning" />
              <i class="mdi radio-indicator" :class="commandType === 'ir' ? 'mdi-radiobox-marked' : 'mdi-radiobox-blank'"></i>
              <i class="mdi mdi-remote card-icon"></i>
              <span class="card-text">IR (Infrared)</span>
            </label>
            <label class="radio-card" :class="{ active: commandType === 'rf', disabled: learning }">
              <input type="radio" v-model="commandType" value="rf" :disabled="learning" />
              <i class="mdi radio-indicator" :class="commandType === 'rf' ? 'mdi-radiobox-marked' : 'mdi-radiobox-blank'"></i>
              <i class="mdi mdi-radio-tower card-icon"></i>
              <span class="card-text">RF (Radio Frequency)</span>
            </label>
          </div>
        </div>

        <!-- RF Frequency Override (shown only for RF type) -->
        <div v-if="commandType === 'rf'" class="form-group rf-frequency-group">
          <label for="rf-frequency">
            RF Frequency Override
            <button type="button" class="help-btn" @click="showRfFrequencyHelp = !showRfFrequencyHelp" title="Learn more">
              <i class="mdi mdi-help-circle-outline"></i>
            </button>
          </label>
          <div class="input-group">
            <input
              id="rf-frequency"
              v-model="rfFrequencyInput"
              type="number"
              step="0.01"
              min="300"
              max="960"
              placeholder="Auto-detect (leave blank)"
              :disabled="learning"
              class="form-control"
            />
            <span class="input-group-text">MHz</span>
          </div>
          <small v-if="showRfFrequencyHelp" class="text-muted help-text">
            <strong>Fixed Frequency Learning:</strong> Skip frequency sweep and learn at a specific frequency.
            Uses direct device communication for real-time progress and faster learning.
            Common frequencies: 433.92 MHz (EU/Asia), 315 MHz (North America), 434 MHz (some remotes).
          </small>
          <small v-if="rfFrequencyInput" class="text-muted">
            <i class="mdi mdi-wifi"></i>
            Direct mode enabled - Real-time progress via direct device connection
          </small>
        </div>

        <!-- Learning Method -->
        <div class="form-group">
          <label>
            Learning Method
            <button type="button" class="help-btn" @click="showLegacyHelp = !showLegacyHelp" title="Learn more">
              <i class="mdi mdi-help-circle-outline"></i>
            </button>
          </label>
          <div class="radio-card-group">
            <label class="radio-card" :class="{ active: !useLegacyLearning, disabled: learning }">
              <input type="radio" :checked="!useLegacyLearning" @change="useLegacyLearning = false" :disabled="learning" />
              <i class="mdi radio-indicator" :class="!useLegacyLearning ? 'mdi-radiobox-marked' : 'mdi-radiobox-blank'"></i>
              <i class="mdi mdi-rocket card-icon"></i>
              <span class="card-text">Direct (Recommended)</span>
            </label>
            <label class="radio-card" :class="{ active: useLegacyLearning, disabled: learning }">
              <input type="radio" :checked="useLegacyLearning" @change="useLegacyLearning = true" :disabled="learning" />
              <i class="mdi radio-indicator" :class="useLegacyLearning ? 'mdi-radiobox-marked' : 'mdi-radiobox-blank'"></i>
              <i class="mdi mdi-history card-icon"></i>
              <span class="card-text">Legacy</span>
            </label>
          </div>
          <div v-if="showLegacyHelp" class="help-box">
            <h4>Learning Methods</h4>
            <ul>
              <li><strong>Direct (Recommended):</strong> Communicates directly with the device for faster, real-time progress. Requires network access (host_network mode).</li>
              <li><strong>Legacy:</strong> Uses Home Assistant's built-in Broadlink integration with notification-based progress. Works without network access but has slower progress updates.</li>
            </ul>
          </div>
        </div>

        <!-- Save Destination -->
        <div class="form-group">
          <label>
            Save Destination
            <button type="button" class="help-btn" @click="showSaveDestinationHelp = !showSaveDestinationHelp" title="Learn more">
              <i class="mdi mdi-help-circle-outline"></i>
            </button>
          </label>
          <div class="radio-card-group">
            <label class="radio-card" :class="{ active: saveDestination === 'manager_only', disabled: learning }">
              <input type="radio" v-model="saveDestination" value="manager_only" :disabled="learning" />
              <i class="mdi radio-indicator" :class="saveDestination === 'manager_only' ? 'mdi-radiobox-marked' : 'mdi-radiobox-blank'"></i>
              <i class="mdi mdi-application card-icon"></i>
              <span class="card-text">Broadlink Manager</span>
            </label>
            <label class="radio-card" :class="{ active: saveDestination === 'integration_only', disabled: learning }">
              <input type="radio" v-model="saveDestination" value="integration_only" :disabled="learning" />
              <i class="mdi radio-indicator" :class="saveDestination === 'integration_only' ? 'mdi-radiobox-marked' : 'mdi-radiobox-blank'"></i>
              <i class="mdi mdi-home-assistant card-icon"></i>
              <span class="card-text">HA Broadlink</span>
            </label>
            <label class="radio-card" :class="{ active: saveDestination === 'both', disabled: learning }">
              <input type="radio" v-model="saveDestination" value="both" :disabled="learning" />
              <i class="mdi radio-indicator" :class="saveDestination === 'both' ? 'mdi-radiobox-marked' : 'mdi-radiobox-blank'"></i>
              <i class="mdi mdi-swap-horizontal card-icon"></i>
              <span class="card-text">Both</span>
            </label>
          </div>
          <div v-if="showSaveDestinationHelp" class="help-box">
            <h4>Save Destination Options</h4>
            <ul>
              <li><strong>Broadlink Manager (Recommended):</strong> Commands are saved only in this app's database (devices.json). This gives you full control and makes commands portable. The Broadlink Integration won't see these commands.</li>
              <li><strong>HA Broadlink:</strong> Commands are saved only in Home Assistant's Broadlink Integration storage. This app won't track these commands, but they'll be available to the Broadlink Integration's remote.send_command service.</li>
              <li><strong>Both:</strong> Commands are saved in both places. Use this if you want commands available in both this app and the Broadlink Integration.</li>
            </ul>
          </div>
        </div>

        <!-- Import Command Section -->
        <div class="form-group">
          <label>
            Or Import Existing Code
            <button type="button" class="help-btn" @click="showImportHelp = !showImportHelp" title="Learn more">
              <i class="mdi mdi-help-circle-outline"></i>
            </button>
          </label>
          <div v-if="showImportHelp" class="help-box">
            <p>If you already have the RF/IR code, paste it here instead of learning it.</p>
            <p>The code should be in base64 format (e.g., <code>JgBQAAABH5ASEhI1...</code>)</p>
          </div>
          <textarea
            v-model="pastedCommandData"
            placeholder="Paste base64 encoded command code here..."
            rows="3"
            :disabled="learning || importing"
            class="command-paste-input"
            @input="clearPasteValidation"
          ></textarea>
        </div>

        <!-- Command Name Input (placed near action buttons to minimize scrolling) -->
        <div class="form-group">
          <label for="command-name">Command Name *</label>
          <select
            id="command-name"
            ref="commandSelect"
            v-model="commandName"
            :disabled="learning"
            required
            @change="clearCommandValidation"
          >
            <option value="">-- Select or type command --</option>
            <optgroup label="Suggested Commands">
              <option v-for="cmd in suggestedCommands" :key="cmd" :value="cmd">
                {{ cmd }}
              </option>
            </optgroup>
            <optgroup v-if="otherDeviceCommands.length" label="From Your Other Devices">
              <option v-for="cmd in otherDeviceCommands" :key="cmd" :value="cmd">
                {{ cmd }}
              </option>
            </optgroup>
            <option value="__custom__">Custom command...</option>
          </select>
          <input
            v-if="commandName === '__custom__'"
            ref="customCommandInput"
            v-model="customCommandName"
            type="text"
            placeholder="Enter custom command name"
            :disabled="learning"
            required
            class="custom-command-input"
            @input="clearCustomCommandValidation"
          />
          <small>Select a suggested command for {{ device.entity_type || 'this device' }}, or enter a custom one.</small>
        </div>

        <!-- Action Buttons -->
        <div class="learn-action">
          <button 
            type="submit"
            class="btn btn-primary btn-large" 
            :disabled="learning || importing"
          >
            <i v-if="learning" class="mdi mdi-loading mdi-spin"></i>
            <i v-else class="mdi mdi-remote-tv"></i>
            {{ learning ? 'Learning...' : 'Learn Command' }}
          </button>
          <button
            type="button"
            @click="importCommand"
            class="btn btn-secondary btn-large"
            :disabled="learning || importing"
          >
            <i v-if="importing" class="mdi mdi-loading mdi-spin"></i>
            <i v-else class="mdi mdi-import"></i>
            {{ importing ? 'Importing...' : 'Import Code' }}
          </button>
        </div>

        <!-- Learning Status -->
        <div v-if="learning" class="learning-status">
          <i class="mdi mdi-loading mdi-spin"></i>
          
          <!-- Preparing Phase -->
          <div v-if="learningPhase === 'preparing'">
            <p><strong>Preparing device...</strong></p>
            <small>Connecting and authenticating with Broadlink device (this takes a few seconds)</small>
          </div>
          
          <!-- IR Learning Instructions -->
          <div v-else-if="commandType === 'ir'">
            <p><strong>Ready!</strong> Point your remote at the Broadlink device and press the button...</p>
            <small>This may take up to 30 seconds</small>
          </div>
          
          <!-- RF Fixed Frequency Learning (real-time SSE status) -->
          <div v-else-if="commandType === 'rf' && rfFrequencyInput">
            <p><strong>Direct Communication Mode</strong></p>
            <p><strong>Fixed frequency {{ rfFrequencyInput }} MHz</strong></p>
            <p v-if="learningStatusMessage">{{ learningStatusMessage }}</p>
            <small v-else>
              <i class="mdi mdi-wifi"></i>
              Connected directly to device - Press your remote button now...
            </small>
          </div>

          <!-- RF Auto-detect Learning Instructions -->
          <div v-else-if="commandType === 'rf'">
            <p v-if="!useLegacyLearning"><strong>Direct Communication Mode</strong></p>
            <p><strong>Learning RF command...</strong></p>
            <p v-if="learningStatusMessage">{{ learningStatusMessage }}</p>
            <small v-if="!useLegacyLearning">
              <i class="mdi mdi-wifi"></i>
              Connected directly to device - Auto-detecting frequency...
            </small>
            <small v-else>Check Home Assistant notifications (🔔) for instructions</small>
          </div>
        </div>

        <!-- Result Message -->
        <!-- Test command success is shown inline on the command row -->
        <!-- Hide success during learning to prevent showing old success message -->
        <div v-if="resultMessage && resultType === 'success' && !resultMessage.includes('sent successfully') && !learning" class="result-message success">
          <i class="mdi mdi-check-circle"></i>
          <p>{{ resultMessage }}</p>
        </div>
        <div v-if="resultMessage && resultType === 'error' && !learning" class="result-message error">
          <i class="mdi mdi-alert-circle"></i>
          <p>{{ resultMessage }}</p>
        </div>
        <div v-if="resultMessage && resultType === 'warning'" class="result-message warning">
          <i class="mdi mdi-alert"></i>
          <p>{{ resultMessage }}</p>
        </div>
        </form>

        <!-- Section Divider -->
        <div v-if="learnedCommands.length > 0 || untrackedCommands.length > 0" class="section-divider"></div>

        <!-- Loading Commands -->
        <div v-if="loadingCommands" class="loading-commands">
          <div class="loading-spinner">
            <i class="mdi mdi-loading mdi-spin"></i>
            <p>Loading commands...</p>
          </div>
        </div>

        <!-- Hidden file input for JSON import -->
        <input
          ref="importFileInput"
          type="file"
          accept=".json,application/json"
          style="display: none"
          @change="handleImportFile"
        />

        <!-- Learned Commands List -->
        <div v-if="learnedCommands.length > 0" class="learned-commands">
          <div class="commands-header">
            <h3>Tracked Commands ({{ learnedCommands.length }})</h3>
            <div class="commands-header-actions">
              <button
                type="button"
                @click="exportCommands"
                class="icon-btn"
                title="Export commands as JSON"
                :disabled="learnedCommands.length === 0"
              >
                <i class="mdi mdi-download"></i>
              </button>
              <button
                type="button"
                @click="triggerImportFile"
                class="icon-btn"
                title="Import commands from JSON"
              >
                <i class="mdi mdi-upload"></i>
              </button>
              <button
                type="button"
                @click="loadLearnedCommands(true)"
                class="icon-btn refresh-btn"
                title="Refresh commands"
                :disabled="loadingCommands"
              >
                <i class="mdi mdi-refresh" :class="{ 'mdi-spin': loadingCommands }"></i>
              </button>
            </div>
          </div>
          <div class="command-list">
            <div v-for="cmd in learnedCommands" :key="cmd.name" class="command-item" :class="{ 'error-state': cmd.hasError, 'pending-state': cmd.isPending }">
              <div class="command-info">
                <span class="command-name">{{ cmd.label || cmd.name }}</span>
              </div>
              
              <!-- Right-aligned icons and buttons -->
              <div class="command-right">
                <!-- Status icon - checkmark, error, or pending -->
                <i 
                  v-if="cmd.hasError"
                  class="mdi mdi-alert-circle error-icon" 
                  title="Error: Command failed to learn. Delete and try again."
                ></i>
                <i 
                  v-else-if="cmd.isPending"
                  class="mdi mdi-clock-outline pending-icon" 
                  title="Pending: Waiting for code from storage..."
                ></i>
                <i 
                  v-else
                  class="mdi mdi-check-circle learned-icon" 
                  :title="`Learned (${(cmd.type || 'ir').toUpperCase()})`"
                ></i>
                
                <!-- Command type badge -->
                <span class="command-type-badge" :class="cmd.type || 'ir'">
                  {{ (cmd.type || 'ir').toUpperCase() }}
                </span>
                
                <!-- Action buttons -->
                <div class="command-actions">
                  <button
                    type="button"
                    @click="copyCommandCode(cmd.name)"
                    class="icon-btn"
                    :title="cmd.hasError ? 'Cannot copy - command failed to learn' : cmd.isPending ? 'Cannot copy - waiting for code' : 'Copy base64 code to clipboard'"
                    :disabled="cmd.hasError || cmd.isPending"
                  >
                    <i class="mdi" :class="copiedCommand === cmd.name ? 'mdi-check' : 'mdi-content-copy'"></i>
                  </button>
                  <button 
                    type="button" 
                    @click="testCommand(cmd.name)" 
                    class="icon-btn" 
                    :title="cmd.hasError ? 'Cannot test - command failed to learn' : cmd.isPending ? 'Cannot test - waiting for code' : 'Test command'" 
                    :disabled="testingCommand === cmd.name || cmd.hasError || cmd.isPending"
                  >
                    <i class="mdi mdi-play" :class="{ 'mdi-spin': testingCommand === cmd.name }"></i>
                  </button>
                  <button
                    type="button"
                    @click="startRenameCommand(cmd.name)"
                    class="icon-btn"
                    :title="cmd.hasError ? 'Cannot rename - command failed to learn' : cmd.isPending ? 'Cannot rename - waiting for code' : 'Rename command'"
                    :disabled="cmd.hasError || cmd.isPending"
                  >
                    <i class="mdi mdi-pencil"></i>
                  </button>
                  <button
                    type="button"
                    @click="startRepeatEdit(cmd.name)"
                    class="icon-btn"
                    :title="cmd.hasError ? 'Cannot edit repeats - command failed to learn' : cmd.isPending ? 'Cannot edit repeats - waiting for code' : 'Edit repeat count (held-button devices)'"
                    :disabled="cmd.hasError || cmd.isPending"
                  >
                    <i class="mdi mdi-repeat"></i>
                  </button>
                  <button type="button" @click="deleteCommand(cmd.name)" class="icon-btn danger" :title="cmd.hasError ? 'Delete and re-learn' : 'Delete command'">
                    <i class="mdi mdi-delete"></i>
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <!-- Untracked Commands -->
        <div v-if="untrackedCommands.length > 0" class="untracked-commands">
          <h3>
            <i class="mdi mdi-alert"></i>
            Untracked Commands ({{ untrackedCommands.length }})
          </h3>
          <p class="untracked-info">
            These commands exist in Broadlink storage but are not tracked in this device.
          </p>
          <div class="command-list">
            <div v-for="cmd in untrackedCommands" :key="cmd" class="command-item untracked">
              <span class="command-name">{{ cmd }}</span>
              <button 
                type="button" 
                @click="importSingleCommand(cmd)" 
                class="btn-icon" 
                title="Import this command"
              >
                <i class="mdi mdi-import"></i>
              </button>
            </div>
          </div><br></br>
          <button type="button" @click="importUntrackedCommands" class="btn btn-secondary">
            <i class="mdi mdi-import"></i>
            Import All Untracked Commands
          </button>
        </div>

        <!-- Import JSON button when no commands exist at all -->
        <div v-if="!isSmartIR && learnedCommands.length === 0 && untrackedCommands.length === 0 && !loadingCommands" class="no-commands-import">
          <button
            type="button"
            @click="triggerImportFile"
            class="btn btn-secondary btn-sm"
            title="Import commands from a JSON file"
          >
            <i class="mdi mdi-upload"></i>
            Import JSON
          </button>
        </div>
      </div>

      <div class="modal-footer">
        <button type="button" @click="$emit('cancel')" class="btn btn-secondary" :disabled="learning">
          Close
        </button>
      </div>
    </div>

    <!-- Delete Command Confirmation -->
    <ConfirmDialog
      :isOpen="showDeleteConfirm"
      :title="'Delete Command?'"
      :message="`Delete command '${commandToDelete}' from Broadlink Manager?`"
      checkboxLabel="Also delete from Broadlink Integration storage"
      confirmText="Delete"
      cancelText="Cancel"
      :dangerMode="true"
      @confirm="handleDeleteConfirm"
      @cancel="cancelDeleteCommand"
    />

    <!-- Import Commands Confirmation -->
    <ConfirmDialog
      :isOpen="showImportConfirm"
      :title="'Import Commands?'"
      :message="`Import ${untrackedCommands.length} untracked command${untrackedCommands.length > 1 ? 's' : ''} into this device?`"
      confirmText="Import"
      cancelText="Cancel"
      @confirm="handleImportConfirm"
      @cancel="showImportConfirm = false"
    />

    <!-- Rename Command Dialog -->
    <div v-if="showRenameDialog" class="rename-overlay" @click.self="cancelRenameCommand">
      <div class="rename-dialog">
        <div class="rename-header">
          <h3><i class="mdi mdi-pencil"></i> Rename Command</h3>
        </div>
        <div class="rename-body">
          <p class="rename-message">
            Rename <strong>{{ commandToRename }}</strong> on this device.
            The learned code is kept as-is — no relearning needed.
          </p>
          <div class="rename-form-group">
            <label for="rename-command-input">New Command Name *</label>
            <input
              id="rename-command-input"
              ref="renameInputRef"
              v-model="renameInput"
              type="text"
              :disabled="renaming"
              @keyup.enter="handleRenameConfirm"
              @keyup.esc="cancelRenameCommand"
              @input="renameError = ''"
            />
            <small v-if="renameError" class="rename-error">{{ renameError }}</small>
            <small v-else class="rename-hint">Letters, numbers, underscores, and dashes</small>
          </div>
        </div>
        <div class="rename-footer">
          <button type="button" class="btn btn-secondary" @click="cancelRenameCommand" :disabled="renaming">
            Cancel
          </button>
          <button type="button" class="btn btn-primary" @click="handleRenameConfirm" :disabled="renaming || !renameInput.trim()">
            <i v-if="renaming" class="mdi mdi-loading mdi-spin"></i>
            <template v-else>Save</template>
          </button>
        </div>
      </div>
    </div>

    <!-- Edit Repeat Count Dialog -->
    <div v-if="showRepeatDialog" class="rename-overlay" @click.self="cancelRepeatEdit">
      <div class="rename-dialog">
        <div class="rename-header">
          <h3><i class="mdi mdi-repeat"></i> Edit Repeat Count</h3>
        </div>
        <div class="rename-body">
          <p class="rename-message">
            How many extra times the Broadlink re-transmits the
            <strong>{{ commandToRepeat }}</strong> code, back-to-back with no gaps.
          </p>
          <div class="rename-form-group">
            <label for="repeat-count-input">Repeat count (0-255)</label>
            <input
              id="repeat-count-input"
              ref="repeatInputRef"
              v-model.number="repeatInput"
              type="number"
              min="0"
              max="255"
              step="1"
              :disabled="savingRepeat || loadingRepeat"
              @keyup.enter="handleRepeatConfirm"
              @keyup.esc="cancelRepeatEdit"
              @input="repeatError = ''"
            />
            <small v-if="repeatError" class="rename-error">{{ repeatError }}</small>
            <small v-else-if="loadingRepeat" class="rename-hint">Loading current repeat count...</small>
            <small v-else class="rename-hint">
              Raise this for devices that need a held button (TV lifts, RF motors) so a
              single send transmits continuously. Regenerate entities afterwards to apply in
              Home Assistant.
            </small>
          </div>
        </div>
        <div class="rename-footer">
          <button type="button" class="btn btn-secondary" @click="cancelRepeatEdit" :disabled="savingRepeat">
            Cancel
          </button>
          <button type="button" class="btn btn-primary" @click="handleRepeatConfirm" :disabled="savingRepeat || loadingRepeat || repeatInput === '' || repeatInput === null">
            <i v-if="savingRepeat" class="mdi mdi-loading mdi-spin"></i>
            <template v-else>Save</template>
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch, nextTick } from 'vue'
import api from '@/services/api'
import ConfirmDialog from '../common/ConfirmDialog.vue'
import { copyToClipboard, downloadFile } from '@/utils/clipboard'
import { useDeviceStore } from '@/stores/devices'
import { getOtherDeviceCommands } from '@/utils/commandSuggestions'
import { parseDirectLearningStream, extractErrorMessage } from '@/utils/directLearningStream'

const props = defineProps({
  device: {
    type: Object,
    required: true
  }
})

const emit = defineEmits(['cancel', 'learned'])

const deviceStore = useDeviceStore()

const broadlinkDevices = ref([])
const selectedBroadlink = ref('')
const commandName = ref('')
const customCommandName = ref('')
const commandType = ref('ir')
const rfFrequencyInput = ref('')
const showRfFrequencyHelp = ref(false)
const useLegacyLearning = ref(false)
const showLegacyHelp = ref(false)
const saveDestination = ref('manager_only') // manager_only, integration_only, both
const showSaveDestinationHelp = ref(false)
const showImportHelp = ref(false)
const pastedCommandData = ref('')
const importing = ref(false)
const learning = ref(false)
const learningPhase = ref('') // 'preparing', 'ready', 'learning', 'captured', or ''
const learningStatusMessage = ref('') // Real-time status message from backend
const resultMessage = ref('')
const resultType = ref('success')
const learnedCommands = ref([])
const untrackedCommands = ref([])
const loadingCommands = ref(false)
const showDeleteConfirm = ref(false)
const commandToDelete = ref('')
const showImportConfirm = ref(false)
const showRenameDialog = ref(false)
const commandToRename = ref('')
const renameInput = ref('')
const renameError = ref('')
const renaming = ref(false)
const renameInputRef = ref(null)
const showRepeatDialog = ref(false)
const commandToRepeat = ref('')
const repeatInput = ref(0)
const repeatError = ref('')
const repeatInputRef = ref(null)
const loadingRepeat = ref(false)
const savingRepeat = ref(false)
const commandSelect = ref(null)
const customCommandInput = ref(null)
const commandForm = ref(null)
const testedCommand = ref('') // Track which command was just tested
const testingCommand = ref('') // Track which command is currently being tested
const copiedCommand = ref('') // Track which command was just copied
const importFileInput = ref(null)
const importingJson = ref(false)

const isSmartIR = computed(() => {
  return props.device.device_type === 'smartir'
})

const canLearn = computed(() => {
  // SmartIR devices can't learn commands
  if (isSmartIR.value) return false
  
  const actualCommand = commandName.value === '__custom__' ? customCommandName.value : commandName.value
  return selectedBroadlink.value && actualCommand.trim()
})

const canImport = computed(() => {
  // Can import if we have a command name and pasted data
  if (isSmartIR.value) return false
  
  const actualCommand = commandName.value === '__custom__' ? customCommandName.value : commandName.value
  return actualCommand.trim() && pastedCommandData.value.trim()
})

const clearCommandValidation = () => {
  if (commandSelect.value) {
    commandSelect.value.setCustomValidity('')
  }
}

const clearCustomCommandValidation = () => {
  if (customCommandInput.value) {
    customCommandInput.value.setCustomValidity('')
  }
}

const clearPasteValidation = () => {
  const textarea = commandForm.value?.querySelector('.command-paste-input')
  if (textarea) {
    textarea.setCustomValidity('')
  }
}

const broadlinkFriendlyName = computed(() => {
  const device = broadlinkDevices.value.find(d => d.entity_id === selectedBroadlink.value)
  return device ? (device.name || device.entity_id) : selectedBroadlink.value
})

// Command suggestions based on entity type
// Based on Home Assistant template platforms and universal media player
const ENTITY_COMMANDS = {
  light: [
    'turn_on', 'turn_off', 'toggle',
    'brightness_up', 'brightness_down',
    'dim', 'bright'
  ],
  fan: [
    'turn_on', 'turn_off', 'toggle',
    'speed_low', 'speed_medium', 'speed_high',
    'speed_1', 'speed_2', 'speed_3', 'speed_4', 'speed_5',
    'oscillate_on', 'oscillate_off',
    'direction_forward', 'direction_reverse'
  ],
  switch: [
    'turn_on', 'turn_off', 'toggle'
  ],
  media_player: [
    // Universal media player commands
    'turn_on', 'turn_off', 'toggle',
    'volume_up', 'volume_down', 'volume_mute',
    'play', 'pause', 'stop', 'play_pause',
    'next_track', 'previous_track',
    'channel_up', 'channel_down',
    'source_hdmi1', 'source_hdmi2', 'source_hdmi3',
    'source_tv', 'source_aux', 'source_bluetooth',
    'menu', 'home', 'back', 'select',
    'arrow_up', 'arrow_down', 'arrow_left', 'arrow_right'
  ],
  cover: [
    'open', 'close', 'stop',
    'open_tilt', 'close_tilt',
    'position_0', 'position_25', 'position_50', 'position_75', 'position_100'
  ]
}

const suggestedCommands = computed(() => {
  const entityType = props.device.entity_type || 'switch'
  return ENTITY_COMMANDS[entityType] || ENTITY_COMMANDS.switch
})

// Command names learned on other devices of the same entity type
const otherDeviceCommands = computed(() => {
  return getOtherDeviceCommands(deviceStore.devices, props.device, suggestedCommands.value)
})

// Watch for device prop changes and reload commands
watch(() => props.device, async (newDevice, oldDevice) => {
  if (newDevice && oldDevice && newDevice.id === oldDevice.id) {
    // Same device but commands may have changed
    const newCommandCount = Object.keys(newDevice.commands || {}).length
    const oldCommandCount = Object.keys(oldDevice.commands || {}).length
    
    if (newCommandCount !== oldCommandCount) {
      console.log(`🔄 Device commands changed (${oldCommandCount} -> ${newCommandCount}), reloading...`)
      await loadLearnedCommands(true) // Force reload
    }
  }
}, { deep: true })

onMounted(async () => {
  await loadBroadlinkDevices()
  
  // Always fetch fresh commands from the API on mount for Broadlink devices
  // so commands resolved from 'pending' in the background aren't shown stale
  await loadLearnedCommands(!isSmartIR.value)
  
  // Load untracked commands from storage
  await loadUntrackedCommands()
  
  // Set custom validation messages
  if (commandSelect.value) {
    commandSelect.value.setCustomValidity('')
    commandSelect.value.oninvalid = () => {
      commandSelect.value.setCustomValidity('Command name is required')
    }
  }

  // Paste textarea validation is set dynamically in importCommand only
  
  // Pre-select broadlink device if set on device
  if (props.device.broadlink_entity) {
    selectedBroadlink.value = props.device.broadlink_entity
  }

  // Restore saved RF frequency from localStorage
  const savedFreq = localStorage.getItem('rf_frequency_override')
  if (savedFreq) {
    rfFrequencyInput.value = savedFreq
  }
})

// Watch for custom command input to appear and set validation
watch(commandName, async (newVal) => {
  if (newVal === '__custom__') {
    await nextTick()
    if (customCommandInput.value) {
      customCommandInput.value.setCustomValidity('')
      customCommandInput.value.oninvalid = () => {
        customCommandInput.value.setCustomValidity('Custom command name is required')
      }
    }
  }
})

// Save RF frequency to localStorage when changed
watch(rfFrequencyInput, (newVal) => {
  if (newVal) {
    localStorage.setItem('rf_frequency_override', newVal)
  } else {
    localStorage.removeItem('rf_frequency_override')
  }
})

const loadBroadlinkDevices = async () => {
  try {
    const response = await api.get('/api/broadlink/devices')
    broadlinkDevices.value = response.data.devices || []
  } catch (error) {
    console.error('Error loading Broadlink devices:', error)
  }
}

const loadLearnedCommands = async (forceReload = false) => {
  loadingCommands.value = true
  try {
    // If force reload, trigger backend polling check for pending commands
    if (forceReload && !isSmartIR.value) {
      try {
        await api.post('/api/commands/check-pending')
        console.log('🔄 Triggered backend polling check')
      } catch (error) {
        console.warn('⚠️ Could not trigger polling check:', error)
      }
    }
    
    if (isSmartIR.value) {
      // For SmartIR devices, load commands from the code file
      const response = await api.get('/api/smartir/codes/code', {
        params: {
          entity_type: props.device.entity_type,
          code_id: props.device.device_code
        }
      })
      
      if (response.data.success && response.data.code) {
        const commands = response.data.code.commands || {}
        const commandType = response.data.code.commandType || 'ir'  // Get type from profile
        
        // For climate devices, flatten temperature-based commands
        if (props.device.entity_type === 'climate') {
          const flatCommands = []
          
          for (const [mode, value] of Object.entries(commands)) {
            if (typeof value === 'string') {
              // Simple command (e.g., "off")
              flatCommands.push({ name: mode, type: commandType })
            } else if (typeof value === 'object' && value !== null) {
              // Temperature-based command (e.g., "cool": {"16": "code1", "17": "code2"})
              // Show all available temperatures
              const temps = Object.keys(value).sort((a, b) => parseInt(a) - parseInt(b))
              
              temps.forEach(temp => {
                flatCommands.push({ 
                  name: `${mode}_${temp}`, 
                  type: commandType,
                  label: `${mode.charAt(0).toUpperCase() + mode.slice(1)} ${temp}°C`
                })
              })
            }
          }
          
          learnedCommands.value = flatCommands
        } else {
          // For non-climate devices, use command names directly
          learnedCommands.value = Object.keys(commands).map(name => ({
            name,
            type: commandType
          }))
        }
      }
    } else {
      // For Broadlink devices, always fetch from API if forceReload is true (after sync)
      console.log('📋 Loading commands for device:', props.device)
      console.log('📋 Device ID:', props.device.id)
      console.log('📋 Force reload:', forceReload)
      
      if (forceReload && props.device.id) {
        // Force reload from API to get updated command types
        console.log('🔄 Force reloading commands from API after sync')
        try {
          const response = await api.get(`/api/commands/${props.device.id}`, {
            params: { _t: Date.now() }
          })
          const commands = response.data.commands || {}
          console.log('📦 Raw commands from API:', commands)

          // Keep the parent device store in sync so closing and reopening
          // Manage Commands never reverts resolved commands back to 'pending'
          deviceStore.updateDeviceCommands(props.device.id, commands)
          
          learnedCommands.value = Object.entries(commands).map(([name, data]) => {
            console.log(`  Command '${name}':`, data, `(type: ${typeof data})`)
            // Handle both string and object formats
            const cmdType = typeof data === 'object' && data !== null 
              ? (data.command_type || data.type || 'ir')
              : 'ir'
            const cmdData = typeof data === 'object' && data !== null ? data.data : data
            return {
              name,
              type: cmdType,
              data: cmdData,
              hasError: cmdData === 'error',
              isPending: cmdData === 'pending'
            }
          })
          console.log('📋 Reloaded commands:', learnedCommands.value)
        } catch (cmdError) {
          console.error('❌ Error loading commands:', cmdError)
          if (cmdError.response?.status === 404) {
            console.log('ℹ️ No commands found for device')
            learnedCommands.value = []
          } else {
            throw cmdError
          }
        }
      } else if (props.device.commands && Object.keys(props.device.commands).length > 0) {
        console.log('✅ Using commands from device object')
        learnedCommands.value = Object.entries(props.device.commands).map(([name, data]) => {
          const cmdData = data.data || data
          return {
            name,
            type: data.command_type || data.type || 'ir',
            data: cmdData,
            hasError: cmdData === 'error',
            isPending: cmdData === 'pending'
          }
        })
      } else if (props.device.commands !== undefined) {
        // Device has commands property but it's empty - no need to fetch
        console.log('ℹ️ Device has empty commands object - skipping API call')
        learnedCommands.value = []
      } else if (props.device.id) {
        // Commands property doesn't exist - try fetching from API
        console.log('🌐 Fetching commands from API for device ID:', props.device.id)
        try {
          const response = await api.get(`/api/commands/${props.device.id}`)
          const commands = response.data.commands || {}
          learnedCommands.value = Object.entries(commands).map(([name, data]) => ({
            name,
            type: data.command_type || data.type || 'ir'
          }))
        } catch (cmdError) {
          // 404 is expected for new devices with no commands yet
          if (cmdError.response?.status === 404) {
            console.log('ℹ️ No commands found for device (this is normal for new devices)')
            learnedCommands.value = []
          } else {
            throw cmdError // Re-throw unexpected errors
          }
        }
      } else {
        console.log('⚠️ No commands found and no device ID')
      }
      
      console.log('📋 Final learned commands:', learnedCommands.value)
    }
  } catch (error) {
    console.error('Error loading commands:', error)
  } finally {
    loadingCommands.value = false
  }
}

const importCommand = async () => {
  // Import a command by pasting its base64 code
  importing.value = true
  resultMessage.value = ''
  resultType.value = ''

  try {
    // Set required validation on paste textarea for import only
    const pasteTextarea = commandForm.value?.querySelector('.command-paste-input')
    if (pasteTextarea) {
      pasteTextarea.required = true
      pasteTextarea.setCustomValidity('')
      if (!pastedCommandData.value.trim()) {
        pasteTextarea.setCustomValidity('Please paste a valid base64 encoded command code')
      }
    }

    // Trigger native form validation (same style as Learn Command)
    if (commandForm.value && !commandForm.value.reportValidity()) {
      // Remove required so it doesn't block Learn Command
      if (pasteTextarea) pasteTextarea.required = false
      importing.value = false
      return
    }

    const actualCommand = commandName.value === '__custom__' ? customCommandName.value : commandName.value

    // Call the paste API endpoint
    const response = await api.post('/api/commands/paste', {
      device_id: props.device.id,
      command_name: actualCommand,
      command_data: pastedCommandData.value.trim(),
      command_type: commandType.value
    })

    if (response.data.success) {
      // Reload commands from server to ensure sync
      await loadLearnedCommands(true)

      // Clear the form
      commandName.value = ''
      customCommandName.value = ''
      pastedCommandData.value = ''

      resultMessage.value = `✅ Command "${actualCommand}" imported successfully!`
      resultType.value = 'success'

      // Emit event to parent
      emit('learned', {
        deviceId: props.device.id,
        device_id: props.device.id,
        command: actualCommand,
        type: commandType.value
      })
    } else {
      resultMessage.value = response.data.error || 'Failed to import command'
      resultType.value = 'error'
    }
  } catch (error) {
    console.error('Error importing command:', error)
    resultMessage.value = error.response?.data?.error || 'Failed to import command. Please check the code format.'
    resultType.value = 'error'
  } finally {
    // Remove required so it doesn't block Learn Command
    const pasteTextarea = commandForm.value?.querySelector('.command-paste-input')
    if (pasteTextarea) pasteTextarea.required = false
    importing.value = false
  }
}

const startLearning = async () => {
  // Clear previous success messages
  resultMessage.value = ''
  resultType.value = ''
  learningStatusMessage.value = ''

  // Validate command name before proceeding
  const actualCommand = commandName.value === '__custom__' ? customCommandName.value : commandName.value
  if (!actualCommand || !actualCommand.trim()) {
    resultMessage.value = 'Please enter a command name'
    resultType.value = 'error'
    return
  }

  const entityId = selectedBroadlink.value || props.device.broadlink_entity
  if (!entityId) {
    resultMessage.value = 'No Broadlink remote device is assigned to this device. Edit the device to select one.'
    resultType.value = 'error'
    return
  }

  learning.value = true
  learningPhase.value = 'preparing'
  
  try {
    // If Direct mode is selected, use the direct SSE stream endpoint
    // which talks to the Broadlink device directly with real-time progress
    if (!useLegacyLearning.value) {
      const fixedFrequency = commandType.value === 'rf' && rfFrequencyInput.value
        ? parseFloat(rfFrequencyInput.value)
        : null
      
      await startDirectLearning(actualCommand, commandType.value, fixedFrequency)
      return
    }
    
    // Legacy mode: Use HA API method
    // For RF commands (auto-detect), show instructional message immediately
    if (commandType.value === 'rf') {
      learningPhase.value = 'learning'
      resultMessage.value = '⚠️ Learning request sent to device. Check Home Assistant notifications (🔔) for instructions. Note: If the device is offline or times out, you will see a notification but this dialog will still show success.'
      resultType.value = 'warning'
      
      // Force Vue to update the DOM before making the API call
      await new Promise(resolve => setTimeout(resolve, 50))
    } else {
      learningPhase.value = 'learning'
    }
    
    const response = await api.post('/api/commands/learn', {
      device_id: props.device.id,
      entity_id: selectedBroadlink.value || props.device.broadlink_entity,
      device: props.device.device || props.device.id,
      command: actualCommand.trim(),
      command_type: commandType.value,
      save_destination: saveDestination.value
    })
    
    // Handle simple response (no SSE streaming)
    if (response.data.success) {
      learningPhase.value = 'complete'
      // Don't show success message - command will appear in list automatically
      resultMessage.value = ''
      resultType.value = ''
      
      // Only add to learned commands if saved to manager (manager_only or both)
      if (saveDestination.value === 'manager_only' || saveDestination.value === 'both') {
        const existingCommand = learnedCommands.value.find(cmd => cmd.name === actualCommand)
        if (!existingCommand) {
          learnedCommands.value.push({
            name: actualCommand,
            type: commandType.value
          })
        }
        
        // Remove from untracked if it was there (since it's now tracked)
        const untrackedIndex = untrackedCommands.value.indexOf(actualCommand)
        if (untrackedIndex > -1) {
          untrackedCommands.value.splice(untrackedIndex, 1)
        }
      }
      
      // Always reload untracked commands to get current state from server
      // This will show integration_only commands as untracked
      await loadUntrackedCommands()
      
      // Clear form for next command
      commandName.value = ''
      customCommandName.value = ''
      
      // Notify parent
      emit('learned', { 
        deviceId: props.device.id,
        commandName: actualCommand,
        commandType: commandType.value
      })
      
      learning.value = false
      learningPhase.value = ''
    } else {
      throw new Error(response.data.error || 'Failed to learn command')
    }
  } catch (error) {
    console.error('Learning error:', error)
    resultMessage.value = extractErrorMessage(error, 'Error learning command')
    resultType.value = 'error'
    learning.value = false
    learningPhase.value = ''
  }
}

const startDirectLearning = async (actualCommand, commandType, frequency) => {
  learningPhase.value = 'preparing'
  resultMessage.value = ''
  resultType.value = ''

  try {
    const entityId = selectedBroadlink.value || props.device.broadlink_entity

    // Build request payload
    const payload = {
      device_id: props.device.id,
      entity_id: entityId,
      command_name: actualCommand.trim(),
      command_type: commandType
    }
    
    // Add frequency for RF commands if specified
    if (commandType === 'rf' && frequency) {
      payload.rf_frequency = frequency
    }

    // Use axios with responseType 'text' to read SSE events
    const response = await api.post('/api/commands/learn/direct/stream', payload, {
      responseType: 'text',
      timeout: 65000,
      onDownloadProgress: (progressEvent) => {
        const text = progressEvent.event?.target?.responseText || ''
        const parsed = parseDirectLearningStream(text)
        if (parsed.lastMessage) {
          learningStatusMessage.value = parsed.lastMessage
        }
        if (['ready', 'learning', 'captured', 'saving'].includes(parsed.lastStatus)) {
          learningPhase.value = 'learning'
        }
      }
    })

    if (response.status !== 200) {
      throw new Error(`HTTP ${response.status}`)
    }

    const parsed = parseDirectLearningStream(
      typeof response.data === 'string' ? response.data : ''
    )

    if (parsed.errorMessage) {
      throw new Error(parsed.errorMessage)
    }

    if (!parsed.completed) {
      throw new Error(
        'Direct learning ended unexpectedly. Check the Broadlink Manager logs or try Legacy learning mode.'
      )
    }

    learningPhase.value = 'complete'
    resultMessage.value = ''
    resultType.value = ''

    // Add to learned commands list
    const existingCommand = learnedCommands.value.find(cmd => cmd.name === actualCommand)
    if (!existingCommand) {
      learnedCommands.value.push({ name: actualCommand, type: commandType })
    }
    const untrackedIndex = untrackedCommands.value.indexOf(actualCommand)
    if (untrackedIndex > -1) untrackedCommands.value.splice(untrackedIndex, 1)

    commandName.value = ''
    customCommandName.value = ''
    // Keep RF frequency for next command (don't clear)

    emit('learned', {
      deviceId: props.device.id,
      commandName: actualCommand,
      commandType
    })
  } catch (error) {
    console.error('Direct learning error:', error)
    resultMessage.value = extractErrorMessage(error, 'Error learning command')
    resultType.value = 'error'
  } finally {
    learning.value = false
    learningPhase.value = ''
  }
}

const testCommand = async (command) => {
  try {
    // Set testing state
    testingCommand.value = command
    testedCommand.value = '' // Clear previous tested state
    
    // Extract device name - try multiple sources
    let deviceName = props.device.id.split('.')[1]
    if (props.device.device) {
      deviceName = props.device.device
    }
    
    // For SmartIR devices, use controller_device; for Broadlink devices, use broadlink_entity
    const entityId = isSmartIR.value 
      ? props.device.controller_device 
      : (selectedBroadlink.value || props.device.broadlink_entity)
    
    // Validate required fields
    if (!entityId) {
      console.error('Missing entity_id for test command:', {
        isSmartIR: isSmartIR.value,
        controller_device: props.device.controller_device,
        broadlink_entity: props.device.broadlink_entity,
        selectedBroadlink: selectedBroadlink.value,
        device: props.device
      })
      resultMessage.value = 'Missing Broadlink remote entity. Please select a Broadlink device.'
      resultType.value = 'error'
      testingCommand.value = ''
      return
    }
    
    const requestData = {
      device_id: props.device.id,
      entity_id: entityId,
      command: command,
      device: props.device.device || props.device.id
    }
    
    console.log('🧪 Testing command:', requestData)
    
    // Use HA API test endpoint (works in add-on mode)
    const response = await api.post('/api/commands/test', requestData)
    
    if (response.data.success) {
      // Show success on the command row
      testedCommand.value = command
      
      // Auto-clear after 2 seconds
      setTimeout(() => {
        if (testedCommand.value === command) {
          testedCommand.value = ''
        }
      }, 2000)
    }
  } catch (error) {
    console.error('❌ Test command error:', error)
    const errorMsg = error.response?.data?.error || error.message || 'Unknown error'
    resultMessage.value = `Failed to send command: ${errorMsg}`
    resultType.value = 'error'
  } finally {
    testingCommand.value = ''
  }
}

const deleteCommand = (command) => {
  commandToDelete.value = command
  showDeleteConfirm.value = true
}

const startRenameCommand = async (command) => {
  commandToRename.value = command
  renameInput.value = command
  renameError.value = ''
  showRenameDialog.value = true
  await nextTick()
  if (renameInputRef.value) {
    renameInputRef.value.focus()
    renameInputRef.value.select()
  }
}

const cancelRenameCommand = () => {
  showRenameDialog.value = false
  commandToRename.value = ''
  renameInput.value = ''
  renameError.value = ''
}

const handleRenameConfirm = async () => {
  const oldName = commandToRename.value
  const newName = renameInput.value.trim()
  renameError.value = ''

  if (!newName) {
    renameError.value = 'Command name is required'
    return
  }
  if (newName === oldName) {
    cancelRenameCommand()
    return
  }
  if (!/^[A-Za-z0-9_-]+$/.test(newName)) {
    renameError.value = 'Use letters, numbers, underscores, and dashes only'
    return
  }
  if (learnedCommands.value.some(c => c.name === newName)) {
    renameError.value = `A command named '${newName}' already exists on this device`
    return
  }

  renaming.value = true
  try {
    const response = await api.post(`/api/commands/${props.device.id}/${oldName}/rename`, {
      new_name: newName
    })

    if (response.data.success) {
      showRenameDialog.value = false
      await loadLearnedCommands(true)
      await loadUntrackedCommands()

      resultMessage.value = `Command "${oldName}" renamed to "${newName}"`
      resultType.value = 'success'

      emit('learned', {
        deviceId: props.device.id,
        commandName: newName,
        action: 'renamed'
      })
    } else {
      renameError.value = response.data.error || 'Failed to rename command'
    }
  } catch (error) {
    console.error('❌ Rename error:', error)
    renameError.value = error.response?.data?.error || error.message || 'Failed to rename command'
  } finally {
    renaming.value = false
  }
}

const cancelDeleteCommand = () => {
  showDeleteConfirm.value = false
  commandToDelete.value = ''
}

const startRepeatEdit = async (command) => {
  commandToRepeat.value = command
  repeatInput.value = 0
  repeatError.value = ''
  showRepeatDialog.value = true

  // Fetch the current repeat count from the stored code
  loadingRepeat.value = true
  try {
    const response = await api.get(`/api/commands/${props.device.id}/${command}/repeat`)
    repeatInput.value = response.data.repeat
  } catch (error) {
    console.error('❌ Error loading repeat count:', error)
    repeatError.value = error.response?.data?.error || error.message || 'Failed to load repeat count'
  } finally {
    loadingRepeat.value = false
    await nextTick()
    if (repeatInputRef.value && !repeatError.value) {
      repeatInputRef.value.focus()
      repeatInputRef.value.select()
    }
  }
}

const cancelRepeatEdit = () => {
  showRepeatDialog.value = false
  commandToRepeat.value = ''
  repeatInput.value = 0
  repeatError.value = ''
}

const handleRepeatConfirm = async () => {
  const command = commandToRepeat.value
  const repeat = repeatInput.value
  repeatError.value = ''

  if (repeat === '' || repeat === null || !Number.isInteger(repeat) || repeat < 0 || repeat > 255) {
    repeatError.value = 'Enter a whole number between 0 and 255'
    return
  }

  savingRepeat.value = true
  try {
    const response = await api.post(`/api/commands/${props.device.id}/${command}/repeat`, {
      repeat
    })

    if (response.data.success) {
      showRepeatDialog.value = false
      await loadLearnedCommands(true)

      resultMessage.value = `Repeat count for "${command}" set to ${repeat}`
      resultType.value = 'success'

      emit('learned', {
        deviceId: props.device.id,
        commandName: command,
        action: 'repeat-updated'
      })
    } else {
      repeatError.value = response.data.error || 'Failed to set repeat count'
    }
  } catch (error) {
    console.error('❌ Repeat count error:', error)
    repeatError.value = error.response?.data?.error || error.message || 'Failed to set repeat count'
  } finally {
    savingRepeat.value = false
  }
}

const handleDeleteConfirm = async (alsoDeleteFromIntegration) => {
  const command = commandToDelete.value
  showDeleteConfirm.value = false
  
  try {
    console.log(`🗑️ Deleting command: ${command}, alsoDeleteFromIntegration: ${alsoDeleteFromIntegration}`)
    
    // Delete from Broadlink Manager (devices.json)
    await api.delete(`/api/commands/${props.device.id}/${command}`)
    
    // If checkbox was checked, also delete from Broadlink Integration storage
    if (alsoDeleteFromIntegration) {
      try {
        const deviceName = props.device.device || props.device.id
        await api.post('/api/commands/delete-from-storage', {
          device: deviceName,
          command: command
        })
        console.log(`✅ Also deleted from Broadlink Integration storage`)
      } catch (storageError) {
        console.warn(`⚠️ Failed to delete from Broadlink Integration storage:`, storageError)
        // Don't fail the whole operation if storage deletion fails
      }
    }
    
    // Reload commands from server to get actual state
    await loadLearnedCommands(true)
    
    // Refresh untracked commands (in case it becomes untracked)
    await loadUntrackedCommands()
    
    resultMessage.value = `Command "${command}" deleted`
    resultType.value = 'success'
    
    // Emit event to parent to refresh device list and update command count
    emit('learned', {
      deviceId: props.device.id,
      commandName: command,
      action: 'deleted'
    })
  } catch (error) {
    console.error('❌ Delete error:', error)
    resultMessage.value = `Failed to delete command: ${error.message}`
    resultType.value = 'error'
    // On error, reload to get accurate state
    await loadLearnedCommands(true)
  } finally {
    commandToDelete.value = ''
  }
}

const loadUntrackedCommands = async () => {
  try {
    // Get device name from device object
    let deviceName = props.device.device
    if (!deviceName) {
      // If device field is not set, try to extract from ID
      deviceName = props.device.id.includes('.') 
        ? props.device.id.split('.')[1] 
        : props.device.id
    }
    
    console.log('🔍 Looking for untracked commands for device:', deviceName)
    
    // Get all untracked commands
    const response = await api.get('/api/commands/untracked')
    const untracked = response.data.untracked || {}
    
    console.log('📦 All untracked commands:', Object.keys(untracked))
    console.log('📦 Untracked for this device:', untracked[deviceName])
    
    // Get untracked commands for this device
    if (untracked[deviceName]) {
      untrackedCommands.value = Object.keys(untracked[deviceName].commands)
    } else {
      untrackedCommands.value = []
    }
  } catch (error) {
    console.error('Error loading untracked commands:', error)
    untrackedCommands.value = []
  }
}

const importUntrackedCommands = () => {
  if (untrackedCommands.value.length === 0) return
  showImportConfirm.value = true
}

const importSingleCommand = async (commandName) => {
  console.log('🔵 [IMPORT SINGLE] Importing command:', commandName)
  
  try {
    // Get the device name (storage key)
    const deviceName = props.device.device || props.device.id || (props.device.id?.includes('.') ? props.device.id.split('.')[1] : null)
    
    if (!deviceName) {
      throw new Error('Could not determine device name for import')
    }
    
    console.log('🔵 [IMPORT SINGLE] Calling API to import command...')
    const response = await api.post('/api/commands/import', {
      device_id: props.device.id,
      source_device: deviceName,
      commands: [commandName]  // Import just this one command
    })
    
    console.log('🔵 [IMPORT SINGLE] API response:', response.data)
    
    if (response.data.success) {
      resultMessage.value = `Imported command '${commandName}' successfully!`
      resultType.value = 'success'
      
      // Reload commands to reflect the import
      await loadLearnedCommands(true)
      await loadUntrackedCommands()
    } else {
      resultMessage.value = response.data.error || 'Failed to import command'
      resultType.value = 'error'
    }
  } catch (error) {
    console.error('🔴 [IMPORT SINGLE] Error:', error)
    resultMessage.value = error.response?.data?.error || error.message || 'Failed to import command'
    resultType.value = 'error'
  }
}

const handleImportConfirm = async () => {
  console.log('🔵 [IMPORT] Starting import process...')
  console.log('🔵 [IMPORT] Current learned commands:', learnedCommands.value.length)
  console.log('🔵 [IMPORT] Current untracked commands:', untrackedCommands.value.length)
  
  showImportConfirm.value = false
  
  try {
    // Get the device name (storage key) - this is what's used in Broadlink storage files
    // Try: device.device field, or device.id (if it's already the storage name), or extract from entity ID
    const deviceName = props.device.device || props.device.id || (props.device.id?.includes('.') ? props.device.id.split('.')[1] : null)
    
    console.log('🔵 [IMPORT] Device object:', props.device)
    console.log('🔵 [IMPORT] Extracted device name:', deviceName)
    
    if (!deviceName) {
      throw new Error('Could not determine device name for import')
    }
    
    console.log('🔵 [IMPORT] Calling API to import commands...')
    const response = await api.post('/api/commands/import', {
      device_id: props.device.id,
      source_device: deviceName,
      commands: untrackedCommands.value
    })
    
    console.log('🔵 [IMPORT] API response:', response.data)
    
    if (response.data.success) {
      resultMessage.value = `Imported ${response.data.imported_count} commands successfully!`
      resultType.value = 'success'
      
      console.log('🔵 [IMPORT] Import successful, now reloading commands...')
      console.log('🔵 [IMPORT] BEFORE reload - learned:', learnedCommands.value.length, 'untracked:', untrackedCommands.value.length)
      
      // CRITICAL: Force reload from server to get actual state
      await loadLearnedCommands(true)  // ← Added forceReload=true
      
      console.log('🔵 [IMPORT] AFTER loadLearnedCommands - learned:', learnedCommands.value.length)
      
      await loadUntrackedCommands()
      
      console.log('🔵 [IMPORT] AFTER loadUntrackedCommands - untracked:', untrackedCommands.value.length)
      console.log('🔵 [IMPORT] Final state - learned:', learnedCommands.value, 'untracked:', untrackedCommands.value)
      
      // Emit event to parent to refresh device list and update command count
      console.log('🔵 [IMPORT] Emitting learned event to parent...')
      emit('learned', {
        deviceId: props.device.id,
        action: 'imported',
        count: response.data.imported_count
      })
      console.log('🔵 [IMPORT] ✅ Import process complete!')
    }
  } catch (error) {
    console.error('🔵 [IMPORT] ❌ Import failed:', error)
    resultMessage.value = `Failed to import commands: ${error.message}`
    resultType.value = 'error'
  }
}

const exportCommands = async () => {
  try {
    const response = await api.get(`/api/commands/export/${props.device.id}`, {
      responseType: 'blob',
    })

    await downloadFile(response.data, `${props.device.id}_commands.json`)

    resultMessage.value = 'Commands exported successfully'
    resultType.value = 'success'
  } catch (error) {
    console.error('Export error:', error)
    const errorMsg = error.response?.data?.error || error.message || 'Failed to export'
    resultMessage.value = `Export failed: ${errorMsg}`
    resultType.value = 'error'
  }
}

const triggerImportFile = () => {
  if (importFileInput.value) {
    importFileInput.value.click()
  }
}

const handleImportFile = async (event) => {
  const file = event.target.files?.[0]
  if (!file) return

  importingJson.value = true
  resultMessage.value = ''
  resultType.value = ''

  try {
    const text = await file.text()
    const data = JSON.parse(text)

    const response = await api.post('/api/commands/import-json', data)
    const result = response.data

    if (result.success) {
      const deviceResults = result.devices || []
      const summary = deviceResults.map(d =>
        `${d.action === 'created' ? 'Created' : 'Merged'} "${d.name}" (${d.commands_imported} commands)`
      ).join(', ')

      resultMessage.value = `Import complete: ${result.imported} commands imported. ${summary}`
      resultType.value = 'success'

      await loadLearnedCommands(true)
      await loadUntrackedCommands()

      emit('learned', {
        deviceId: props.device.id,
        action: 'json_imported',
        count: result.imported,
      })
    } else {
      resultMessage.value = result.error || 'Import failed'
      resultType.value = 'error'
    }
  } catch (error) {
    console.error('JSON import error:', error)
    resultMessage.value = error.response?.data?.error || error.message || 'Failed to import JSON'
    resultType.value = 'error'
  } finally {
    importingJson.value = false
    if (importFileInput.value) {
      importFileInput.value.value = ''
    }
  }
}

const copyCommandCode = async (commandName) => {
  try {
    const deviceCommands = props.device.commands || {}
    const cmdData = deviceCommands[commandName]
    const code = cmdData?.data || (typeof cmdData === 'string' ? cmdData : '')

    if (!code || code === 'pending' || code === 'error') {
      resultMessage.value = 'No valid code available to copy'
      resultType.value = 'error'
      return
    }

    const success = await copyToClipboard(code)
    if (success) {
      copiedCommand.value = commandName
      setTimeout(() => { copiedCommand.value = '' }, 2000)
    } else {
      resultMessage.value = 'Failed to copy code to clipboard'
      resultType.value = 'error'
    }
  } catch (error) {
    console.error('Copy error:', error)
    resultMessage.value = 'Failed to copy code to clipboard'
    resultType.value = 'error'
  }
}
</script>

<style scoped>
.modal-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 20px;
}

.modal-content {
  background: var(--ha-card-background);
  border-radius: 12px;
  max-width: 700px;
  width: 100%;
  max-height: 90vh;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  box-shadow: var(--ha-shadow-lg);
}

/* Rename Command Dialog */
.rename-overlay {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: rgba(0, 0, 0, 0.5);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 10001;
  padding: 20px;
}

.rename-dialog {
  background: var(--ha-card-background);
  border-radius: 12px;
  max-width: 440px;
  width: 100%;
  box-shadow: var(--ha-shadow-lg);
  overflow: hidden;
}

.rename-header {
  padding: 16px 24px;
  border-bottom: 1px solid var(--ha-border-color);
}

.rename-header h3 {
  margin: 0;
  font-size: 18px;
  font-weight: 500;
  color: var(--ha-text-primary-color);
  display: flex;
  align-items: center;
  gap: 8px;
}

.rename-body {
  padding: 20px 24px;
}

.rename-message {
  margin: 0 0 16px 0;
  color: var(--ha-text-primary-color);
  font-size: 14px;
  line-height: 1.5;
}

.rename-form-group label {
  display: block;
  margin-bottom: 6px;
  font-size: 13px;
  font-weight: 500;
  color: var(--ha-text-primary-color);
}

.rename-form-group input {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--ha-border-color);
  border-radius: 8px;
  background: var(--ha-input-background, var(--ha-card-background));
  color: var(--ha-text-primary-color);
  font-size: 14px;
}

.rename-form-group input:focus {
  outline: none;
  border-color: var(--ha-primary-color);
}

.rename-form-group small {
  display: block;
  margin-top: 4px;
  font-size: 12px;
}

.rename-hint {
  color: var(--ha-text-secondary-color);
}

.rename-error {
  color: var(--ha-error-color, #f44336);
  font-weight: 500;
}

.rename-footer {
  padding: 16px 24px;
  border-top: 1px solid var(--ha-border-color);
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 24px;
  border-bottom: 1px solid var(--ha-border-color);
}

.modal-header h2 {
  margin: 0;
  font-size: 24px;
  font-weight: 500;
  color: var(--ha-text-primary-color);
}

.close-btn {
  background: transparent;
  border: none;
  color: var(--ha-text-secondary-color);
  cursor: pointer;
  padding: 8px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: all 0.2s;
}

.close-btn:hover {
  background: var(--ha-hover-color);
  color: var(--ha-text-primary-color);
}

.close-btn i {
  font-size: 24px;
}

.modal-body {
  padding: 24px;
  overflow-y: auto;
  flex: 1;
  min-height: 0;
}

.smartir-info {
  display: flex;
  gap: 12px;
  padding: 16px;
  background: rgba(33, 150, 243, 0.1);
  border-left: 3px solid rgba(33, 150, 243, 0.6);
  border-radius: 6px;
  margin-bottom: 20px;
}

.smartir-info i {
  font-size: 24px;
  color: rgba(33, 150, 243, 0.9);
  flex-shrink: 0;
}

.smartir-info h3 {
  margin: 0 0 4px 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--ha-text-primary-color);
}

.smartir-info p {
  margin: 0;
  font-size: 14px;
  color: var(--ha-text-secondary-color);
  line-height: 1.5;
}

.smartir-info strong {
  color: var(--ha-text-primary-color);
  font-weight: 600;
}

.climate-note {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 12px;
  padding: 10px;
  background: rgba(255, 152, 0, 0.1);
  border-left: 3px solid #ff9800;
  border-radius: 4px;
}

.climate-note i {
  font-size: 18px !important;
  color: #ff9800 !important;
  margin-top: 2px;
}

.form-group {
  margin-bottom: 20px;
}

.form-group label {
  display: block;
  margin-bottom: 8px;
  font-weight: 500;
  color: var(--ha-text-primary-color);
  font-size: 14px;
}

.form-group input,
.form-group select {
  width: 100%;
}

.form-group small {
  display: block;
  margin-top: 4px;
  font-size: 12px;
  color: var(--ha-text-secondary-color);
}

.radio-group {
  display: flex;
  gap: 16px;
}

.radio-label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.radio-label input[type="radio"] {
  width: auto;
  cursor: pointer;
}

/* Radio Card Styling (like checkbox cards) */
.radio-card-group {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-top: 8px;
}

@media (min-width: 768px) {
  .radio-card-group {
    flex-direction: row;
    flex-wrap: wrap;
  }
}

.radio-card {
  position: relative;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 0;
  padding: 10px 12px;
  border: 2px solid var(--ha-border-color);
  border-radius: 8px;
  background: var(--ha-card-background);
  cursor: pointer;
  transition: all 0.2s;
  width: 100%;
  min-width: 0;
  justify-content: flex-start;
  min-height: 40px;
  box-sizing: border-box;
}

@media (min-width: 768px) {
  .radio-card {
    flex: 1;
    width: auto;
  }
}

.radio-card:hover:not(.disabled) {
  border-color: var(--ha-primary-color);
  background: rgba(var(--ha-primary-rgb, 3, 169, 244), 0.05);
}

.radio-card.active {
  border-color: var(--ha-primary-color);
  background: rgba(var(--ha-primary-rgb, 3, 169, 244), 0.1);
}

.radio-card.disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.radio-card input[type="radio"] {
  position: absolute;
  opacity: 0;
  pointer-events: none;
}

.radio-indicator {
  font-size: 18px;
  color: var(--ha-text-secondary-color);
  flex-shrink: 0;
  margin-right: 10px; /* extra space between radio and icon */
}

.radio-card.active .radio-indicator {
  color: var(--ha-primary-color);
}

.radio-card .card-icon {
  font-size: 18px;
  color: var(--ha-text-secondary-color);
  flex-shrink: 0;
  margin-right: 8px; /* space between icon and text */
}

.radio-card.active .card-icon {
  color: var(--ha-primary-color);
}

.radio-card .card-text {
  font-size: 14px;
  color: var(--ha-text-primary-color);
  font-weight: 500;
  white-space: nowrap;
  line-height: 1.2;
}

.radio-card.active .card-text {
  color: var(--ha-primary-color);
}

.learning-status {
  background: rgba(var(--ha-primary-rgb, 3, 169, 244), 0.1);
  border: 1px solid var(--ha-primary-color);
  border-radius: 8px;
  padding: 20px;
  text-align: center;
  margin: 20px 0;
}

.learning-status i {
  font-size: 12px;
  color: var(--ha-primary-color);
  margin-bottom: 12px;
}

.learning-status p {
  margin: 0 0 8px 0;
  color: var(--ha-text-primary-color);
  font-weight: 500;
}

.learning-status small {
  color: var(--ha-text-secondary-color);
}

.result-message {
  padding: 16px;
  border-radius: 8px;
  margin: 16px 0;
  display: flex;
  align-items: center;
  gap: 12px;
}

.result-message.success {
  background: rgba(var(--ha-success-rgb), 0.1);
  border: 1px solid var(--ha-success-color);
  color: var(--ha-success-color);
}

.result-message.error {
  background: rgba(var(--ha-error-rgb), 0.1);
  border: 1px solid var(--ha-error-color);
  color: var(--ha-error-color);
}

.result-message.warning {
  background: rgba(var(--ha-warning-rgb, 255, 152, 0), 0.1);
  border: 1px solid var(--ha-warning-color, #ff9800);
  color: var(--ha-warning-color, #ff9800);
}

.result-message i {
  font-size: 24px;
}

.result-message p {
  margin: 0;
  flex: 1;
}

.loading-commands {
  margin-top: 24px;
  padding: 32px;
  text-align: center;
}

.loading-spinner {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  color: var(--ha-text-secondary-color);
}

.loading-spinner i {
  font-size: 32px;
  color: var(--ha-primary-color);
}

.loading-spinner p {
  margin: 0;
  font-size: 14px;
}

.learned-commands,
.untracked-commands {
  margin-top: 24px;
  padding-top: 24px;
  border-top: 1px solid var(--ha-border-color);
}

.commands-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.commands-header h3 {
  margin: 0;
  font-size: 18px;
}

.commands-header-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.export-import-toolbar {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}

.btn-sm {
  padding: 6px 12px;
  font-size: 13px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.refresh-btn {
  padding: 8px;
  background: transparent;
  border: 1px solid var(--ha-border-color);
  border-radius: 4px;
  cursor: pointer;
  color: var(--ha-text-primary-color);
  transition: all 0.2s;
}

.refresh-btn:hover:not(:disabled) {
  background: var(--ha-hover-background);
  border-color: var(--ha-primary-color);
  color: var(--ha-primary-color);
}

.refresh-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.learned-commands h3,
.untracked-commands h3 {
  margin: 0 0 16px 0;
  font-size: 18px;
  color: var(--ha-text-primary-color);
  display: flex;
  align-items: center;
  gap: 8px;
}

.untracked-commands h3 i {
  color: var(--ha-warning-color, #ff9800);
}

.untracked-info {
  margin: 0 0 16px 0;
  padding: 12px;
  background: rgba(var(--ha-warning-rgb, 255, 152, 0), 0.1);
  border-left: 3px solid var(--ha-warning-color, #ff9800);
  border-radius: 4px;
  font-size: 14px;
  color: var(--ha-text-secondary-color);
}

.command-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.command-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 4px;
  background: var(--ha-card-background);
  border-radius: 8px;
  border: 2px solid #4caf50;
}

.command-info {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.command-name {
  font-family: monospace;
  color: var(--ha-text-primary-color);
  font-weight: 500;
  padding-left: 8px;
  font-size: 16px;
}

.untracked-badge {
  padding: 4px 8px;
  background: rgba(var(--ha-warning-rgb, 255, 152, 0), 0.2);
  color: var(--ha-warning-color, #ff9800);
  border-radius: 4px;
  font-size: 12px;
  font-weight: 500;
}

.command-item.untracked {
  background: rgba(var(--ha-warning-rgb, 255, 152, 0), 0.05);
  border-color: var(--ha-warning-color, #ff9800);
}

.command-item.error-state {
  background: rgba(244, 67, 54, 0.1);
  border-color: #f44336;
  border-width: 3px;
}

.command-item.pending-state {
  background: rgba(255, 152, 0, 0.05);
  border-color: #ff9800;
  border-style: dashed;
}

.error-icon {
  font-size: 20px;
  color: #f44336;
  cursor: help;
}

.pending-icon {
  font-size: 18px;
  color: #ff9800;
  cursor: help;
  animation: pulse 2s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

.command-right {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.learned-icon {
  font-size: 18px;
  color: #4caf50;
  cursor: help;
}

.command-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.command-type-badge {
  padding: 2px 8px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.5px;
}

.command-type-badge.ir {
  background: rgba(33, 150, 243, 0.2);
  color: #2196f3;
}

.command-type-badge.rf {
  background: rgba(255, 152, 0, 0.2);
  color: #ff9800;
}

.icon-btn {
  background: var(--ha-card-background);
  border: 1px solid var(--ha-border-color);
  color: var(--ha-text-primary-color);
  padding: 6px 10px;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.2s;
  display: flex;
  align-items: center;
  justify-content: center;
}

.icon-btn:hover:not(:disabled) {
  background: var(--ha-primary-color);
  border-color: var(--ha-primary-color);
  color: white;
}

.icon-btn.danger:hover:not(:disabled) {
  background: var(--ha-error-color);
  border-color: var(--ha-error-color);
  color: white;
}

.icon-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.icon-btn i {
  font-size: 18px;
}

@keyframes fadeIn {
  from {
    opacity: 0;
    transform: scale(0.9);
  }
  to {
    opacity: 1;
    transform: scale(1);
  }
}

.command-actions {
  display: flex;
  gap: 8px;
}

.icon-btn {
  background: transparent;
  border: 1px solid var(--ha-border-color);
  color: var(--ha-text-primary-color);
  padding: 6px 12px;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.2s;
  display: flex;
  align-items: center;
  gap: 4px;
}

.icon-btn:hover:not(:disabled) {
  background: var(--ha-primary-color);
  border-color: var(--ha-primary-color);
  color: white;
}

.icon-btn.danger:hover:not(:disabled) {
  background: var(--ha-error-color);
  border-color: var(--ha-error-color);
  color: white;
}

.icon-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.custom-command-input {
  margin-top: 8px;
  padding: 10px 12px;
  background: var(--ha-surface-color);
  border: 1px solid var(--ha-border-color);
  border-radius: 8px;
  color: var(--ha-text-primary-color);
  font-size: 14px;
  width: 100%;
}

.custom-command-input:focus {
  outline: none;
  border-color: var(--ha-primary-color);
}

.learn-action {
  margin-top: 8px;
  margin-bottom: 16px;
}

.btn-large {
  width: 100%;
  padding: 14px 24px;
  font-size: 16px;
  font-weight: 600;
}

.command-paste-input {
  width: 100%;
  padding: 10px;
  border: 1px solid var(--ha-border-color);
  border-radius: 4px;
  background: var(--ha-card-background);
  color: var(--ha-text-primary-color);
  font-family: 'Courier New', monospace;
  font-size: 13px;
  resize: vertical;
  min-height: 60px;
}

.command-paste-input:focus {
  outline: none;
  border-color: var(--ha-primary-color);
}

.command-paste-input:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.learn-action {
  display: flex;
  gap: 12px;
  margin-top: 16px;
}

.learn-action .btn {
  flex: 1;
}

.section-divider {
  height: 1px;
  background: var(--ha-border-color);
  margin: 24px 0;
}

.rf-instructions {
  text-align: left;
  background: rgba(3, 169, 244, 0.1);
  padding: 12px;
  border-radius: 4px;
  border-left: 3px solid var(--ha-primary-color);
  font-size: 14px;
}

.rf-instructions p {
  margin: 6px 0;
}

.rf-instructions p:first-child {
  margin-top: 0;
}

.rf-instructions ol {
  margin: 8px 0;
  padding-left: 20px;
}

.rf-instructions li {
  margin: 4px 0;
  line-height: 1.4;
}

.rf-instructions .ha-note {
  margin-top: 8px;
  margin-bottom: 0;
  padding: 8px;
  background: rgba(255, 193, 7, 0.15);
  border-radius: 4px;
  font-size: 13px;
  color: var(--ha-text-primary-color);
  border-left: 3px solid #ffc107;
}

.rf-instructions .ha-note i {
  color: #ffc107;
}

.rf-instructions .rf-action {
  margin: 12px 0;
  padding: 12px;
  background: rgba(76, 175, 80, 0.1);
  border-left: 4px solid #4caf50;
  border-radius: 4px;
  font-size: 14px;
  line-height: 1.6;
}

.rf-instructions .rf-note {
  margin-top: 12px;
  padding: 10px;
  background: rgba(33, 150, 243, 0.1);
  border-left: 3px solid #2196f3;
  border-radius: 4px;
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 13px;
  line-height: 1.5;
}

.rf-instructions .rf-note i {
  color: #2196f3;
  font-size: 18px;
  flex-shrink: 0;
  margin-top: 2px;
}

.modal-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
  padding: 20px 24px;
  border-top: 1px solid var(--ha-border-color);
  background: var(--ha-card-background);
  flex-shrink: 0;
}

@media (max-width: 767px) {
  .modal-overlay {
    padding: 0;
  }
  
  .modal-content {
    max-width: 100%;
    max-height: 100vh;
    border-radius: 0;
    margin: 0;
  }

  .modal-header {
    padding: 12px 16px;
  }

  .modal-header h2 {
    font-size: 16px;
  }

  .modal-body {
    padding: 16px;
  }

  .modal-footer {
    padding: 12px 16px;
    flex-direction: column-reverse;
  }

  .modal-footer button {
    width: 100%;
  }

  /* Command list items */
  .command-item {
    padding: 12px;
    flex-wrap: wrap;
  }

  .command-info {
    flex: 1 1 100%;
    margin-bottom: 8px;
  }

  .command-right {
    flex: 1 1 100%;
    margin-left: 0;
    justify-content: flex-end;
  }

  .command-actions {
    gap: 6px;
  }

  .command-actions button {
    min-width: 40px;
  }

  .learned-icon {
    font-size: 20px;
  }

  /* Tracked commands section */
  .tracked-commands-header h3 {
    font-size: 16px;
  }

  /* Form groups */
  .form-group label {
    font-size: 14px;
  }

  .form-group input,
  .form-group select {
    font-size: 14px;
  }

  /* SmartIR info */
  .smartir-info {
    padding: 12px;
  }

  .smartir-info h3 {
    font-size: 16px;
  }

  .smartir-info p {
    font-size: 13px;
  }
}

/* Help button and box */
.help-btn {
  background: none;
  border: none;
  color: var(--ha-primary-color, #03a9f4);
  cursor: pointer;
  padding: 0;
  margin-left: 8px;
  font-size: 18px;
  vertical-align: middle;
  opacity: 0.7;
  transition: opacity 0.2s;
}

.help-btn:hover {
  opacity: 1;
}

.help-box {
  margin-top: 12px;
  padding: 16px;
  background: var(--ha-card-background, #1c1c1c);
  border: 1px solid var(--ha-divider-color, #2c2c2c);
  border-radius: 8px;
  font-size: 14px;
}

.help-box h4 {
  margin: 0 0 12px 0;
  font-size: 15px;
  color: var(--ha-primary-color, #03a9f4);
}

.help-box ul {
  margin: 0;
  padding-left: 20px;
}

.help-box li {
  margin-bottom: 12px;
  line-height: 1.5;
}

.help-box li:last-child {
  margin-bottom: 0;
}

.help-box strong {
  color: var(--ha-primary-text-color, #e1e1e1);
}

/* RF Frequency Override */
.rf-frequency-group {
  border-left: 3px solid var(--ha-primary-color, #03a9f4);
  padding-left: 12px;
}

.rf-frequency-input-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.rf-frequency-input {
  width: 160px;
  padding: 8px 12px;
  border: 1px solid var(--ha-border-color, #444);
  border-radius: 6px;
  background: var(--ha-card-background, #1c1c1c);
  color: var(--ha-primary-text-color, #e1e1e1);
  font-size: 14px;
}

.rf-frequency-input:focus {
  outline: none;
  border-color: var(--ha-primary-color, #03a9f4);
}

.rf-frequency-unit {
  font-size: 13px;
  color: var(--ha-text-secondary-color, #9e9e9e);
  white-space: nowrap;
}

.rf-frequency-notice {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  color: var(--ha-primary-color, #03a9f4);
  font-size: 12px;
}
</style>
