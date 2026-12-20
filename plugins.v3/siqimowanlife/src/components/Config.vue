<template>
  <section class="sq-app" aria-label="思齐魔丸重启人生配置">
    <header class="sq-topbar"><div class="sq-heading"><div class="sq-brand"><v-icon icon="mdi-flask-outline" size="24" /></div><div><h2>思齐魔丸重启人生 · 配置</h2><p>按阶段选择内卷、躺平或随机</p></div></div><div class="sq-actions"><v-btn variant="tonal" size="small" @click="emit('switch','page')"><v-icon icon="mdi-view-dashboard-outline" size="18" /><span class="sq-button-label">状态页</span></v-btn><v-btn color="#8e44ad" variant="tonal" size="small" prepend-icon="mdi-content-save-outline" :loading="saving" :disabled="!loaded || saving" @click="saveConfig">保存</v-btn><v-btn variant="text" size="small" aria-label="关闭" @click="emit('close')"><v-icon icon="mdi-close" size="18" /></v-btn></div></header>
    <v-alert v-if="message" :type="messageType" density="compact" variant="tonal" closable role="status" @click:close="message=''">{{ message }}</v-alert>
    <v-progress-linear v-if="loading" indeterminate color="#8e44ad" />
    <fieldset class="sq-form" :disabled="!loaded || saving">
      <section class="sq-card"><div class="sq-card-heading"><h3><v-icon icon="mdi-toggle-switch-outline" size="18" color="#8e44ad" />运行设置</h3></div><div class="sq-switch-grid sq-card-body"><label v-for="item in switches" :key="item.key" class="sq-switch" :class="{'sq-switch-active':config[item.key]}" :style="{'--sq-accent':item.accent}"><div><v-icon :icon="item.icon" size="20" /><span><strong>{{ item.label }}</strong><small>{{ item.description }}</small></span></div><v-switch v-model="config[item.key]" :color="item.color" :aria-label="item.label" :disabled="!loaded || saving" density="compact" hide-details /></label></div></section>
      <section class="sq-card"><div class="sq-card-heading"><h3><v-icon icon="mdi-calendar-clock-outline" size="18" color="#27865d" />定时与保护</h3></div><div class="sq-fields"><v-text-field v-model="config.cron" label="运行 Cron" placeholder="0 9 * * *" density="compact" variant="outlined" hint="启用插件后按此时间自动运行，默认每天 09:00；启用开关默认关闭" persistent-hint /><v-text-field v-model.number="config.max_runs" label="每轮最多重启次数" type="number" min="1" max="200" density="compact" variant="outlined" hint="默认1次，持续运行开启后仍受200次安全上限约束" persistent-hint /><v-text-field v-model.number="config.reserve_pills" label="保留魔丸数量" type="number" min="0" max="209" density="compact" variant="outlined" hint="达到此数量后停止自动重启，默认0" persistent-hint /></div></section>
      <section class="sq-card"><div class="sq-card-heading"><h3><v-icon icon="mdi-gamepad-variant-outline" size="18" color="#b66b2a" />五个阶段策略</h3></div><div class="sq-fields sq-stage-grid"><v-select v-for="stage in stages" :key="stage.key" v-model="config[stage.key]" :items="choices" :label="stage.name" density="compact" variant="outlined" hide-details /></div><p class="sq-hint sq-card-body">随机会在每个阶段独立选择一次。幸福值低于400时站点会立即结束本局并不给收益，插件会记录结局并继续执行下一局。</p></section>
      <section class="sq-card"><div class="sq-card-heading"><h3><v-icon icon="mdi-cookie-outline" size="18" color="#9b680a" />站点连接</h3></div><div class="sq-fields"><v-text-field v-model="config.cookie" :type="showCookie?'text':'password'" label="思齐 Cookie" autocomplete="off" density="compact" variant="outlined" :append-inner-icon="showCookie?'mdi-eye-off-outline':'mdi-eye-outline'" @click:append-inner="showCookie=!showCookie" hint="留空时读取 MoviePilot 站点管理中的思齐 Cookie" persistent-hint /></div></section>
    </fieldset>
    <footer class="sq-footer"><span>v1.0.1 · xchenya</span><v-btn variant="text" size="small" :disabled="!loaded || saving" :loading="saving" @click="saveConfig">保存配置</v-btn></footer>
  </section>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
const props = defineProps({ api: Object, pluginId: { type: String, default: 'SiQiMowanLife' } })
const emit = defineEmits(['switch','close','config-updated'])
const config = reactive({ enabled:false, notify:true, run_once:false, cron:'0 9 * * *', max_runs:1, until_pills_exhausted:false, reserve_pills:0, stage1:'random', stage2:'random', stage3:'random', stage4:'random', stage5:'random', cookie:'' })
const loading = ref(false), loaded = ref(false), saving = ref(false), showCookie = ref(false), message = ref(''), messageType = ref('info')
const choices = [{ title:'随机', value:'random' }, { title:'内卷', value:'roll' }, { title:'躺平', value:'rest' }]
const stages = [{key:'stage1',name:'幼年'},{key:'stage2',name:'少年'},{key:'stage3',name:'青年'},{key:'stage4',name:'中年'},{key:'stage5',name:'老年'}]
const switches = [
  {key:'enabled',label:'启用定时运行',description:'按 Cron 自动重启人生',icon:'mdi-power-plug-outline',accent:'142,68,173',color:'#8e44ad'},
  {key:'until_pills_exhausted',label:'持续运行到魔丸不足',description:'按保护数量连续重启多局',icon:'mdi-infinity',accent:'39,134,93',color:'#27865d'},
  {key:'notify',label:'运行通知',description:'通过 MP 发送结果通知',icon:'mdi-bell-outline',accent:'65,115,193',color:'#4173c1'},
  {key:'run_once',label:'保存后运行一次',description:'保存后立即启动一轮任务',icon:'mdi-play-circle-outline',accent:'182,107,42',color:'#b66b2a'},
]
const apiGet = p => props.api.get(`plugin/${props.pluginId}${p}`)
const apiPost = (p,b) => props.api.post(`plugin/${props.pluginId}${p}`,b)
function apply(value){ for(const key of Object.keys(config)) if(Object.hasOwn(value,key)) config[key]=value[key] }
function valid(value){ return typeof value?.enabled === 'boolean' && typeof value?.cron === 'string' && value.cron.trim() }
async function loadConfig(){ loading.value=true; loaded.value=false; try{ const result=await apiGet('/config'); if(!valid(result)) throw new Error('invalid'); apply(result); loaded.value=true; message.value='' }catch{ message.value='配置读取失败，请重新加载后再保存。'; messageType.value='error' }finally{ loading.value=false } }
async function saveConfig(){ if(!loaded.value || saving.value) return; saving.value=true; try{ const result=await apiPost('/config',{...config,cookie:config.cookie||''}); if(result?.success===false){ message.value=result.message||'配置未保存'; messageType.value='error'; return } if(!result?.config || !valid(result.config)) throw new Error('unconfirmed'); apply(result.config); emit('config-updated',result.config); message.value=result.message||'配置已保存'; messageType.value='success' }catch(error){ message.value=error?.response?.status===422?'设置格式不正确，请检查 Cron 和数量。':'保存结果未能确认，请重新加载核对。'; messageType.value='error'; if(error?.response?.status!==422) loaded.value=false }finally{ saving.value=false } }
onMounted(loadConfig)
</script>
<style scoped src="../style.css"></style>
