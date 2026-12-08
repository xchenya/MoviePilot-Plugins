<script setup>
import { computed } from 'vue'
import FrdsCountdown from './Countdown.vue'

const props = defineProps({
  node: { type: Object, required: true },
  values: { type: Object, default: null },
  busy: Boolean,
})
const emit = defineEmits(['action'])
const component = computed(() => props.node.component === 'FrdsCountdown' ? FrdsCountdown : props.node.component)
const visible = computed(() => !props.node.props?.show || props.values?.cookie_source === 'custom')
const componentProps = computed(() => {
  const { model, show, ...attrs } = props.node.props ?? {}
  if (model && props.values) attrs.modelValue = props.values[model]
  if (props.busy && props.node.events?.click) attrs.disabled = true
  return attrs
})
const handlers = computed(() => {
  const events = {}
  const model = props.node.props?.model
  if (props.values && model) events['update:modelValue'] = value => { props.values[model] = value }
  if (props.node.events?.click) events.click = () => emit('action', props.node.events.click)
  return events
})
</script>

<template>
  <component :is="component" v-if="visible" v-bind="componentProps" v-on="handlers">
    {{ node.text }}
    <SchemaNode
      v-for="(child, index) in node.content || []"
      :key="index"
      :node="child"
      :values="values"
      :busy="busy"
      @action="emit('action', $event)"
    />
  </component>
</template>
