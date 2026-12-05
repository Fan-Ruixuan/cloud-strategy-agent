# 图文联动轻量化RAG前端技术栈

> **更新声明 · 2026-08-09**
> 本文件已根据云策 Agent 当前实际 Python 后端代码做过一致性修正。
> - **权威配套文档（新增）**：`docs/前后端接口对齐标准.md` 为所有接口字段/SSE 协议的最终标准，本文件有冲突处请以配套标准为准。
> - **本次修正点**：SSE 示例 `type` → `event`；过时方法 `generate_answer_stream` → `QAEngine.answer`；`hybrid_search` → `Retriever.retrieve`；`image_manager` → `image_processor`；并补充项目真实配置基线。

## 一、编程语言与基础运行环境
### 1. JavaScript / TypeScript 核心规范
统一使用 TypeScript 5.5，全程开启严格模式，强制使用 `interface`/`type` 定义数据，禁止 any。
```typescript
// types/index.ts 基础消息定义
export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  status: 'pending' | 'streaming' | 'completed' | 'error';
  references?: RetrievalReference[]; // 检索素材引用
}

// SSE统一事件类型
export type SSEEventType = 'thinking' | 'retrieval' | 'content' | 'done' | 'error';
export interface SSEEvent {
  type: SSEEventType;
  data: any;
}
```
泛型：ChatStore 使用泛型封装全局状态；
类型守卫：解析 SSE 流时通过类型判断区分不同事件数据；
所有接口、返回值必须显式标注类型。

### 2. 运行与打包环境
Node.js 仅用于前端构建，业务逻辑全部由 Python FastAPI 后端提供；
构建工具：Vite 5.4，包管理 npm；
前后端端口约定：前端 5173，后端 8000，全部 /api 请求统一代理转发；
环境变量统一前缀 VITE_，存放 .env 文件，禁止硬编码后端地址。

## 二、React 18 开发规范
### 1. 标准 Hooks 使用规则
- useState：页面局部临时视图；
- useRef：存储流式会话 ID、消息 ID，规避闭包丢失数据；
- useCallback：缓存渲染函数，减少子组件无意义重渲染；
- useEffect：自动滚动、页面初始化、轮询知识库状态；
- 自定义核心 Hook：useSSE 统一封装流式长连接，全局唯一流处理逻辑。

```typescript
// hooks/useSSE.ts
export const useSSE = (
  onEvent: (event: SSEEvent) => void,
  onError?: (err: Error) => void,
  onComplete?: () => void
): UseSSEResult => {
  // 内置断线重连、超时销毁、缓冲区解析逻辑
}
```

组件分层固定结构（禁止调整层级）
```
ChatPage (根容器)
├── Sidebar 会话/活动侧边栏
├── ContextBar 当前活动上下文状态栏
├── MessageList 消息面板
│   ├── UserMessage 用户输入卡片
│   └── AIMessage AI回答卡片（展示素材来源）
├── InputBar 提问/活动表单输入区
└── KnowledgeBase 活动素材管理面板
```

### 2. Zustand 4.5 状态管理规范
无 Provider 全局状态，区分持久会话状态和临时请求状态：
```typescript
// store/chatStore.ts
import { create } from 'zustand';
export const useChatStore = create<ChatStore>((set, get) => ({
  conversations: [],
  activeConversationId: null,
  activeActivityId: null, // 新增业务：绑定当前活动
  isLoading: false,
  // 会话操作
  createConversation: () => {},
  appendMessageContent: (msgId, text) => {},
  // 活动素材状态
  uploadProgress: {},
}));
```
全局会话、活动、加载状态存入 Zustand；
单次请求临时缓冲、流读取句柄用useRef存储，不污染全局 store；
全局单会话最大上下文 Token：4000，超出自动截断历史。

### 3. Vite 固定配置
```typescript
// vite.config.ts
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
});
```
特性要求：开启 HMR、tsconfig 严格校验、环境变量隔离开发 / 生产。

## 三、整体架构约束
纯 Web 前后端分离，禁止使用 Electron
- 前端：React TS Web 5173
- 后端：Python FastAPI 8000
通信统一：REST 同步接口 + SSE 流式问答

补充新增约束（优化项）
- 全局 UI 规范：统一卡片、弹窗、加载、空状态组件，仅优化样式，不改动组件结构；
- 分页规则：素材列表、会话列表每页 15 条，接口统一携带 page/pageSize 参数；
- 上传限制：单文件最大 20MB，单次批量最多 8 个文件；图片分辨率上限 4K；
- SSE 强制增加：30s 无数据自动断开、失败 3 次内重连机制。

## 四、网络通信完整规范
### 1. REST 知识库 / 活动接口
| 请求方式 | 接口路径 | 功能 |
| ---- | ---- | ---- |
| POST | /api/knowledge-base/upload | 上传运营图文素材 |
| POST | /api/knowledge-base/build | 构建活动向量库 |
| GET | /api/knowledge-base/status | 查询解析 / 向量化进度 |
| GET | /api/knowledge-base/files | 获取当前活动素材列表 |
| DELETE | /api/knowledge-base/files/{name} | 删除指定素材 |
| GET | /api/health | 后端服务心跳检测 |
| POST | /api/activity/create | 新建活动档案 |
| GET | /api/activity/list | 获取全部活动 |

