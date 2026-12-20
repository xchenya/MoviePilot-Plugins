import { importShared } from './__federation_fn_import-054b33c3.js';
import { _ as _export_sfc } from './_plugin-vue_export-helper-c4c0bc37.js';

const style_css_vue_type_style_index_0_src_b1ec222a_scoped_b1ec222a_lang = '';

const {resolveComponent:_resolveComponent,createVNode:_createVNode,createElementVNode:_createElementVNode,toDisplayString:_toDisplayString,createTextVNode:_createTextVNode,withCtx:_withCtx,openBlock:_openBlock,createBlock:_createBlock,createCommentVNode:_createCommentVNode,renderList:_renderList,Fragment:_Fragment,createElementBlock:_createElementBlock,normalizeStyle:_normalizeStyle} = await importShared('vue');


const _hoisted_1 = {
  class: "sq-app",
  "aria-label": "思齐魔丸重启人生"
};
const _hoisted_2 = { class: "sq-topbar" };
const _hoisted_3 = { class: "sq-heading" };
const _hoisted_4 = { class: "sq-brand" };
const _hoisted_5 = { class: "sq-actions" };
const _hoisted_6 = { class: "sq-stats" };
const _hoisted_7 = { class: "sq-stat-icon" };
const _hoisted_8 = { class: "sq-card" };
const _hoisted_9 = { class: "sq-card-heading" };
const _hoisted_10 = { class: "sq-task-grid" };
const _hoisted_11 = { class: "sq-task" };
const _hoisted_12 = { class: "sq-task-heading" };
const _hoisted_13 = { class: "sq-result" };
const _hoisted_14 = { class: "sq-next" };
const _hoisted_15 = { class: "sq-task" };
const _hoisted_16 = { class: "sq-task-heading" };
const _hoisted_17 = { class: "sq-result" };
const _hoisted_18 = { class: "sq-next" };
const _hoisted_19 = { class: "sq-card" };
const _hoisted_20 = { class: "sq-card-heading" };
const _hoisted_21 = { class: "sq-history" };
const _hoisted_22 = { class: "sq-time" };
const _hoisted_23 = {
  key: 0,
  class: "sq-empty"
};
const _hoisted_24 = { class: "sq-card sq-card-body" };
const _hoisted_25 = { class: "sq-footer" };

const {computed,onMounted,onUnmounted,ref} = await importShared('vue');


