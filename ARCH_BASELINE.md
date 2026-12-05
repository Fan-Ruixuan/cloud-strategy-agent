# ARCH_BASELINE.md
## 云策Agent（cloud-strategy-agent）技术开发基线
> 参考基准工程：light-multimodal-engineering-rag 轻量化多模态图文RAG
> 配套参考文档：图文联动轻量化RAG技术笔记.md（项目根目录/docs目录）
> 核心原则：复用成熟轻量化多模态RAG全链路架构，规避历史全部开发缺陷，扩展运营场景业务能力、前后端一体化架构

## 一、项目定位
1. 基准工程定位：CPU可运行、轻量化图文统一检索私有化知识库，解决截图/架构图无法检索问题；
2. 云策Agent扩展定位：面向运营场景多模态RAG智能体，支持运营图文素材入库、混合检索、运营内容智能复盘；
3. 运行环境：Python3.10，全程无需GPU，低配笔记本兼容。

## 二、完整技术栈
### 后端基础依赖
PyPDF2、python-docx、markdown、faiss-cpu、rank_bm25、PaddleOCR、OpenCV、BGE-base-zh、OpenAI兼容SDK；
### 图像专项处理
OpenCV灰度降噪+高斯模糊二值化预处理 + PaddleOCR中文文字识别；
### 向量与检索
嵌入模型BGE-base-zh（768维固定向量），本地FAISS-CPU向量库；BM25(权重0.4)+向量检索(权重0.6) RRF加权融合检索；
### 前端扩展（新项目独有）
React18 + Zustand + Vite，SSE流式推送问答与错误信息；
### LLM调用
兼容OpenAI标准接口，支持百度千帆等大模型API，严格区分网页体验权限与API调用权限。

## 三、双链路整体架构
### 后端固定执行链路
preprocess → text_chunk → embedding → vector_store → retrieve → qa → api → main
1. 文本处理链路：文档读取 → 文本清洗 → 双层父子分块 → 向量化入库；
2. 图像处理链路：图片降噪预处理 → OCR文字提取 → 结构化文本转换 → 统一入库检索；
3. 检索链路：混合召回 → 自动关联父块补充完整上下文 → LLM生成问答结果。

## 四、标准化模块规范
### 1. preprocess 预处理模块
- TextProcessor：统一解析TXT/MD/PDF/DOCX，清洗冗余换行、乱码，保留代码、标题、技术符号；
- ImageProcessor：区分代码截图、架构流程图两类图片做专项解析，低置信度文字过滤；

### 2. text_chunk 分块模块
自研递归分割器，脱离LangChain版本依赖；
- 子块：256token，重叠32token，负责细节精准检索；
- 父块：768token，重叠64token，负责补齐上下文；
- 分片带元数据绑定父子ID，检索后自动向上扩展父块内容。

### 3. embedding 向量模块
全局统一BGE-base-zh 768维向量输出，避免维度不匹配入库报错。

### 4. vector_store 向量库模块
FAISS本地持久化存储，禁止并发无锁操作；知识库clear+add_documents必须增加互斥锁，保证原子性。

### 5. retrieve 混合检索模块
字符级中文分词构建BM25索引，双分数归一化加权融合，按综合得分排序返回topK结果。

### 6. qa 问答引擎模块
QAEngine实例动态切换配置增加线程安全保护；强约束Prompt，仅依据检索内容作答，禁止LLM编造内容。

## 五、目录结构规范
cloud-strategy-agent/
├── data/ # 运营图文素材存储目录
├── preprocess/ # 文本、图片预处理逻辑
├── text_chunk/ # 双层分块核心实现
├── embedding/ # 向量加载管理
├── vector_store/ # FAISS 向量库操作
├── retrieve/ # BM25 + 向量混合检索
├── qa/ # LLM 问答引擎
├── api/ # 新增：前后端交互接口
├── frontend/ # 新增：React 前端工程
├── main.py # 项目主入口
├── test_demo.py # 功能测试脚本
├── requirements.txt # 统一依赖清单
├── ARCH_BASELINE.md # 项目开发规范基线
└── docs/
    ├──图文联动轻量化RAG技术笔记.md
    ├──图文联动轻量化RAG前端技术栈.md
    └──云策Agent项目方案.md


plaintext
> 历史避坑：禁止使用chunk作为目录名，与Python内置库冲突，统一命名text_chunk。

## 六、统一编码规范
### Python
1. 类名 PascalCase，函数/变量 snake_case；
2. 所有核心类、方法必须补充完整docstring；
3. 异常统一try/except捕获，打印标准化日志；
### TypeScript（前端）
接口/类型 PascalCase，方法 camelCase；
### 文本清洗规范
保留原文段落结构，谨慎处理换行正则，禁止破坏文档原始排版。

