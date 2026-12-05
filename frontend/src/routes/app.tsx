import { createFileRoute, useSearch } from '@tanstack/react-router'
import { BarChart3, Check, ChevronRight, ClipboardCheck, ClipboardList, Copy, Download, FileText, Image, Lightbulb, LoaderCircle, Maximize2, Minimize2, PanelRightClose, PanelRightOpen, Paperclip, Plus, RotateCcw, Search, Send, Sparkles, Upload, WandSparkles, X } from 'lucide-react'
import { useEffect, useRef, useState, type MouseEvent } from 'react'
import { AppShell, Tag } from '../components/AppShell'
import { evidences, questions } from '../data/demo'
import { useSSE } from '../hooks/useSSE'
import type { Reference, SSEEventType } from '../types/api'

interface WorkspaceTask {
 id: string
 title: string
 query: string
 mode: Mode
 status: 'draft' | 'completed'
 created_at: string
 updated_at: string
}

const ANSWER_TEXT = `AI 工具体验营的拉新转化表现最佳

在过去 6 场活动中，「AI 工具体验营」的报名转化率达到 41.2%，比同类活动平均水平高 17.4 个百分点。

它有效的三个原因：
1. 渠道与受众高度匹配：开发者社群贡献了 62% 的有效报名。
2. 利益点足够具体：「7 天完成一套可复用 AI 工作流」降低了决策成本。
3. 过程反馈降低流失：第 3 天成果展示让完课率提升至 68%。

可复用建议：保留「精准社群 + 7 天成果承诺 + 第 3 天成果展示」组合。`

async function copyToClipboard(text: string): Promise<void> {
 if (navigator.clipboard && window.isSecureContext) {
  await navigator.clipboard.writeText(text)
  return
 }
 const textarea = document.createElement('textarea')
 textarea.value = text
 textarea.setAttribute('readonly', '')
 textarea.style.position = 'fixed'
 textarea.style.opacity = '0'
 document.body.appendChild(textarea)
 textarea.select()
 const copied = document.execCommand('copy')
 textarea.remove()
 if (!copied) throw new Error('复制失败')
}

function loadTasks(): WorkspaceTask[] {
 if (typeof window === 'undefined') return []
 try { return JSON.parse(localStorage.getItem('yc-workspace-tasks') || '[]') as WorkspaceTask[] } catch { return [] }
}

export const Route = createFileRoute('/app')({ validateSearch:(s:Record<string,unknown>)=>({q:typeof s.q==='string'?s.q:'',mode:typeof s.mode==='string'?s.mode:'search'}), component: Workspace })
type Mode='search'|'plan'|'review'
const modes=[{id:'search',label:'智能检索',icon:Search},{id:'plan',label:'活动策划',icon:WandSparkles},{id:'review',label:'活动复盘',icon:ClipboardCheck}]

