<template>
  <div class="learning-indicator">
    <p v-if="label" class="learning-label">Learning <strong>{{ label }}</strong></p>
    <div v-if="commandType === 'ir'" class="ir-learning-steps">
      <p><strong>Point your remote directly at the Broadlink device and press the button.</strong></p>
      <small>Listening for up to 30 seconds...</small>
    </div>
    <div v-else class="rf-learning-steps">
      <p class="rf-title"><strong>Learning request sent to device.</strong></p>
      <p class="rf-subtitle">RF learning is a <strong>two-step process</strong>:</p>
      <ol>
        <li>
          <strong>Step 1 - Frequency Sweep (~10-15 seconds):</strong> Press and hold the button on your remote until the notification updates.
        </li>
        <li>
          <strong>Step 2 - Learn Signal:</strong> Press and release the button once.
        </li>
      </ol>
      <p class="rf-note">Follow the Home Assistant notifications (🔔) for real-time instructions.</p>
    </div>
  </div>
</template>

<script setup>
defineProps({
  commandType: {
    type: String,
    default: 'ir'
  },
  // Name of the command being learned, for places where it isn't already shown
  label: {
    type: String,
    default: ''
  }
})
</script>

<style scoped>
.learning-indicator {
  margin-bottom: 12px;
  padding: 12px;
  background: rgba(var(--primary-color-rgb, 3, 169, 244), 0.1);
  border-radius: 8px;
  border-left: 4px solid rgb(var(--primary-color-rgb, 3, 169, 244));
  text-align: left;
}

.learning-indicator p {
  margin: 0;
  font-size: 13px;
  color: var(--primary-text-color);
}

.ir-learning-steps p {
  margin: 0 0 6px 0;
  font-size: 13px;
  line-height: 1.5;
}

.ir-learning-steps small {
  font-size: 12px;
  color: var(--secondary-text-color);
}

.rf-learning-steps {
  text-align: left;
}

.rf-title {
  margin: 0 0 8px 0;
  font-size: 14px;
  color: var(--primary-text-color);
}

.rf-subtitle {
  margin: 0 0 12px 0;
  font-size: 13px;
  color: var(--primary-text-color);
}

.rf-learning-steps ol {
  margin: 0 0 12px 0;
  padding-left: 20px;
  font-size: 13px;
  line-height: 1.7;
}

.rf-learning-steps li {
  margin-bottom: 10px;
}

.rf-note {
  margin: 12px 0 0 0;
  padding: 10px 12px;
  background: rgba(255, 193, 7, 0.15);
  border-left: 3px solid #ffc107;
  border-radius: 4px;
  font-size: 12px;
  color: var(--primary-text-color);
}

.learning-indicator .learning-label {
  margin-bottom: 6px;
  font-size: 14px;
}

@media (max-width: 767px) {
  .learning-indicator {
    font-size: 13px;
  }

  .rf-learning-steps ol {
    font-size: 12px;
    padding-left: 20px;
  }
}
</style>
