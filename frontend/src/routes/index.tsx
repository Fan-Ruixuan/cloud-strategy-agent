import { useState } from 'react'
import { createFileRoute, useNavigate } from '@tanstack/react-router'
import { ArrowRight, BarChart3, Check, CheckCircle2, FileSearch, FolderUp, History, Layers3, Play, Sparkles, WandSparkles } from 'lucide-react'
import { Brand, BrandMark } from '../components/AppShell'

export const Route = createFileRoute('/')({ component: Home })

function Home() {
  const navigate = useNavigate()
  const [showcaseMode, setShowcaseMode] = useState<'insight' | 'plan'>('insight')
  const start = () => { localStorage.setItem('yc-demo','true'); navigate({to:'/app',search:{q:'',mode:'search'}}) }
  const showcase = showcaseMode === 'insight' ? {
    label: '历史表现分析',
    question: '过去哪场拉新活动转化率最高？',
    answer: <>「AI 工具体验营」表现最佳，报名转化率达到 <strong>41.2%</strong>，高于历史均值 17.4 个百分点。</>,
    note: '关键组合：开发者社群定向邀请 × 7 天可见成果承诺',
  } : {
    label: '活动策划草案',
    question: '复用高转化经验，策划下一场开发者活动',
    answer: <>建议采用「7 天实战营」机制，以社群定向招募承接 <strong>400+</strong> 名目标用户，并设置阶段成果展示。</>,
    note: '已自动生成招募节奏、社群 SOP 与转化指标',
  }
  return <main className="landing landing-v2">
    <section className="cover-stage">
      <header className="landing-nav cover-nav"><Brand/><nav><a href="#abilities">产品能力</a><a href="#case">证据机制</a><a href="#efficiency">效率提升</a></nav><button className="cover-nav-action" onClick={()=>navigate({to:'/library'})}>进入资料库 <ArrowRight/></button></header>
      <div className="cover-grid" aria-hidden="true"/><div className="cover-scan" aria-hidden="true"/>
      <div className="cover-content">
        <div className="cover-copy">
          <div className="cover-kicker"><Sparkles/>运营经验智能体</div>
          <h1><span>别再从零</span><br/><strong>策划</strong><em>下一次活动</em><i>。</i></h1>
          <div className="cover-statement"><p>统一理解方案、海报、话术、数据与复盘，让每条建议都来自真实历史经验，并能回到原始依据。</p></div>
          <div className="hero-actions cover-actions"><button className="btn btn-cta" onClick={start}><Play size={17} fill="currentColor"/>立即体验完整案例</button><button className="btn cover-secondary" onClick={()=>navigate({to:'/library'})}><FolderUp size={17}/>创建我的活动库</button></div>
          <div className="cover-trust"><span><b>06</b>套活动档案</span><span><b>100%</b>建议可溯源</span><span><b>15min</b>形成初稿</span></div>
        </div>
        <div className="cover-showcase">
          <div className="showcase-halo" aria-hidden="true"/><div className="showcase-float float-match" aria-hidden="true"><b>86%</b><span>经验匹配</span></div><div className="showcase-float float-source" aria-hidden="true"><i/><span>证据持续关联</span></div>
          <header className="showcase-head">
            <div className="showcase-brand"><BrandMark subtle/><div><b>工作台预览</b><small>6 场活动 · 42 份资料</small></div></div>
            <div className="showcase-status"><i/><span>分析完成</span></div>
          </header>
          <nav className="showcase-tabs" aria-label="产品能力演示">
            <button className={showcaseMode === 'insight' ? 'active' : ''} onClick={()=>setShowcaseMode('insight')}>智能检索</button>
            <button className={showcaseMode === 'plan' ? 'active' : ''} onClick={()=>setShowcaseMode('plan')}>生成策划</button>
          </nav>
          <section className="showcase-body" key={showcaseMode}>
            <div className="showcase-question"><small>{showcase.label}</small><h2>{showcase.question}</h2><div className="question-trace"><span>跨活动检索</span><i/><span>历史经验匹配</span><i/><span>结论生成</span></div></div>
            <article className="showcase-result">
              <span className="result-index" aria-hidden="true">01</span>
              <div className="result-label"><Sparkles/><span>云策结论</span><em>已交叉验证</em></div>
              <p>{showcase.answer}<sup>1</sup></p>
              <div className="result-note"><CheckCircle2/><span>{showcase.note}</span></div>
            </article>
          </section>
          <footer className="showcase-evidence">
            <div className="evidence-summary"><Layers3/><span><b>2 条关键证据</b><small>结论与原始资料保持连接</small></span></div>
            <div className="evidence-pills"><button onClick={start}><FileSearch/>活动复盘.pdf <em>01</em></button><button onClick={start}><BarChart3/>转化数据.xlsx <em>02</em></button></div>
          </footer>
        </div>
      </div>
      <div className="cover-marquee"><span>检索历史经验</span><i/> <span>生成活动方案</span><i/> <span>关联原始证据</span><i/> <span>沉淀复盘资产</span><i/> <span>让经验持续复用</span></div>
    </section>
    <section id="abilities" className="section"><div className="section-heading"><span>核心能力</span><h2>让每次活动，都建立在过去的经验上</h2><p>从查找、策划到复盘沉淀，一条完整的运营经验闭环。</p></div><div className="ability-grid">{[
      [FileSearch,'01','找经验','一句话检索过去的方案、海报、话术与数据，每个结论都能回到原始资料。'],
      [WandSparkles,'02','做活动','基于历史高表现案例，生成机制、SOP、话术、指标与避坑建议。'],
      [History,'03','沉淀经验','从活动数据自动生成结构化复盘，把新经验写回资料库。']
    ].map(([Icon,n,t,d]:any)=><article className="ability-card" key={t}><div className="ability-icon"><Icon/></div><small>{n}</small><h3>{t}</h3><p>{d}</p><button onClick={start}>开始使用 <ArrowRight/></button></article>)}</div></section>
    <section id="case" className="case-section"><div><span className="section-kicker">证据一等公民</span><h2>不是「AI 觉得」，<br/>而是历史经验确实如此。</h2><p>回答、方案和复盘中的每条关键判断，都与右侧证据实时关联。点击引用，即可定位到原始文档、海报或数据。</p><ul>{['图文联合检索，不只看文件名','答案与来源同步呈现','关键结论强制引用','活动档案完整聚合'].map(x=><li key={x}><Check/>{x}</li>)}</ul></div><div className="evidence-demo"><div className="evidence-line active"><b>1</b><span><strong>AI 工具体验营复盘.pdf</strong><small>“开发者社群定向邀请带来 41% 的报名转化……”</small></span></div><div className="evidence-line"><b>2</b><span><strong>渠道转化数据.xlsx</strong><small>社群渠道报名 286 人 · 转化率 41.2%</small></span></div><div className="poster-line"><div className="poster-art"><i>AI</i><b>7 天工具<br/>体验营</b><small>限时免费招募</small></div><span><strong>限时免费体验海报</strong><small>小红书 · 拉新 · 开发者</small></span></div></div></section>
    <section id="efficiency" className="efficiency section"><div className="section-heading"><span>效率对比</span><h2>把 90 分钟的准备工作，压缩到 15 分钟</h2></div><div className="metric-grid">{[['查历史资料','20—30 分钟','2—5 分钟'],['整理参考经验','20 分钟','3 分钟'],['写策划初稿','40—60 分钟','10 分钟'],['整理活动复盘','30—60 分钟','5—10 分钟']].map(x=><div className="metric-row" key={x[0]}><b>{x[0]}</b><span>{x[1]}</span><ArrowRight/><strong>{x[2]}</strong></div>)}</div><button className="btn btn-cta" onClick={start}>立即体验完整案例 <ArrowRight/></button></section>
    <footer><Brand/><p>把历史活动，变成下一次行动的依据。</p><span>© 2026 云策Agent</span></footer>
  </main>
}