function Workspace(){
 const search=useSearch({from:'/app'}); const [mode,setMode]=useState<Mode>((search.mode as Mode)||'search'); const [query,setQuery]=useState(search.q||'找出过去转化率最高的拉新活动，它为什么有效？'); const [asked,setAsked]=useState(false); const [loading,setLoading]=useState(false); const [activeEv,setActiveEv]=useState(1); const [evidenceOpen,setEvidenceOpen]=useState(true); const [evidenceExpanded,setEvidenceExpanded]=useState(false); const [planStep,setPlanStep]=useState(1); const [reviewStep,setReviewStep]=useState(1); const [toast,setToast]=useState(''); const [tasks,setTasks]=useState<WorkspaceTask[]>(loadTasks); const [activeTaskId,setActiveTaskId]=useState<string|null>(null); const [streamedAnswer,setStreamedAnswer]=useState(''); const [references,setReferences]=useState<Reference[]>([]); const [isStreamActive,setIsStreamActive]=useState(false); const activeTaskIdRef=useRef<string|null>(null); const resetStream=()=>{setStreamedAnswer('');setReferences([]);setIsStreamActive(false)}
 const notify=(message:string)=>{setToast(message);window.setTimeout(()=>setToast(''),2600)}
 const persistTasks=(next:WorkspaceTask[])=>{setTasks(next);localStorage.setItem('yc-workspace-tasks',JSON.stringify(next))}
 const saveTask=(status:WorkspaceTask['status'])=>{
  const now=new Date().toISOString(); const title=query.trim().slice(0,26)||({search:'未命名检索',plan:'未命名策划',review:'未命名复盘'} as const)[mode]
  if(activeTaskId){persistTasks(tasks.map(task=>task.id===activeTaskId?{...task,title,query,mode,status,updated_at:now}:task));return activeTaskId}
  const task:WorkspaceTask={id:`task-${Date.now()}`,title,query,mode,status,created_at:now,updated_at:now};persistTasks([task,...tasks]);setActiveTaskId(task.id);return task.id
 }
 const completeTask=(taskId:string)=>{const now=new Date().toISOString();const current=loadTasks();persistTasks(current.map(task=>task.id===taskId?{...task,status:'completed',updated_at:now}:task))}
 const createTask=()=>{const now=new Date().toISOString();const task:WorkspaceTask={id:`task-${Date.now()}`,title:'新建运营任务',query:'',mode:'search',status:'draft',created_at:now,updated_at:now};persistTasks([task,...tasks]);setActiveTaskId(task.id);setMode('search');setQuery('');setAsked(false);setLoading(false);notify('新任务已创建并记录')}
 const openTask=(task:WorkspaceTask)=>{setActiveTaskId(task.id);setMode(task.mode);setQuery(task.query);setAsked(task.status==='completed');notify(`已打开「${task.title}」`)}
 const {send:sseSend,cancel:sseCancel}=useSSE({
   onEvent:(event:SSEEventType,payload:unknown)=>{
     switch(event){
       case 'retrieval':{const refs=(payload as {references?:Reference[]}|undefined)?.references||[];setReferences(refs);if(refs.length>0)setActiveEv(1);break}
       case 'thinking':break
       case 'content':{const text=(payload as {text?:string}|undefined)?.text||'';setStreamedAnswer(prev=>prev+text);break}
       case 'done':{const refs=(payload as {references?:Reference[]}|undefined)?.references||[];if(refs.length>0)setReferences(refs);break}
       case 'error':break
     }
   },
   onError:()=>{setLoading(false);setAsked(true);setIsStreamActive(false)},
   onComplete:()=>{setLoading(false);setAsked(true);setIsStreamActive(false);if(activeTaskIdRef.current)completeTask(activeTaskIdRef.current)},
 })
 const ask=()=>{if(!query.trim()){notify('请先输入一个运营问题');return}setLoading(true);setAsked(false);resetStream();setIsStreamActive(true);const taskId=saveTask('draft');activeTaskIdRef.current=taskId;void sseSend(query.trim())}
 const stopStream=()=>{sseCancel();setLoading(false);setAsked(true);setIsStreamActive(false)}
 useEffect(()=>{if(search.q){setQuery(search.q);setLoading(true);setAsked(false);resetStream();setIsStreamActive(true);const taskId=saveTask('draft');activeTaskIdRef.current=taskId;void sseSend(search.q)}},[])
 return <AppShell><div className="workspace-tabs">{modes.map(({id,label,icon:Icon})=><button key={id} className={mode===id?'active':''} onClick={()=>setMode(id as Mode)}><Icon/>{label}</button>)}<button className="evidence-toggle" onClick={()=>setEvidenceOpen(v=>!v)}>{evidenceOpen?<PanelRightClose/>:<PanelRightOpen/>}{evidenceOpen?'收起证据':'展开证据'}</button></div><div className={`workspace-grid ${!evidenceOpen?'evidence-closed':''} ${evidenceExpanded?'evidence-expanded':''}`}>
  <aside className="task-sidebar"><div className="side-label">当前任务</div><h3>{mode==='search'?'查找历史经验':mode==='plan'?'新活动策划':'活动复盘'}</h3>{mode!=='search'&&<div className="compact-steps">{Array.from({length:mode==='plan'?4:3},(_,i)=><i className={(mode==='plan'?planStep:reviewStep)>i?'done':''} key={i}/>)}</div>}<div className="side-label space-top">推荐提问</div>{questions.slice(0,4).map(q=><button className="suggestion" key={q} onClick={()=>{setMode('search');setQuery(q)}}><Lightbulb/>{q}<ChevronRight/></button>)}<div className="side-label space-top task-list-title"><span>任务记录</span><b>{tasks.length}</b></div><div className="task-records">{tasks.slice(0,5).map(task=><button className={activeTaskId===task.id?'active':''} key={task.id} onClick={()=>openTask(task)}><ClipboardList/><span><b>{task.title}</b><small>{task.status==='completed'?'已完成':'草稿'} · {new Date(task.updated_at).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}</small></span></button>)}{tasks.length===0&&<p>还没有任务记录</p>}</div><button className="new-chat" onClick={createTask}><Plus/>新建任务并记录</button></aside>
  <main className="work-main">{mode==='search'?<SearchView {...{query,setQuery,ask,asked,loading,setActiveEv,notify,streamedAnswer,references,isStreamActive,stopStream}}/>:mode==='plan'?<PlanView step={planStep} setStep={setPlanStep} notify={notify}/>:<ReviewView step={reviewStep} setStep={setReviewStep} notify={notify}/>}</main>
  {evidenceOpen&&<EvidencePanel {...{active:activeEv,onActive:setActiveEv,expanded:evidenceExpanded,onExpand:()=>setEvidenceExpanded(v=>!v),onClose:()=>setEvidenceOpen(false),references}}/>}
 </div>{toast&&<div className="toast"><Check/>{toast}</div>}</AppShell>
}

