<script setup>
import { onMounted, reactive, ref } from 'vue'
import SchemaNode from './SchemaNode.vue'

const props = defineProps({
  api: { type: Object, required: true },
  pluginId: { type: String, required: true },
  initialConfig: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['save', 'close'])
const values = reactive({ ...props.initialConfig })
const form = ref([])
const loading = ref(true)
const error = ref(false)

async function loadForm() {
  error.value = false
  loading.value = true
  try {
    const response = await props.api.get(`plugin/form/${props.pluginId}`, { feedback: 'silent' })
    const data = response.data ?? response
    if (!Array.isArray(data.conf)) throw new Error('配置未返回')
    Object.assign(values, data.model)
    form.value = data.conf
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}

function saveSettings() {
  if (!loading.value && !error.value) emit('save', { ...values })
}

onMounted(loadForm)
</script>

<template>
  <VForm class="frds-settings" aria-label="圣诞礼盒设置" @submit.prevent="saveSettings">
    <header class="frds-settings-header">
      <VIcon icon="mdi-cog-outline" size="24" aria-hidden="true" />
      <h2>圣诞礼盒设置</h2>
    </header>
    <div class="frds-settings-body">
      <VProgressLinear v-if="loading" indeterminate />
      <VAlert v-else-if="error" type="warning" variant="tonal">
        读取插件设置失败
        <VBtn variant="text" @click="loadForm">重试</VBtn>
      </VAlert>
      <div v-else class="frds-settings-groups">
        <SchemaNode v-for="(node, index) in form" :key="index" :node="node" :values="values" />
      </div>
    </div>
    <footer class="frds-settings-footer">
      <VBtn type="button" variant="text" @click="emit('close')">取消</VBtn>
      <VBtn color="primary" type="submit" :disabled="loading || error">保存</VBtn>
    </footer>
  </VForm>
</template>

<style scoped>
:global(.v-dialog > .v-overlay__content > .v-card:has(> .v-card-text > .frds-settings)) {
  --app-overlay-border: 0 solid transparent;
}

.frds-settings {
  container: frds-settings / inline-size;
  --settings-edge: rgba(var(--v-theme-on-surface), .14);
}

.frds-settings-header,
.frds-settings-body,
.frds-settings-footer {
  padding: clamp(14px, 3cqi, 24px);
}

.frds-settings-header {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #183c2e;
  background: linear-gradient(112deg, #edf8f0, #c6e4d3);
}

.frds-settings-header h2 {
  margin: 0;
  color: inherit;
  font-size: 1.2rem;
}

.frds-settings-groups {
  display: grid;
  gap: 12px;
}

.frds-settings :deep(.frds-settings-group) {
  display: grid;
  align-content: start;
  min-width: 0;
  gap: 10px;
  padding: 14px;
  border: 1px solid var(--settings-edge);
  border-radius: 12px;
  background: rgba(var(--v-theme-on-surface), .025);
}

.frds-settings :deep(.frds-settings-group:last-child) { grid-column: 1 / -1; }

.frds-settings :deep(.frds-settings-group-title) {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 4px;
  font-size: .96rem;
  font-weight: 700;
}

.frds-settings-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  border-top: 1px solid var(--settings-edge);
}

@container frds-settings (min-width: 42rem) {
  .frds-settings-groups { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .frds-settings :deep(.frds-settings-group:last-child) {
    grid-template-columns: max-content 1fr;
    align-items: center;
    gap: 20px;
  }
  .frds-settings :deep(.frds-settings-group:last-child .frds-settings-group-title) { margin: 0; }
}
</style>