前端请求封装统一文件 api/kb.ts
```typescript
const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
export async function fetchKBStatus(): Promise<KBStatus> {
  const resp = await fetch(`${API_BASE}/api/knowledge-base/status`);
  if (!resp.ok) throw new Error(`服务异常：${resp.status}`);
  return resp.json();
}
```

### 2. SSE 流式通信标准
> ⚠️ 2026-08-09 更新：事件字段从过时示例的 `type` 修正为 `event`，且 SSE 协议行通过 `sse_starlette` 的 `event:` + `data:` 两列格式下发。方法名 `generate_answer_stream()` 为旧版本，实际代码已统一为 `QAEngine.answer()`。具体字段与协议细节请以 `docs/前后端接口对齐标准.md` §四 为准。

后端 Python 实际实现（固定格式，禁止修改事件 event）
```python
# api/qa_routes.py
from sse_starlette.sse import EventSourceResponse
from qa import QAEngine
from starlette.concurrency import iterate_in_threadpool

async def stream_qa(request):
    sync_gen = qa_engine.answer(request.query, request.top_k)   # ★ 实际方法：answer()
    async def event_generator():
        async for evt in iterate_in_threadpool(sync_gen):
            # evt = {"event": str, "data": dict}
            yield {
                "event": evt["event"],   # ★ 事件类型字段：event（不是 type）
                "data": json.dumps(evt["data"], ensure_ascii=False),
            }
    return EventSourceResponse(event_generator())
```
**前端解析要点**：SSE 原始报文格式为
```
event: retrieval
data: {"references": [...]}

event: thinking
data: {"message":"正在生成回答..."}
```
以**两个连续换行** `\n\n` 为事件分隔符，事件类型从 `event:` 行读取，`data:` 行的值需 `JSON.parse()`。请勿使用原生 EventSource（不支持 POST + JSON body），必须用 `fetch + ReadableStream` 手动解析。

前端流解析逻辑固定，按`\n\n`分割事件缓冲区：
```typescript
// hooks/useSSE.ts
const handleStream = async (res: Response, onEvent) => {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  while(true) {
    const { done, value } = await reader.read();
    if(done) break;
    buffer += decoder.decode(value);
    const blocks = buffer.split('\n\n');
    for(const b of blocks) processEventBlock(b);
  }
};
```

## 五、全栈 RAG 统一链路规范
### 1. 完整处理流程
用户输入 → 活动素材解析 (Text/ImageProcessor) → 父子双层分块 → BGE 768 维向量化 → FAISS+BM25 混合检索 → RRF 融合 → 父块补齐上下文 → LLM 流式输出

分块硬性参数（禁止修改）
- 父块：768 token；子块：256 token
- 检索后自动关联父块补充完整上下文

混合检索权重固定
BM25 权重 0.4，向量语义权重 0.6

### 2. 模块化工具代码示例
```python
# preprocess/image_processor.py
class ImageProcessor:
    def process_image(self, img_path):
        text = self.extract_text(img_path)
        code_tags = ["def ", "class ", "import "]
        if any(k in text):
            return self.analyze_code_screenshot(img_path)
        return self.analyze_flowchart(img_path)
```

### 3. 记忆分层设计
- 短期记忆：前端 Zustand 会话消息、当前活动上下文；
- 长期记忆：后端 FAISS 向量库，绑定所属活动元数据。

### 4. 模块对照表
> ⚠️ 2026-08-09 与实际代码对齐：方法名与模块名已与真实实现一致，过时写法已替换。
| 模块路径 | 核心方法 | 能力 |
| ---- | ---- | ---- |
| preprocess/text_processor | `process_file(file_path)` | 多格式文档清洗解析（TXT/MD/PDF/DOCX） |
| preprocess/image_processor | `process_image(image_path)` | OCR 图文结构化提取 → 返回 {type, content, source} |
| retrieve/retriever | `retrieve(query, top_k=None)` | BM25 0.4 + 向量 0.6 RRF 融合检索（带父块上下文补齐） |
| qa/qa_engine | `answer(query, top_k=None)` / `answer_sync(...)` | LLM 流式问答生成；同步版本返回结构化结果 |

### 5. 标准工作流
> ⚠️ 2026-08-09 同步更新为真实代码。前端**不直接**调用这些 Python 方法，仅作为后端链路理解参考。

知识库构建（通过 HTTP 调 `POST /api/knowledge-base/build`）
```python
# knowledge/builder.py — build() 真实方法（串行执行，保证立即检索可用）
def build(self, activity_id: str) -> BuildResponse:
    files = self.state.files_by_activity(activity_id)
    all_docs: list[Document] = []
    for rec in files:
        text, _ = self._parse_file(rec)
        docs = self._ensure_chunk_manager().split_text(text, source=rec.raw_path, source_type=rec.source_type)
        all_docs.extend(docs)
    embeddings = self.emb.embed_documents(all_docs)
    self.faiss.rebuild(embeddings, all_docs)      # FAISS 原子重建
    self.retriever.rebuild()                       # 同步 BM25
    return BuildResponse(..., vector_indexed=self.faiss.total, ...)
```