function SearchView({query,setQuery,ask,asked,loading,setActiveEv,notify,streamedAnswer='',references=[],isStreamActive=false,stopStream}:any){const copy=async(text:string,label:string)=>{try{await copyToClipboard(text);notify(`${label}已复制到剪贴板`)}catch{notify('复制失败，请检查浏览器剪贴板权限')}};const refCount=references.length||4;const hasStreamedAnswer=streamedAnswer.trim().length>0;const paragraphs=hasStreamedAnswer?streamedAnswer.split(/\n{2,}/).filter(Boolean):[];const busy=loading||isStreamActive;return <div className="search-view"><div className="work-heading"><span>智能检索</span><h1>从历史活动中，找到可靠答案</h1><p>同时检索方案、海报、话术、截图与复盘，每个结论均可追溯。</p></div><div className="question-box"><textarea value={query} onChange={e=>setQuery(e.target.value)} onKeyDown={e=>{if((e.metaKey||e.ctrlKey)&&e.key==='Enter')ask()}} placeholder="例如：上次拉新活动为什么有效？"/><div><span><Paperclip/>支持图文联合检索</span><button onClick={ask} disabled={busy}>{busy?<LoaderCircle className="spin"/>:<Send/>}{busy?'正在检索':'查找经验'}</button></div></div>{!asked&&!busy&&<div className="empty-guide"><div><Sparkles/></div><h2>你可以直接问一个运营问题</h2><p>云策会先理解你的目标，再从 6 个活动、42 份资料中寻找依据。</p></div>}{loading&&<div className="thinking-card"><div className="thinking-head"><LoaderCircle className="spin"/><b>正在分析历史经验</b><span>{references.length>0?`已检索 ${references.length} 个相关片段`:'正在检索历史资料...'}</span></div>{['理解问题与运营目标','检索相关活动与素材','比较历史数据与复盘结论'].map((x,i)=><div className="thinking-row" key={x}><Check/>{x}<small>{i===2?'进行中':'已完成'}</small></div>)}</div>}{asked&&<div className="answer-card"><div className="answer-head"><div><WandSparkles/></div><span><b>云策分析</b><small>基于 {refCount} 条历史证据 · 刚刚</small></span><button onClick={()=>void copy(hasStreamedAnswer?streamedAnswer:ANSWER_TEXT,'完整分析')}><Copy/>复制全文</button></div>{hasStreamedAnswer?paragraphs.map((p:string,i:number)=><p key={i}>{p}</p>):<><h2>AI 工具体验营的拉新转化表现最佳</h2><p>在过去 6 场活动中，「AI 工具体验营」的报名转化率达到 <strong>41.2%</strong>，比同类活动平均水平高 17.4 个百分点。<button className="cite" onClick={()=>setActiveEv(1)}>1</button></p><h3>它有效的三个原因</h3><ol><li><b>渠道与受众高度匹配。</b>开发者社群贡献了 62% 的有效报名，定向触达优于泛流量曝光。<button className="cite" onClick={()=>setActiveEv(2)}>2</button></li><li><b>利益点足够具体。</b>「7 天完成一套可复用 AI 工作流」比泛化的能力宣传更能降低决策成本。<button className="cite" onClick={()=>setActiveEv(3)}>3</button></li><li><b>过程反馈降低流失。</b>第 3 天的成果展示节点让用户感知进度，完课率提升至 68%。<button className="cite" onClick={()=>setActiveEv(4)}>4</button></li></ol><div className="advice"><Lightbulb/><div><b>可复用建议</b><p>下一次开发者拉新活动可以保留「精准社群 + 7 天成果承诺 + 第 3 天成果展示」组合，并把首屏文案改成具体可交付成果。</p></div></div></>}<div className="answer-actions">{isStreamActive?<button onClick={stopStream}><LoaderCircle className="spin"/>停止生成</button>:<button onClick={ask}><RotateCcw/>重新生成</button>}<button onClick={()=>void copy('AI 工具体验营转化率 41.2%，核心原因是精准社群、成果承诺和阶段反馈。','核心结论')}><Copy/>复制结论</button><button className="solid" onClick={()=>window.location.href='/app?mode=plan&q='}><WandSparkles/>基于此生成活动策划</button></div></div>}</div>}

