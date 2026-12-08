<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({ remainingMs: { type: Number, required: true } })
const seconds = ref(0)

watch(() => props.remainingMs, (duration, _, onCleanup) => {
  const deadline = performance.now() + duration
  let timer
  function tick() {
    const remaining = Math.max(0, deadline - performance.now())
    seconds.value = Math.ceil(remaining / 1000)
    if (remaining > 0) timer = setTimeout(tick, remaining % 1000 || 1000)
  }
  tick()
  onCleanup(() => clearTimeout(timer))
}, { immediate: true })

const text = computed(() => {
  const twoDigits = value => String(value).padStart(2, '0')
  const days = Math.floor(seconds.value / 86400)
  const hours = Math.floor(seconds.value / 3600) % 24
  const minutes = Math.floor(seconds.value / 60) % 60
  return `${days} 天 ${twoDigits(hours)} 小时 ${twoDigits(minutes)} 分 ${twoDigits(seconds.value % 60)} 秒`
})
</script>

<template>
  <strong role="timer">{{ text }}</strong>
</template>