const _sfc_main = {
  __name: 'Page',
  props: {api:Object,pluginId:{type:String,default:'SiQiMowanLife'}},
  emits: ['switch','close'],
  setup(__props, { emit: __emit }) {

const props=__props; const emit=__emit;
const data=ref({stats:{},display:{}}), loading=ref(false), loaded=ref(false), starting=ref(false), message=ref(''), messageType=ref('info');
const view=computed(()=>data.value.display||{}), stats=computed(()=>data.value.stats||{}), history=computed(()=>[...(stats.value.history||[])].slice(-20).reverse());
const metrics=computed(()=>[{label:'剩余魔丸',value:number(stats.value.last_pills),icon:'mdi-flask-outline',accent:'142,68,173'},{label:'已运行人生',value:number(stats.value.total_runs),icon:'mdi-counter',accent:'65,115,193'},{label:'累计收益',value:number(stats.value.total_profit),icon:'mdi-star-four-points-outline',accent:'182,107,42'},{label:'当前模式',value:view.value.until_pills_exhausted?'持续运行':'按轮次运行',icon:'mdi-strategy',accent:'39,134,93'}]);
const strategyText=computed(()=>['stage1','stage2','stage3','stage4','stage5'].map(k=>({random:'随机',roll:'内卷',rest:'躺平'}[view.value.strategies?.[Number(k.slice(-1))-1]||'random'])).join(' / '));
const apiGet=p=>props.api.get(`plugin/${props.pluginId}${p}`), apiPost=(p,b)=>props.api.post(`plugin/${props.pluginId}${p}`,b);
const number=v=>Number(v||0).toLocaleString('zh-CN');
function formatTime(v){if(!v)return '—'; const d=new Date(Number(v)*1000); return Number.isNaN(d.getTime())?'—':new Intl.DateTimeFormat('sv-SE',{timeZone:view.value.timezone||'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(d)}
function eventSummary(events){return (events||[]).map(e=>`${e.stage||'?'}:${e.choice==='roll'?'卷':'躺'}${e.name?`·${e.name}`:''}`).join('，')||'—'}
async function refresh(){if(loading.value)return; loading.value=true; try{const r=await apiGet('/stats'); if(!r?.success)throw new Error('invalid'); data.value=r.data; loaded.value=true;}catch{message.value='读取面板失败，请稍后刷新。';messageType.value='error';}finally{loading.value=false;}}
async function runOnce(){if(starting.value||view.value.running||!loaded.value)return;starting.value=true;try{const r=await apiPost('/run');message.value=r?.message||'任务已启动';messageType.value=r?.success?'info':'warning';}catch{message.value='运行请求未能确认，请刷新核对。';messageType.value='warning';}finally{starting.value=false;await refresh();}}
onMounted(refresh); onUnmounted(()=>{});

return (_ctx, _cache) => {
  const _component_v_icon = _resolveComponent("v-icon");
  const _component_v_chip = _resolveComponent("v-chip");
  const _component_v_btn = _resolveComponent("v-btn");
  const _component_v_alert = _resolveComponent("v-alert");
  const _component_v_progress_linear = _resolveComponent("v-progress-linear");
  const _component_v_table = _resolveComponent("v-table");

  return (_openBlock(), _createElementBlock("section", _hoisted_1, [
    _createElementVNode("header", _hoisted_2, [
      _createElementVNode("div", _hoisted_3, [
        _createElementVNode("div", _hoisted_4, [
          _createVNode(_component_v_icon, {
            icon: "mdi-flask-outline",
            size: "24"
          })
        ]),
        _createElementVNode("div", null, [
          _createElementVNode("h2", null, [
            _cache[3] || (_cache[3] = _createTextVNode("思齐魔丸重启人生 ", -1)),
            _createVNode(_component_v_chip, {
              size: "x-small",
              variant: "tonal",
              color: view.value.enabled?'#8e44ad':undefined
            }, {
              default: _withCtx(() => [
                _createTextVNode(_toDisplayString(view.value.enabled?'已启用':'手动模式'), 1)
              ]),
              _: 1
            }, 8, ["color"])
          ]),
          _cache[4] || (_cache[4] = _createElementVNode("p", null, "用魔丸探索内卷与躺平的收益", -1))
        ])
      ]),
      _createElementVNode("div", _hoisted_5, [
        _createVNode(_component_v_btn, {
          variant: "tonal",
          size: "small",
          loading: loading.value,
          onClick: refresh
        }, {
          default: _withCtx(() => [
            _createVNode(_component_v_icon, {
              icon: "mdi-refresh",
              size: "18"
            }),
            _cache[5] || (_cache[5] = _createElementVNode("span", { class: "sq-button-label" }, "刷新", -1))
          ]),
          _: 1
        }, 8, ["loading"]),
        _createVNode(_component_v_btn, {
          variant: "tonal",
          size: "small",
          "aria-label": "配置",
          onClick: _cache[0] || (_cache[0] = $event => (emit('switch','config')))
        }, {
          default: _withCtx(() => [
            _createVNode(_component_v_icon, {
              icon: "mdi-cog-outline",
              size: "18"
            }),
            _cache[6] || (_cache[6] = _createElementVNode("span", { class: "sq-button-label" }, "配置", -1))
          ]),
          _: 1
        }),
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
          variant: "tonal",
          density: "compact",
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
    (loading.value&&!loaded.value)
      ? (_openBlock(), _createBlock(_component_v_progress_linear, {
          key: 1,
          indeterminate: "",
          color: "#8e44ad"
        }))
      : _createCommentVNode("", true),
    _createElementVNode("div", _hoisted_6, [
      (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(metrics.value, (item) => {
        return (_openBlock(), _createElementBlock("article", {
          key: item.label,
          class: "sq-stat",
          style: _normalizeStyle({'--sq-accent':item.accent})
        }, [
          _createElementVNode("div", _hoisted_7, [
            _createVNode(_component_v_icon, {
              icon: item.icon,
              size: "22"
            }, null, 8, ["icon"])
          ]),
          _createElementVNode("div", null, [
            _createElementVNode("p", null, _toDisplayString(item.label), 1),
            _createElementVNode("strong", null, _toDisplayString(loaded.value?item.value:'—'), 1)
          ])
        ], 4))
      }), 128))
    ]),
    _createElementVNode("section", _hoisted_8, [
      _createElementVNode("div", _hoisted_9, [
        _createElementVNode("h3", null, [
          _createVNode(_component_v_icon, {
            icon: "mdi-calendar-clock-outline",
            size: "18"
          }),
          _cache[7] || (_cache[7] = _createTextVNode("运行状态", -1))
        ]),
        _createVNode(_component_v_btn, {
          color: "#8e44ad",
          variant: "tonal",
          size: "small",
          loading: starting.value||view.value.running,
          disabled: !loaded.value||starting.value||view.value.running,
          "prepend-icon": "mdi-play",
          onClick: runOnce
        }, {
          default: _withCtx(() => [...(_cache[8] || (_cache[8] = [
            _createTextVNode("立即运行", -1)
          ]))]),
          _: 1
        }, 8, ["loading", "disabled"])
      ]),
      _createElementVNode("div", _hoisted_10, [
        _createElementVNode("article", _hoisted_11, [
          _createElementVNode("div", _hoisted_12, [
            _createVNode(_component_v_icon, {
              icon: "mdi-strategy",
              color: "#8e44ad",
              size: "20"
            }),
            _cache[9] || (_cache[9] = _createElementVNode("h4", null, "阶段策略", -1)),
            _createVNode(_component_v_chip, {
              size: "x-small",
              variant: "tonal",
              color: "#8e44ad"
            }, {
              default: _withCtx(() => [
                _createTextVNode(_toDisplayString(strategyText.value), 1)
              ]),
              _: 1
            })
          ]),
          _createElementVNode("p", _hoisted_13, _toDisplayString(stats.value.last_result||'尚未执行'), 1),
          _createElementVNode("div", _hoisted_14, [
            _cache[10] || (_cache[10] = _createElementVNode("span", null, "运行方式", -1)),
            _createElementVNode("strong", null, _toDisplayString(view.value.until_pills_exhausted?'持续到保留数量':'每轮'+(view.value.max_runs||1)+'局'), 1)
          ])
        ]),
        _createElementVNode("article", _hoisted_15, [
          _createElementVNode("div", _hoisted_16, [
            _createVNode(_component_v_icon, {
              icon: "mdi-shield-check-outline",
              color: "#27865d",
              size: "20"
            }),
            _cache[11] || (_cache[11] = _createElementVNode("h4", null, "安全保护", -1)),
            _createVNode(_component_v_chip, {
              size: "x-small",
              variant: "tonal",
              color: "#27865d"
            }, {
              default: _withCtx(() => [
                _createTextVNode(_toDisplayString(stats.value.uncertain?'待核对':'正常'), 1)
              ]),
              _: 1
            })
          ]),
          _createElementVNode("p", _hoisted_17, _toDisplayString(stats.value.uncertain?'上次选择回执不确定，已停止自动重试':'每次人生结束后记录收益，不盲目重放未知请求'), 1),
          _createElementVNode("div", _hoisted_18, [
            _cache[12] || (_cache[12] = _createElementVNode("span", null, "保留魔丸", -1)),
            _createElementVNode("strong", null, _toDisplayString(view.value.reserve_pills??0) + " 颗", 1)
          ])
        ])
      ])
    ]),
    _createElementVNode("section", _hoisted_19, [
      _createElementVNode("div", _hoisted_20, [
        _createElementVNode("h3", null, [
          _createVNode(_component_v_icon, {
            icon: "mdi-history",
            size: "18"
          }),
          _cache[13] || (_cache[13] = _createTextVNode("最近人生记录", -1))
        ])
      ]),
      _createElementVNode("div", _hoisted_21, [
        _createVNode(_component_v_table, {
          density: "compact",
          hover: ""
        }, {
          default: _withCtx(() => [
            _cache[14] || (_cache[14] = _createElementVNode("thead", null, [
              _createElementVNode("tr", null, [
                _createElementVNode("th", null, "时间"),
                _createElementVNode("th", null, "结局"),
                _createElementVNode("th", null, "收益"),
                _createElementVNode("th", null, "事件轨迹")
              ])
            ], -1)),
            _createElementVNode("tbody", null, [
              (_openBlock(true), _createElementBlock(_Fragment, null, _renderList(history.value, (record, index) => {
                return (_openBlock(), _createElementBlock("tr", { key: index }, [
                  _createElementVNode("td", _hoisted_22, _toDisplayString(formatTime(record.time)), 1),
                  _createElementVNode("td", null, _toDisplayString(record.message||'已结算'), 1),
                  _createElementVNode("td", null, [
                    _createElementVNode("strong", null, _toDisplayString(number(record.profit)) + " 魔力", 1)
                  ]),
                  _createElementVNode("td", null, _toDisplayString(eventSummary(record.events)), 1)
                ]))
              }), 128))
            ])
          ]),
          _: 1
        }),
        (!history.value.length)
          ? (_openBlock(), _createElementBlock("p", _hoisted_23, "暂无人生记录"))
          : _createCommentVNode("", true)
      ])
    ]),
    _createElementVNode("section", _hoisted_24, [
      _createElementVNode("h3", null, [
        _createVNode(_component_v_icon, {
          icon: "mdi-information-outline",
          size: "18"
        }),
        _cache[15] || (_cache[15] = _createTextVNode("已确认的游戏规则", -1))
      ]),
      _cache[16] || (_cache[16] = _createElementVNode("ul", { class: "sq-rules" }, [
        _createElementVNode("li", null, "每局消耗1颗魔丸，共5个阶段"),
        _createElementVNode("li", null, "幸福值低于400会立即结束，收益为0"),
        _createElementVNode("li", null, "完成5个阶段后，收益由最终财富和站点魔力加成结算"),
        _createElementVNode("li", null, "事件由服务端随机生成，插件只执行你配置的阶段策略")
      ], -1))
    ]),
    _createElementVNode("footer", _hoisted_25, [
      _createElementVNode("span", null, _toDisplayString(view.value.running?'任务运行中，结果将自动更新':'等待期间不访问站点'), 1),
      _createElementVNode("span", null, "v" + _toDisplayString(view.value.version||'1.0.1') + " · xchenya", 1)
    ])
  ]))
}
}

};
const Page = /*#__PURE__*/_export_sfc(_sfc_main, [['__scopeId',"data-v-b1ec222a"]]);

export { Page as default };