function PlanView({step,setStep,notify}:any){const initial={theme:'AI 开发者 7 天社群拉新',audience:'一线开发者与 AI 工具爱好者',channel:'社群 + 小红书',budget:'2000',cycle:'7'};const [form,setForm]=useState(()=>{if(typeof window==='undefined')return initial;try{return JSON.parse(localStorage.getItem('yc-plan-draft')||'null')||initial}catch{return initial}});useEffect(()=>{localStorage.setItem('yc-plan-draft',JSON.stringify(form))},[form]);return <div className="journey"><JourneyHeader title="活动策划" current={step} labels={['填写需求','查看参考','生成方案','编辑导出']}/>{step===1&&<section className="form-card"><div className="form-title"><div><h2>先告诉云策，你准备做什么活动</h2><p>只需填写核心约束，其他细节会从历史高表现案例中补全。</p></div><button onClick={()=>setForm(initial)}><Sparkles/>智能填充示例</button></div><label>活动主题<input value={form.theme} onChange={e=>setForm({...form,theme:e.target.value})}/></label><div className="form-row"><label>目标用户<input value={form.audience} onChange={e=>setForm({...form,audience:e.target.value})}/></label><label>主要渠道<select value={form.channel} onChange={e=>setForm({...form,channel:e.target.value})}><option>社群 + 小红书</option><option>公众号 + 社群</option><option>直播 + 社群</option></select></label></div><div className="form-row"><label>预算（元）<input value={form.budget} onChange={e=>setForm({...form,budget:e.target.value})}/></label><label>活动周期（天）<input value={form.cycle} onChange={e=>setForm({...form,cycle:e.target.value})}/></label></div><button className="step-next" onClick={()=>form.theme.trim()?setStep(2):notify('请先填写活动主题')}>寻找参考活动 <ChevronRight/></button></section>}{step===2&&<ReferenceStep next={()=>setStep(3)}/>} {step===3&&<Generating next={()=>setStep(4)}/>} {step===4&&<Editor notify={notify}/>}</div>}
function JourneyHeader({title,current,labels}:any){return <><div className="work-heading compact"><span>任务旅程</span><h1>{title}</h1></div><div className="journey-steps">{labels.map((l:string,i:number)=><div className={current===i+1?'active':current>i+1?'done':''} key={l}><b>{current>i+1?<Check/>:i+1}</b><span>{l}</span>{i<labels.length-1&&<i/>}</div>)}</div></>}
function ReferenceStep({next}:any){return <section className="form-card"><div className="form-title"><div><h2>找到 3 个高相关历史活动</h2><p>已按受众、渠道、活动机制与历史效果综合排序。</p></div><Tag tone="green">匹配完成</Tag></div>{['AI 工具体验营','七天效率打卡','开发者线上分享'].map((x,i)=><div className="reference-row" key={x}><div className={`folder-thumb f${i}`}>YC</div><span><b>{x}</b><small>{['匹配度 94% · 报名转化率 41.2%','匹配度 86% · 完课率 68%','匹配度 79% · 观看 1,842 人'][i]}</small><p>{['精准社群 + 成果承诺，可复用首屏利益点','阶段反馈机制可降低 7 天任务流失','开发者嘉宾背书增强活动可信度'][i]}</p></span><input type="checkbox" defaultChecked/></div>)}<button className="step-next" onClick={next}>基于以上经验生成方案 <Sparkles/></button></section>}
function Generating({next}:any){useEffect(()=>{const t=setTimeout(next,1800);return()=>clearTimeout(t)},[]);return <section className="generating"><div className="generate-orbit"><WandSparkles/><i/><i/></div><h2>正在生成活动执行方案</h2><p>云策正在组合历史经验，而不是从零猜测。</p>{['提炼高转化活动机制','生成 7 天执行 SOP','匹配招募与提醒话术','补充指标和风险建议'].map((x,i)=><div className="generate-line" key={x}><Check/>{x}<small>{i<2?'已完成':'生成中'}</small></div>)}</section>}
function Editor({notify}:any){return <section className="editor-card"><div className="editor-toolbar"><div><Tag tone="green">已生成</Tag><span>上次保存：刚刚</span></div><div><button onClick={()=>notify('已复制完整方案')}><Copy/>复制</button><button onClick={()=>notify('Markdown 已导出')}><Download/>导出</button><button className="solid" onClick={()=>notify('已保存为新活动')}><Check/>保存活动</button></div></div><article contentEditable suppressContentEditableWarning><h1>AI 开发者 7 天社群拉新计划</h1><p className="lead">目标：7 天内招募 300 名一线开发者进入体验社群，完成首轮激活与意向分层。</p><h2>一、核心机制</h2><p>采用「明确成果承诺 + 限时免费名额 + 阶段成果展示」组合。主利益点聚焦：7 天完成一套可复用的 AI 工作流。</p><h2>二、执行节奏</h2><ul><li><b>D-3 至 D-1：</b>种子用户预热、嘉宾背书、首批案例露出。</li><li><b>D1：</b>社群开营与任务发布，完成用户目标调研。</li><li><b>D3：</b>成果展示与优秀案例点评，降低中途流失。</li><li><b>D7：</b>结营直播、成果证书与下一步产品转化。</li></ul><h2>三、核心指标</h2><p>报名转化率 ≥ 32%；入群率 ≥ 85%；任务完成率 ≥ 60%；高意向用户占比 ≥ 18%。</p></article></section>}

