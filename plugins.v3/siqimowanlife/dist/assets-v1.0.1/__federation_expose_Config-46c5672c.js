import { importShared } from './__federation_fn_import-054b33c3.js';
import { _ as _export_sfc } from './_plugin-vue_export-helper-c4c0bc37.js';

const style_css_vue_type_style_index_0_src_bed99430_scoped_bed99430_lang = '';

const {resolveComponent:_resolveComponent,createVNode:_createVNode,createElementVNode:_createElementVNode,withCtx:_withCtx,createTextVNode:_createTextVNode,toDisplayString:_toDisplayString,openBlock:_openBlock,createBlock:_createBlock,createCommentVNode:_createCommentVNode,renderList:_renderList,Fragment:_Fragment,createElementBlock:_createElementBlock,normalizeClass:_normalizeClass,normalizeStyle:_normalizeStyle} = await importShared('vue');


const _hoisted_1 = {
  class: "sq-app",
  "aria-label": "思齐魔丸重启人生配置"
};
const _hoisted_2 = { class: "sq-topbar" };
const _hoisted_3 = { class: "sq-heading" };
const _hoisted_4 = { class: "sq-brand" };
const _hoisted_5 = { class: "sq-actions" };
const _hoisted_6 = ["disabled"];
const _hoisted_7 = { class: "sq-card" };
const _hoisted_8 = { class: "sq-card-heading" };
const _hoisted_9 = { class: "sq-switch-grid sq-card-body" };
const _hoisted_10 = { class: "sq-card" };
const _hoisted_11 = { class: "sq-card-heading" };
const _hoisted_12 = { class: "sq-fields" };
const _hoisted_13 = { class: "sq-card" };
const _hoisted_14 = { class: "sq-card-heading" };
const _hoisted_15 = { class: "sq-fields sq-stage-grid" };
const _hoisted_16 = { class: "sq-card" };
const _hoisted_17 = { class: "sq-card-heading" };
const _hoisted_18 = { class: "sq-fields" };
const _hoisted_19 = { class: "sq-footer" };

const {onMounted,reactive,ref} = await importShared('vue');