## 七、必须规避的历史缺陷（强制约束）
1. 向量库并发缺陷：kb_build后台任务增加互斥锁，clear与add_documents操作原子化；
2. QAEngine线程不安全：运行时切换引擎实例增加线程锁保护；
3. 文本清洗正则冲突：单元测试校验排版输出；
4. 冗余依赖：定期清理未使用import、requirements无效包；
5. LangChain兼容问题：分块逻辑自研，不依赖不稳定RecursiveCharacterTextSplitter；
6. OpenAI SDK代理报错：使用独立httpx.Client注入客户端，不传递proxies参数；
7. 千帆API报错：模型名称严格匹配、base-url末尾必须携带斜杠，单独开通API调用权限；
8. 图片识别效果差：所有图片强制走灰度、高斯模糊、二值化预处理；
9. LLM幻觉：问答层增加强约束提示词，无检索素材如实告知。

## 八、新项目扩展要求
1. 新增api层，提供素材上传、知识库管理、复盘问答HTTP接口；
2. 新增前端可视化页面，支持批量上传运营图文、在线检索、自动生成运营复盘；
3. 增加多用户会话隔离，完善任务队列管理并发知识库构建；
4. 保留原有全部图文解析、混合检索底层逻辑，仅在上层扩展业务功能，不改动基础RAG管线;
5. 后端数据库严格按照《云策Agent项目方案.md》定义活动、文件、图片、文本片段、引用五大核心数据表，以活动为核心关联所有素材，不使用旧版纯文件存储逻辑。

## 九、前端完整开发规范（参考 docs/轻量化RAG前端.pdf）
### 1. 固定技术栈
- 框架：React 18
- 语言：TypeScript 5.5，开启严格类型校验
- 构建工具：Vite 5.4，开发端口5173
- 状态管理：Zustand 4.5
- 通信方式：REST API + SSE 流式推送
- 后端代理：/api 转发至 http://localhost:8000

### 2. TypeScript编码强制规范
1. 所有接口、数据结构使用interface/type定义，联合类型约束状态、事件；
2. 会话消息基础类型 ChatMessage，包含流式状态、检索引用附件；
3. SSE统一事件类型：thinking / retrieval / content / done / error；
4. 泛型封装Zustand全局会话Store，区分UI加载状态、多会话列表；
5. 禁止any类型，全部数据显式标注类型。

### 3. 组件分层结构（固定不可改动）
ChatPage 根容器
├── Sidebar 会话侧边栏（多会话切换）
├── ContextBar 知识库上下文状态栏
├── MessageList 消息展示区
│   ├── UserMessage 用户消息卡片
│   └── AIMessage AI回复卡片（展示检索参考素材）
├── InputBar 问答输入框
└── KnowledgeBase 知识库管理模块（文件上传、构建、删除）

### 4. 核心自定义Hook
useSSE：封装Server-Sent Events流式通信，内置缓冲区分片解析、异常捕获、结束回调，统一处理后端流式检索/回答分片。

### 5. 全局状态管理规则
1. 会话、消息、知识库加载状态统一存入chatStore；
2. 瞬时请求状态使用useRef临时保存，不污染全局Store；
3. 全局限制单会话最大上下文token：4000，超长自动截断历史消息。

### 6. 前后端接口约定
#### 知识库REST接口
POST /api/knowledge-base/upload 上传图文素材
POST /api/knowledge-base/build 触发全量知识库构建
GET /api/knowledge-base/status 查询构建进度
GET /api/knowledge-base/files 获取已上传素材列表
DELETE /api/knowledge-base/files/{name} 删除素材
GET /api/health 服务健康检测

#### 流式问答接口
后端流式接口返回SSE事件：
1. retrieval：推送混合检索召回的父子块参考文档
2. content：分片推送AI复盘/问答文本
3. done：生成结束标记
4. error：后端异常推送前端展示

### 7. 前后端业务链路统一（严格对齐后端RAG逻辑）
前端上传素材 → 后端TextProcessor/ImageProcessor解析 → 双层父子分块 → BGE向量化 → FAISS+BM25混合检索 → SSE流式推送到前端渲染
短期记忆：前端Zustand会话存储；长期记忆：后端持久化向量库

### 8. UI美化拓展规则
架构、类型、组件分层、接口逻辑严格遵循本规范；
仅允许在现有组件基础上优化：页面布局、配色、卡片样式、加载动画、响应式适配、弹窗、表格美化，禁止重构组件结构、修改TS类型定义、改动SSE通信逻辑。