function ReviewView({step,setStep,notify}:any){const [file,setFile]=useState<File|null>(null);const inputRef=useRef<HTMLInputElement>(null);const chooseFile=(picked?:File)=>{if(!picked)return;const allowed=['png','jpg','jpeg','xlsx','csv','pdf'];const ext=picked.name.split('.').pop()?.toLowerCase()||'';if(!allowed.includes(ext)){notify('暂不支持该文件格式');return}if(picked.size>15*1024*1024){notify('文件大小不能超过 15 MB');return}setFile(picked);notify(`已读取 ${picked.name}`)};return <div className="journey"><JourneyHeader title="活动复盘" current={step} labels={['上传数据','确认指标','生成复盘']}/>{step===1&&<section className="form-card"><div className="form-title"><div><h2>上传活动结果</h2><p>支持数据截图、表格与总结文档，云策会先提取指标供你确认。</p></div></div><input ref={inputRef} className="sr-only" type="file" accept=".png,.jpg,.jpeg,.xlsx,.csv,.pdf" onChange={e=>chooseFile(e.target.files?.[0])}/><div className={`upload-zone ${file?'has-file':''}`} role="button" tabIndex={0} onClick={()=>inputRef.current?.click()} onKeyDown={e=>{if(e.key==='Enter'||e.key===' ')inputRef.current?.click()}} onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();chooseFile(e.dataTransfer.files?.[0])}}>{file?<><FileText/><b>{file.name}</b><small>{(file.size/1024).toFixed(1)} KB · 已在本地完成读取</small><button className="replace-file" onClick={e=>{e.stopPropagation();inputRef.current?.click()}}>更换文件</button></>:<><Upload/><b>拖拽文件到这里，或点击浏览</b><small>支持 PNG、JPG、XLSX、CSV、PDF · 最大 15 MB</small></>}</div><button className="step-next" disabled={!file} onClick={()=>setStep(2)}>确认识别指标 <ChevronRight/></button></section>}{step===2&&<section className="form-card"><div className="form-title"><div><h2>确认关键指标</h2><p>请核对识别结果，修正后再生成复盘。</p></div><Tag tone="green">平均置信度 96%</Tag></div><div className="metric-editor">{[['报名人数','460','98%'],['入群人数','392','97%'],['完成人数','267','94%'],['付费转化','38','95%']].map(x=><label key={x[0]}><span>{x[0]}<small>来源：{file?.name||'活动数据表'}</small></span><input defaultValue={x[1]}/><em>{x[2]}</em></label>)}</div><button className="step-next" onClick={()=>setStep(3)}>生成结构化复盘 <Sparkles/></button></section>}{step===3&&<section className="answer-card review-result"><div className="answer-head"><div><BarChart3/></div><span><b>复盘已生成</b><small>已提炼 5 条可复用经验</small></span></div><h2>活动目标基本达成，社群承接表现突出</h2><div className="review-kpis"><div><b>85.2%</b><small>入群率</small></div><div><b>68.1%</b><small>任务完成率</small></div><div><b>9.7%</b><small>付费转化率</small></div></div><h3>关键洞察</h3><p>社群渠道贡献了最高质量用户；第 3 天成果展示显著提升任务完成率，但 D5 之后互动下降，需要增加同伴协作任务。</p><div className="advice"><Lightbulb/><div><b>已沉淀为新经验</b><p>5 条经验已加入「开发者活动」经验集，可在下一次策划中直接复用。</p></div></div><button className="step-next" onClick={()=>notify('复盘已保存，5 条新经验已沉淀')}>保存复盘并沉淀经验 <Check/></button></section>}</div>}