流式问答（通过 HTTP 调 `POST /api/qa/stream`）
```python
# qa/qa_engine.py — answer() 真实事件生成
def answer(self, query: str, top_k=None):
    # ... 参数校验、混合检索
    results = self.retriever.retrieve(query, top_k)     # ★ 实际方法：retrieve
    # ... 无检索结果 error
    references = self._build_references(results)
    yield {"event": "retrieval", "data": {"references": references}}
    yield {"event": "thinking",  "data": {"message": "正在生成回答..."}}
    for chunk in self._call_llm_stream(messages):        # httpx 流式读 LLM
        yield {"event": "content", "data": {"text": chunk}}
    yield {"event": "done",    "data": {"references": references}}
```

## 六、全栈技术统一清单
**前端依赖**
React18、TypeScript5.5、Vite5.4、Zustand4.5

**后端依赖**
Python3.11、FastAPI 0.111、FAISS-CPU 1.8.0、PaddleOCR 2.7.3、BGE-base-zh（transformers 4.41）、rank_bm25

**通信**
REST 同步接口 + SSE 流式问答（POST `/api/qa/stream`，事件格式 event/data，见配套文档 §四）

**LLM**
百度千帆 ERNIE 系列（OpenAI 兼容接口，base_url：`https://qianfan.baidubce.com/v2/`，通过 `.env` LLM_API_KEY=bce-... 鉴权）

---

## 七、项目真实配置基线（2026-08-09 新增 · 经验 #241854 避坑）

> 为避免按通用 REST 习惯误改代码，以下是当前项目真实存在的硬约定，**任何联调疑问以本基线为准**。若要调整必须全局统一修改，不允许局部修补。

### 7.1 端口 / 代理 / CORS
| 项目 | 真实值 |
|---|---|
| 前端 dev server 端口 | `5173`（Vite 配置，写死） |
| 后端 FastAPI 监听 | `0.0.0.0:8000`（.env 可覆盖，默认 8000） |
| Vite 代理 | `/api` → `http://localhost:8000`，**不做重写**（后端路由本身带 `/api` 前缀） |
| 后端 CORS | **未配置**，所有前端请求必须走同源 `/api` 代理，禁止直写 `http://localhost:8000/...` 绝对 URL |
| 前端 baseURL | 推荐留空 → 使用相对路径 `/api` |

### 7.2 字段 / 命名风格
| 项目 | 真实风格 | 备注 |
|---|---|---|
| 响应 JSON 字段 | 99% **snake_case**（如 `activity_id`、`file_type`、`size_bytes`、`vector_indexed`） | 前端 TS 直接使用，不要全局 camelCase 转换 |
| GET 分页参数 | `page`（int, ≥1）+ `pageSize`（int, 默认15） | **唯一例外 camelCase**（前端文档 L113 约定，后端形参接收此名） |
| 分页默认大小 | 15 | |
| 上传限制 | 单文件 20MB / 单次批量 ≤8 / 扩展名 `.txt .md .pdf .docx .png .jpg .jpeg` | |
| SSE 事件传输 | 协议行 `event:` / `data:` / `\n\n` 分隔 | 见配套文档 §四，**不是 JSON 内部 type 字段** |
| 知识库状态机 | pending / parsing / chunking / embedding / ready / failed | BuildPhase：idle / parsing / chunking / embedding / saving / done |

### 7.3 缺失端点（已知未来补）
- `POST /api/activity/update` — 活动属性修改；目前仅 create/list，需要时用前端本地覆盖或由后端补充 PATCH
- `POST /api/knowledge-base/build/async` — 异步 build task_id 版本；目前 build 同步阻塞（保证写入后立即可检索）
- 演示数据预置端点 / 推荐问题端点 — 前端目前用 localStorage + 硬编码体验问题先行

### 7.4 文档优先级（重要）
1. **视觉交互**：`docs/云策Agent前端设计.pdf`（不变）
2. **接口权威标准**：`docs/前后端接口对齐标准.md`（新文档，所有字段/协议以此为最终依据）
3. **工程与 React 约束**：本文档（《图文联动轻量化 RAG 前端技术栈.md》）— 技术栈、组件层级、Vite/Zustand 配置、useSSE 封装规则。

> 本文件中的模块方法名、SSE 示例等技术性描述已在本次更新中对齐；若仍有矛盾，以 `docs/前后端接口对齐标准.md` 为准。

类型定义补充：完整的 `Reference / KBStatus / FileRecord / BuildProgress / ChatMessage / UseSSEResult` TS 接口已沉淀在配套 `docs/前后端接口对齐标准.md` §五 与 §七.2 / §七.4 中，可直接粘贴使用。