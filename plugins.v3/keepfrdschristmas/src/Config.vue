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

onMounted(loadForm)
</script>

<template>
  <VProgressLinear v-if="loading" indeterminate />
  <VAlert v-else-if="error" type="warning" variant="tonal" class="mb-3">
    读取插件设置失败
    <VBtn variant="text" @click="loadForm">重试</VBtn>
  </VAlert>
  <VForm v-else @submit.prevent="emit('save', { ...values })">
    <SchemaNode v-for="(node, index) in form" :key="index" :node="node" :values="values" />
    <div class="d-flex justify-end ga-2 mt-4">
      <VBtn variant="text" @click="emit('close')">取消</VBtn>
      <VBtn color="primary" type="submit">保存</VBtn>
    </div>
  </VForm>
</template>