const _sfc_main = {
  __name: 'Config',
  props: { api: Object, pluginId: { type: String, default: 'SiQiMowanLife' } },
  emits: ['switch','close','config-updated'],
  setup(__props, { emit: __emit }) {

const props = __props;
const emit = __emit;
const config = reactive({ enabled:false, notify:true, run_once:false, cron:'0 9 * * *', max_runs:1, until_pills_exhausted:false, reserve_pills:0, stage1:'random', stage2:'random', stage3:'random', stage4:'random', stage5:'random', cookie:'' });
const loading = ref(false), loaded = ref(false), saving = ref(false), showCookie = ref(false), message = ref(''), messageType = ref('info');
const choices = [{ title:'随机', value:'random' }, { title:'内卷', value:'roll' }, { title:'躺平', value:'rest' }];
const stages = [{key:'stage1',name:'幼年'},{key:'stage2',name:'少年'},{key:'stage3',name:'青年'},{key:'stage4',name:'中年'},{key:'stage5',name:'老年'}];
const switches = [
  {key:'enabled',label:'启用定时运行',description:'按 Cron 自动重启人生',icon:'mdi-power-plug-outline',accent:'142,68,173',color:'#8e44ad'},
  {key:'until_pills_exhausted',label:'持续运行到魔丸不足',description:'按保护数量连续重启多局',icon:'mdi-infinity',accent:'39,134,93',color:'#27865d'},
  {key:'notify',label:'运行通知',description:'通过 MP 发送结果通知',icon:'mdi-bell-outline',accent:'65,115,193',color:'#4173c1'},
  {key:'run_once',label:'保存后运行一次',description:'保存后立即启动一轮任务',icon:'mdi-play-circle-outline',accent:'182,107,42',color:'#b66b2a'},
];
const apiGet = p => props.api.get(`plugin/${props.pluginId}${p}`);
const apiPost = (p,b) => props.api.post(`plugin/${props.pluginId}${p}`,b);
function apply(value){ for(const key of Object.keys(config)) if(Object.hasOwn(value,key)) config[key]=value[key]; }
function valid(value){ return typeof value?.enabled === 'boolean' && typeof value?.cron === 'string' && value.cron.trim() }
async function loadConfig(){ loading.value=true; loaded.value=false; try{ const result=await apiGet('/config'); if(!valid(result)) throw new Error('invalid'); apply(result); loaded.value=true; message.value=''; }catch{ message.value='配置读取失败，请重新加载后再保存。'; messageType.value='error'; }finally{ loading.value=false; } }
async function saveConfig(){ if(!loaded.value || saving.value) return; saving.value=true; try{ const result=await apiPost('/config',{...config,cookie:config.cookie||''}); if(result?.success===false){ message.value=result.message||'配置未保存'; messageType.value='error'; return } if(!result?.config || !valid(result.config)) throw new Error('unconfirmed'); apply(result.config); emit('config-updated',result.config); message.value=result.message||'配置已保存'; messageType.value='success'; }catch(error){ message.value=error?.response?.status===422?'设置格式不正确，请检查 Cron 和数量。':'保存结果未能确认，请重新加载核对。'; messageType.value='error'; if(error?.response?.status!==422) loaded.value=false; }finally{ saving.value=false; } }
onMounted(loadConfig);

return (_ctx, _cache) => {
  const _component_v_icon = _resolveComponent("v-icon");
  const _component_v_btn = _resolveComponent("v-btn");
  const _component_v_alert = _resolveComponent("v-alert");
  const _component_v_progress_linear = _resolveComponent("v-progress-linear");
  const _component_v_switch = _resolveComponent("v-switch");
  const _component_v_text_field = _resolveComponent("v-text-field");
  const _component_v_select = _resolveComponent("v-select");

  return (_openBlock(), _createElementBlock("section", _hoisted_1, [
    _createElementVNode("header", _hoisted_2, [
      _createElementVNode("div", _hoisted_3, [
        _createElementVNode("div", _hoisted_4, [
          _createVNode(_component_v_icon, {
            icon: "mdi-flask-outline",
            size: "24"
          })
        ]),
        _cache[8] || (_cache[8] = _createElementVNode("div", null, [
          _createElementVNode("h2", null, "思齐魔丸重启人生 · 配置"),
          _createElementVNode("p", null, "按阶段选择内卷、躺平或随机")
        ], -1))
      ]),
      _createElementVNode("div", _hoisted_5, [
        _createVNode(_component_v_btn, {
          variant: "tonal",
          size: "small",
          onClick: _cache[0] || (_cache[0] = $event => (emit('switch','page')))
        }, {
          default: _withCtx(() => [
            _createVNode(_component_v_icon, {
              icon: "mdi-view-dashboard-outline",
              size: "18"
            }),
            _cache[9] || (_cache[9] = _createElementVNode("span", { class: "sq-button-label" }, "状态页", -1))
          ]),
          _: 1
        }),
        _createVNode(_component_v_btn, {
          color: "#8e44ad",
          variant: "tonal",
          size: "small",
          "prepend-icon": "mdi-content-save-outline",
          loading: saving.value,
          disabled: !loaded.value || saving.value,
          onClick: saveConfig
        }, {
          default: _withCtx(() => [...(_cache[10] || (_cache[10] = [
            _createTextVNode("保存", -1)
          ]))]),
          _: 1
        }, 8, ["loading", "disabled"]),
        _createVNode(_component_v_btn, {
          variant: "text",
          size: "small",
          "aria-label": "关闭",
          onClick: _cache[1] || (_cache[1] = $event => (emit('close')))
        }, {
          default: _withCtx(() => [
            _createVNode(_component_v_icon, {
              icon: "mdi-close",
              size: "18"
            })
          ]),
          _: 1
        })
      ])
    ]),
    (message.value)
      ? (_openBlock(), _createBlock(_component_v_alert, {
          key: 0,
          type: messageType.value,
          density: "compact",
          variant: "tonal",
          closable: "",
          role: "status",
          "onClick:close": _cache[2] || (_cache[2] = $event => (message.value=''))
        }, {
          default: _withCtx(() => [
            _createTextVNode(_toDisplayString(message.value), 1)
          ]),
          _: 1
        }, 8, ["type"]))
      : _createCommentVNode("", true),
    (loading.value)
      ? (_openBlock(), _createBlock(_component_v_progress_linear, {
          key: 1,
          indeterminate: "",
          color: "#8e44ad"
        }))
      : _createCommentVNode("", true),
    _createElementVNode("fieldset", {
      class: "sq-form",
      disabled: !loaded.value || saving.value
    }, [
      _createElementVNode("section", _hoisted_7, [
        _createElementVNode("div", _hoisted_8, [
          _createElementVNode("h3", null, [
            _createVNode(_component_v_icon, {
              icon: "mdi-toggle-switch-outline",
              size: "18",
              color: "#8e44ad"
            }),
            _cache[11] || (_cache[11] = _createTextVNode("运行设置", -1))
          ])
        ]),
        _createElementVNode("div", _hoisted_9, [
          (_openBlock(), _createElementBlock(_Fragment, null, _renderList(switches, (item) => {
            return _createElementVNode("label", {
              key: item.key,
              class: _normalizeClass(["sq-switch", {'sq-switch-active':config[item.key]}]),
              style: _normalizeStyle({'--sq-accent':item.accent})
            }, [
              _createElementVNode("div", null, [
                _createVNode(_component_v_icon, {
                  icon: item.icon,
                  size: "20"
                }, null, 8, ["icon"]),
                _createElementVNode("span", null, [
                  _createElementVNode("strong", null, _toDisplayString(item.label), 1),
                  _createElementVNode("small", null, _toDisplayString(item.description), 1)
                ])
              ]),
              _createVNode(_component_v_switch, {
                modelValue: config[item.key],
                "onUpdate:modelValue": $event => ((config[item.key]) = $event),
                color: item.color,
                "aria-label": item.label,
                disabled: !loaded.value || saving.value,
                density: "compact",
                "hide-details": ""
              }, null, 8, ["modelValue", "onUpdate:modelValue", "color", "aria-label", "disabled"])
            ], 6)
          }), 64))
        ])
      ]),
      _createElementVNode("section", _hoisted_10, [
        _createElementVNode("div", _hoisted_11, [
          _createElementVNode("h3", null, [
            _createVNode(_component_v_icon, {
              icon: "mdi-calendar-clock-outline",
              size: "18",
              color: "#27865d"
            }),
            _cache[12] || (_cache[12] = _createTextVNode("定时与保护", -1))
          ])
        ]),
        _createElementVNode("div", _hoisted_12, [
          _createVNode(_component_v_text_field, {
            modelValue: config.cron,
            "onUpdate:modelValue": _cache[3] || (_cache[3] = $event => ((config.cron) = $event)),
            label: "运行 Cron",
            placeholder: "0 9 * * *",
            density: "compact",
            variant: "outlined",
            hint: "启用插件后按此时间自动运行，默认每天 09:00；启用开关默认关闭",
            "persistent-hint": ""
          }, null, 8, ["modelValue"]),
          _createVNode(_component_v_text_field, {
            modelValue: config.max_runs,
            "onUpdate:modelValue": _cache[4] || (_cache[4] = $event => ((config.max_runs) = $event)),
            modelModifiers: { number: true },
            label: "每轮最多重启次数",
            type: "number",
            min: "1",
            max: "200",
            density: "compact",
            variant: "outlined",
            hint: "默认1次，持续运行开启后仍受200次安全上限约束",
            "persistent-hint": ""
          }, null, 8, ["modelValue"]),
          _createVNode(_component_v_text_field, {
            modelValue: config.reserve_pills,
            "onUpdate:modelValue": _cache[5] || (_cache[5] = $event => ((config.reserve_pills) = $event)),
            modelModifiers: { number: true },
            label: "保留魔丸数量",
            type: "number",
            min: "0",
            max: "209",
            density: "compact",
            variant: "outlined",
            hint: "达到此数量后停止自动重启，默认0",
            "persistent-hint": ""
          }, null, 8, ["modelValue"])
        ])
      ]),
      _createElementVNode("section", _hoisted_13, [
        _createElementVNode("div", _hoisted_14, [
          _createElementVNode("h3", null, [
            _createVNode(_component_v_icon, {
              icon: "mdi-gamepad-variant-outline",
              size: "18",
              color: "#b66b2a"
            }),
            _cache[13] || (_cache[13] = _createTextVNode("五个阶段策略", -1))
          ])
        ]),
        _createElementVNode("div", _hoisted_15, [
          (_openBlock(), _createElementBlock(_Fragment, null, _renderList(stages, (stage) => {
            return _createVNode(_component_v_select, {
              key: stage.key,
              modelValue: config[stage.key],
              "onUpdate:modelValue": $event => ((config[stage.key]) = $event),
              items: choices,
              label: stage.name,
              density: "compact",
              variant: "outlined",
              "hide-details": ""
            }, null, 8, ["modelValue", "onUpdate:modelValue", "label"])
          }), 64))
        ]),
        _cache[14] || (_cache[14] = _createElementVNode("p", { class: "sq-hint sq-card-body" }, "随机会在每个阶段独立选择一次。幸福值低于400时站点会立即结束本局并不给收益，插件会记录结局并继续执行下一局。", -1))
      ]),
      _createElementVNode("section", _hoisted_16, [
        _createElementVNode("div", _hoisted_17, [
          _createElementVNode("h3", null, [
            _createVNode(_component_v_icon, {
              icon: "mdi-cookie-outline",
              size: "18",
              color: "#9b680a"
            }),
            _cache[15] || (_cache[15] = _createTextVNode("站点连接", -1))
          ])
        ]),
        _createElementVNode("div", _hoisted_18, [
          _createVNode(_component_v_text_field, {
            modelValue: config.cookie,
            "onUpdate:modelValue": _cache[6] || (_cache[6] = $event => ((config.cookie) = $event)),
            type: showCookie.value?'text':'password',
            label: "思齐 Cookie",
            autocomplete: "off",
            density: "compact",
            variant: "outlined",
            "append-inner-icon": showCookie.value?'mdi-eye-off-outline':'mdi-eye-outline',
            "onClick:appendInner": _cache[7] || (_cache[7] = $event => (showCookie.value=!showCookie.value)),
            hint: "留空时读取 MoviePilot 站点管理中的思齐 Cookie",
            "persistent-hint": ""
          }, null, 8, ["modelValue", "type", "append-inner-icon"])
        ])
      ])
    ], 8, _hoisted_6),
    _createElementVNode("footer", _hoisted_19, [
      _cache[17] || (_cache[17] = _createElementVNode("span", null, "v1.0.1 · xchenya", -1)),
      _createVNode(_component_v_btn, {
        variant: "text",
        size: "small",
        disabled: !loaded.value || saving.value,
        loading: saving.value,
        onClick: saveConfig
      }, {
        default: _withCtx(() => [...(_cache[16] || (_cache[16] = [
          _createTextVNode("保存配置", -1)
        ]))]),
        _: 1
      }, 8, ["disabled", "loading"])
    ])
  ]))
}
}

};
const Config = /*#__PURE__*/_export_sfc(_sfc_main, [['__scopeId',"data-v-bed99430"]]);

export { Config as default };