function EvidencePanel({active,onActive,expanded,onExpand,onClose,references}:any){const refs=useRef<Record<number,HTMLDivElement|null>>({});const [preview,setPreview]=useState<any>(null);useEffect(()=>{refs.current[active]?.scrollIntoView({behavior:'smooth',block:'center'})},[active]);const list=references&&references.length>0?references.map((r:any,i:number)=>({id:i+1,type:r.source_type==='image'?'海报':r.chunk_type==='parent'?'文档':'数据',title:(r.source||'').split('/').pop()||r.source||`片段 ${i+1}`,excerpt:r.page_content||'',meta:`${r.chunk_type||''} · 得分 ${(r.score||0).toFixed(2)}`})):evidences;return <><aside className="evidence-panel"><div className="evidence-title"><div><Paperclip/><b>证据</b><span>{list.length}</span></div><div className="evidence-panel-actions"><button onClick={onExpand} aria-label={expanded?'恢复证据栏宽度':'展开证据栏'} title={expanded?'恢复宽度':'延展证据栏'}>{expanded?<Minimize2/>:<Maximize2/>}</button><button onClick={onClose} aria-label="关闭证据栏" title="关闭证据栏"><X/></button></div></div><p className="evidence-intro">回答中的关键结论与以下历史资料实时关联。</p>{list.map((e:any)=><div ref={el=>{refs.current[e.id]=el}} className={`evidence-card ${active===e.id?'active':''}`} key={e.id} onClick={()=>onActive(e.id)}><div className="evidence-card-head"><span className={`evidence-type type-${e.type}`}>{e.type==='文档'?<FileText/>:e.type==='海报'?<Image/>:<BarChart3/>}{e.type}</span><b>{e.id}</b></div><h4>{e.title}</h4><p>“{e.excerpt}”</p><small>{e.meta}</small><button onClick={(event)=>{event.stopPropagation();setPreview(e)}}>查看原始资料 <ChevronRight/></button></div>)}</aside>{preview&&<div className="modal-backdrop" onMouseDown={()=>setPreview(null)}><section className="source-preview" onMouseDown={(e:MouseEvent)=>e.stopPropagation()}><header><div><span className={`evidence-type type-${preview.type}`}>{preview.type}</span><h2>{preview.title}</h2><p>{preview.meta}</p></div><button onClick={()=>setPreview(null)} aria-label="关闭预览"><X/></button></header><div className="source-document"><div className="source-page-meta">原始资料 · 相关内容已高亮</div><h3>{preview.type==='数据'?'渠道转化表现':preview.type==='海报'?'活动传播素材':'活动复盘关键结论'}</h3><p>本页展示与当前回答直接关联的原始资料片段。系统已自动定位到最相关的位置，并保留资料上下文，便于核验结论。</p><blockquote>{preview.excerpt}</blockquote><p>结合活动目标、受众特征和执行渠道综合判断，该内容可作为下一次同类活动策划的可靠参考。</p></div><footer><span><Check/>已定位至引用位置</span><button onClick={()=>setPreview(null)}>完成查看</button></footer></section></div>}</>}
