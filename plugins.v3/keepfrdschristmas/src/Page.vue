<script setup>
import { nextTick, onMounted, ref, watch } from 'vue'
import SchemaNode from './SchemaNode.vue'

const props = defineProps({
  api: { type: Object, required: true },
  pluginId: { type: String, required: true },
})
const page = ref([])
const running = ref(false)
const pageError = ref('')
const opened = ref(false)
const day = ref(null)
const gift = ref(null)
const giftError = ref('')
const giftLoading = ref(false)
const copyFeedback = ref('')
const promptText = ref(null)
const numberFormat = new Intl.NumberFormat('zh-CN')
let giftRequest = 0
let trigger = null

async function loadPage() {
  pageError.value = ''
  try {
    const response = await props.api.get(`plugin/page/${props.pluginId}`, { feedback: 'silent' })
    const data = response.data ?? response
    if (!Array.isArray(data.page)) throw new Error('未返回礼盒日历')
    page.value = data.page
  } catch {
    pageError.value = '礼盒日历读取失败。'
  }
}

async function openGift(selectedDay) {
  const request = ++giftRequest
  if (!opened.value) trigger = document.activeElement
  day.value = selectedDay
  gift.value = null
  giftError.value = ''
  copyFeedback.value = ''
  giftLoading.value = true
  opened.value = true
  try {
    const response = await props.api.post(`plugin/${props.pluginId}/gift/${selectedDay}`, {}, { feedback: 'silent' })
    if (request !== giftRequest) return
    if (!response.success || response.data?.day !== selectedDay) {
      throw new Error(response.success ? '礼盒详情日期不符。' : response.message)
    }
    gift.value = response.data
  } catch (error) {
    if (request !== giftRequest) return
    giftError.value = error?.message || '礼盒详情读取失败。'
  } finally {
    if (request === giftRequest) giftLoading.value = false
  }
}

watch(opened, async visible => {
  if (visible) return
  giftRequest++
  const target = trigger
  trigger = null
  await nextTick()
  if (target?.isConnected) target.focus({ preventScroll: true })
})

async function handleAction(action) {
  const selectedDay = action.api.match(/\/gift\/(\d+)$/)?.[1]
  if (selectedDay) {
    await openGift(Number(selectedDay))
    return
  }
  running.value = true
  try {
    await props.api.post(action.api, action.params ?? {})
  } catch {
    // The host reports action errors.
  } finally {
    await loadPage()
    running.value = false
  }
}

async function copyPrompt() {
  if (!gift.value?.prompt) return
  try {
    await navigator.clipboard.writeText(gift.value.prompt)
    copyFeedback.value = '已复制'
  } catch {
    if (promptText.value) window.getSelection()?.selectAllChildren(promptText.value)
    copyFeedback.value = '提示词已选中，请使用系统复制。'
  }
}

onMounted(loadPage)
</script>

<template>
  <VProgressLinear v-if="running || (!page.length && !pageError)" indeterminate class="mb-2" />
  <VAlert v-if="pageError" variant="tonal" type="warning" class="mb-3">
    {{ pageError }}
    <VBtn variant="text" @click="loadPage">重试</VBtn>
  </VAlert>
  <SchemaNode v-for="(node, index) in page" :key="index" :node="node" :busy="running" @action="handleAction" />

  <VDialog v-model="opened" max-width="560" scrollable :aria-label="`12 月 ${day} 日礼盒`">
    <VCard rounded="xl">
      <VCardTitle class="py-4 font-weight-bold">12 月 {{ day }} 日礼盒</VCardTitle>
      <VDivider />
      <VCardText class="py-4">
        <VProgressLinear v-if="giftLoading" indeterminate />
        <VAlert v-else-if="giftError" variant="tonal" type="warning">
          {{ giftError }}
          <VBtn variant="text" @click="openGift(day)">重试</VBtn>
        </VAlert>
        <template v-else-if="gift">
          <div class="frds-gift-reward rounded-lg px-4 py-3">
            <span class="text-body-2">已领取</span>
            <strong v-if="gift.reward != null" class="text-h5 font-weight-bold mx-2">{{ numberFormat.format(gift.reward) }}</strong>
            <span v-if="gift.reward != null" class="text-body-2">魔力</span>
            <div v-if="gift.formula" class="text-body-2 text-medium-emphasis mt-2">{{ gift.formula }}</div>
          </div>
          <template v-if="gift.prompt">
            <h3 class="text-subtitle-2 font-weight-bold mt-4 mb-2">提示词</h3>
            <div ref="promptText" class="frds-gift-prompt text-body-2 rounded-lg pa-3">{{ gift.prompt }}</div>
          </template>
        </template>
      </VCardText>
      <VDivider />
      <VCardActions class="px-4 py-3 d-flex flex-wrap ga-2">
        <VChip v-if="gift?.likes != null" size="small" variant="tonal" prepend-icon="mdi-thumb-up-outline">
          点赞 · {{ numberFormat.format(gift.likes) }} 人
        </VChip>
        <VSpacer />
        <VBtn v-if="gift?.prompt" prepend-icon="mdi-content-copy" variant="tonal" color="primary" @click="copyPrompt">
          {{ copyFeedback === '已复制' ? '已复制' : '复制提示词' }}
        </VBtn>
        <VBtn variant="text" @click="opened = false">关闭</VBtn>
        <div v-if="copyFeedback && copyFeedback !== '已复制'" role="status" class="text-caption text-medium-emphasis text-end w-100">
          {{ copyFeedback }}
        </div>
      </VCardActions>
    </VCard>
  </VDialog>
</template>

<style scoped>
.frds-gift-reward { background: rgba(var(--v-theme-success), .09); }
.frds-gift-prompt {
  background: rgba(var(--v-theme-on-surface), .06);
  line-height: 1.65;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
