# 云策Agent（cloud-strategy-agent）

> 面向运营场景的轻量化多模态 RAG 智能体：把历史活动资料沉淀为可检索、可溯源、可复用的策划经验，让运营不再从零策划每一场活动。

- **运行形态**：单机私有化，**全程 CPU，无需 GPU**
- **技术栈**：Python 3.10 · FastAPI · FAISS · BGE-base-zh · BM25 · PaddleOCR · React 19 / TanStack Start
- **核心链路**：文档/截图 → 父子双层分块 → 向量 + 关键词混合检索 → 强约束 LLM 问答 → SSE 流式返回与证据展示

---

## 一、解决什么问题

运营活动策划高度依赖历史经验，但经验通常散落在 TXT/Markdown/PDF/DOCX 文档与活动截图中，存在三个现实问题：

1. **找不到**：通用全文检索无法理解“拉新渠道怎么选”这类语义问题；
2. **看不全**：短文本切片检索准确，但缺少上下文，模型容易答偏；
3. **不敢信**：LLM 容易编造数据与结论，缺少可核对的证据来源。

云策Agent 将“资料入库 → 检索 → 生成 → 证据展示”做成一条可本地运行、可测试、可部署的完整链路。

---

## 二、系统架构

```
                        ┌──────────────── 资料入库链路 ────────────────┐
TXT / MD / PDF / DOCX ─→│ preprocess（文本清洗 / OCR）                  │
PNG / JPG 截图 ────────→│        ↓                                      │
                        │ text_chunk（父块 768 / 子块 256，父子 ID 绑定）│
                        │        ↓                                      │
                        │ embedding（BGE-base-zh，768 维，L2 归一化）    │
                        │        ↓                                      │
                        │ vector_store（FAISS IndexFlatIP + 文件锁）     │
                        └───────────────────────────────────────────────┘

                        ┌──────────────── 问答检索链路 ────────────────┐
用户问题 ──────────────→│ retrieve：BM25 排名(0.4) + 向量排名(0.6) → RRF │
                        │        ↓ 子块命中后回溯父块补全上下文           │
                        │ qa：strict_rag 强约束 Prompt + 空检索拒答      │
                        │        ↓                                      │
                        │ SSE：retrieval → thinking → content → done     │
                        └───────────────────────────────────────────────┘
                                         ↓
                              React 前端：流式回答 + 证据面板
```

模块依赖严格单向：`preprocess → text_chunk → embedding → vector_store → retrieve → qa → api → main`。

---

## 三、核心技术价值与创新

### 1. 父子双层分块：兼顾“检索精度”与“上下文完整”

- **子块 256 / 重叠 32**：粒度细，用于高精度召回；
- **父块 768 / 重叠 64**：用于补全上下文，避免断章取义；
- 每个分块携带 `chunk_id / parent_id / child_ids / source / source_type / page_or_position` 元数据；
- 检索命中子块后，自动回溯父块内容送入 LLM。

> 价值：解决 RAG 中“切得细才检索得准，但上下文碎了答不好”的结构性矛盾。
> 实现：`text_chunk/chunk_manager.py`、`retrieve/retriever.py`

### 2. 混合检索 + RRF 排名融合：对小语料也稳定

- **BM25 字符级分词**：无需额外分词器依赖，低内存；中文按字切分，英文按单字母匹配（英文场景精度有限）；
- **BGE 语义召回**：理解同义表达与业务语义；
- **RRF（Reciprocal Rank Fusion，k=60）**：只依赖排名而非分数尺度。

针对单文件、2~3 个分块的小知识库，BM25 的 IDF 会变为负数，传统 `score > 0` 过滤会导致**关键词路完全失效**。本项目改为“词项交集判定命中 + 按分数排名”，并全面改用 RRF，解决三类失真：

| 场景 | 原加权 min-max | 现 RRF |
|---|---|---|
| 小语料 BM25 负分 | 候选被全部丢弃（实测 0 条） | 正常召回（实测 2 条） |
| 单条命中 | 无论相关度高低一律拉成 1.0 | 按排名贡献，得分可解释 |
| 单路为空 | 满分随缺失路径变化（仅向量 0.6 / 仅 BM25 0.4），跨查询不可比 | 天然兼容，无需重归一化 |

> 价值：让“混合检索”在真实小知识库场景下不退化为单路，并且得分语义可解释。
> 实现：`retrieve/retriever.py`；验证：`tests/test_retriever_unit.py`

### 3. CPU 友好的全本地私有化方案

- BGE-base-zh（768 维）+ FAISS CPU 精确检索，无需外部向量数据库；
- PaddleOCR + OpenCV 处理活动截图，图文统一进入同一检索空间；
- 模型可加载本地缓存，支持离线运行；
- 无 GPU、无云服务依赖，适合低配笔记本与内网环境。

> 实现：`embedding/embedding_manager.py`、`vector_store/faiss_store.py`、`preprocess/image_processor.py`

### 4. 面向工程可靠性的细节设计

| 机制 | 说明 |
|---|---|
| FAISS 文件锁 | 跨线程/进程互斥，避免并发写入损坏索引 |
| 原子化重建 | 知识库重建立即生效，避免半成品索引被检索 |
| 索引自动同步 | FAISS 文档数与 BM25 语料数不一致时自动重建 BM25 |
| 降级策略 | 向量召回异常时自动降级为纯 BM25，服务不中断 |
| 单例与线程安全 | RAG 全链路单例由锁保护，避免重复加载模型 |
| OCR 延迟加载 | `preprocess` 采用 `__getattr__` 延迟导入，未安装 PaddleOCR 时纯文本链路仍可用 |
| 配置集中校验 | 端口、路径、权重、模型名统一由 `config/settings.py` 读取并校验 |

> 价值：这些不是“功能”，而是保证演示、部署和二次开发不踩坑的工程约束。

### 5. 强约束 RAG 与证据链路

- `strict_rag` Prompt：只依据检索资料回答，资料不含则明确告知；
- **检索为空直接拒答**，不向 LLM 发送空上下文；
- 回答要求标注 `chunk_id`；
- SSE 的 `retrieval` 与 `done` 事件均携带 `references`（chunk_id / source / source_type / chunk_type / score / 摘要）；
- 前端证据面板展示来源与得分，可查看原始片段。

> 边界说明：当前引用约束属于**提示词级软约束**，尚未实现生成后的引用存在性校验与逐句溯源；这是已知的下一步工作，不做过度宣称。

### 6. 可测试性：核心逻辑不依赖重模型

- 通过依赖注入 Fake Embedding / Fake FAISS / Fake LLM，单元测试无需加载 BGE、无需联网；
- 现有 **22 项测试**：QA 7 · 知识库 4 · API 7 · 检索融合 4；
- 独立端到端脚本覆盖“建活动 → 上传 → 构建 → 检索 → SSE 问答 → 删除重建”。

---

## 四、已验证结果（本机实测）

| 项目 | 结果 |
|---|---|
| 单元 / 接口测试 | **22 / 22 通过** |
| 知识库构建 | 2 个分块，FAISS 2 / BM25 2，耗时 **6.5s** |
| 混合检索 | BM25 候选 **2**（修复前为 0）· 向量候选 2 · 返回 2 |
| 引用得分 | `0.9935` / `0.9903`（RRF 归一化） |
| SSE 事件 | `retrieval` 1 · `thinking` 1 · `content` 96 · `done` 1 |
| LLM 调用 | OpenAI 兼容接口 HTTP 200（Qwen2.5-7B-Instruct） |
| 模型加载 | BGE-base-zh 本地缓存加载，CPU 约 3~8s |
| OCR 分支 | `ImageProcessor` 初始化成功（PaddleOCR 2.7.3 / PaddlePaddle 2.6.2） |
| 删除重建 | 删除最后文件后索引与 BM25 同步清空成功 |

**已验证**：TXT 文本入库与问答全链路、混合检索融合、SSE 事件协议、索引持久化与清理、OCR 依赖可用性。
**未验证**：PDF/DOCX 真实文档解析、图片 OCR 识别精度、Docker 部署、多人并发压测。

---

## 五、快速开始

### 1. 环境要求

- Python 3.10（3.10.11 实测）
- Node.js / Bun（前端）
- 无需 GPU

### 2. 安装依赖

```bash
python -m pip install -r requirements.txt
```

> 若系统盘空间紧张，可安装到独立目录并使用 `PYTHONPATH` 指向：
>
> ```bash
> python -m pip install --target ./.pylibs -r requirements.txt
> # Windows PowerShell
> $env:PYTHONPATH="<项目绝对路径>/.pylibs"
> ```

### 3. 配置

```bash
cp .env.example .env
```

编辑 `.env`，至少填写：

```ini
LLM_API_KEY=你的密钥
LLM_BASE_URL=https://api.siliconflow.cn/v1/
LLM_MODEL_NAME=Qwen/Qwen2.5-7B-Instruct
```

> `.env` 已被 `.gitignore` 排除，请勿提交密钥。

### 4. 启动后端

```bash
# 本地开发
API_PORT=8000 python main.py
```

Windows PowerShell：

```powershell
$env:API_PORT="8000"
python main.py
```

模型已缓存、但本机代理不可用时，建议离线启动：

```powershell
$env:HF_HUB_OFFLINE="1"
$env:TRANSFORMERS_OFFLINE="1"
$env:NO_PROXY="127.0.0.1,localhost,api.siliconflow.cn"
```

健康检查：`GET http://127.0.0.1:8000/api/health`

### 5. 启动前端

```bash
cd frontend
bun install
bun run dev          # http://localhost:3000，/api 代理到 8000
```

> 首次启动 Vite 依赖优化约需 1 分钟；后端必须同时运行，否则页面内的 `/api` 调用会失败。

### 6. 运行测试

```bash
python tests/test_qa_unit.py
python tests/test_kb_unit.py
python tests/test_api_http.py
python tests/test_retriever_unit.py

# 端到端（需先启动后端并配置 LLM Key）
python tests/test_kb_e2e.py
```

---

## 六、目录结构

```
cloud-strategy-agent/
├── api/                 # FastAPI 应用工厂、依赖装配、路由与 Schema
├── config/              # 全局配置与启动期校验
├── preprocess/          # 文本解析/清洗、图像 OCR（延迟加载）
├── text_chunk/          # 自研父子双层递归分块
├── embedding/           # BGE 向量化管理
├── vector_store/        # FAISS 持久化、文件锁、原子重建
├── retrieve/            # BM25 + 向量召回、RRF 融合、父块扩展
├── qa/                  # 强约束 Prompt、LLM 流式问答
├── knowledge/           # 知识库构建编排与文件级管理
├── tests/               # 单元测试、接口测试、端到端脚本
├── frontend/            # React 19 + TanStack Start + Tailwind CSS 4
├── data/                # 运行期素材与索引（索引不入库）
├── docs/                # 项目方案、技术笔记、接口规范
├── main.py              # 服务入口（API + 前端静态托管）
├── requirements.txt
└── .env.example
```

---

## 七、接口一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| POST | `/api/activity/create` | 创建活动 |
| GET | `/api/activity/list` | 活动列表 |
| POST | `/api/knowledge-base/upload` | 上传资料 |
| POST | `/api/knowledge-base/build` | 构建知识库 |
| GET | `/api/knowledge-base/status` | 构建状态 |
| GET | `/api/knowledge-base/files` | 已入库文件 |
| DELETE | `/api/knowledge-base/files/{filename}` | 删除文件并重建索引 |
| POST | `/api/qa/sync` | 同步问答 |
| POST | `/api/qa/stream` | SSE 流式问答 |

SSE 事件：`retrieval`（检索结果与引用）、`thinking`（模型思考占位）、`content`（增量文本）、`done`（结束与引用）、`error`（错误）。

---

## 八、设计边界与取舍

1. **定位单机 / 中小知识库**：FAISS `IndexFlatIP` 为精确检索，复杂度 O(N)，适合万级分块；更大规模需替换为 IVF/HNSW。
2. **无鉴权与多租户**：当前面向演示与内网使用，生产环境需补充鉴权、限流与审计。
3. **防幻觉为软约束**：Prompt 约束 + 空检索拒答，尚无引用后校验与逐句溯源。
4. **溯源粒度到分块**：`page_or_position` 为预留字段，尚未实现 PDF 页码/字符偏移定位。
5. **OCR 为可选重依赖**：文本链路已与 OCR 解耦，未安装 PaddleOCR 不影响文本问答。

---

## 九、后续路线

- [ ] 生成后引用校验：校验回答中的 `chunk_id` 是否真实存在于 references
- [ ] 逐句溯源：答案句子 → 证据块映射，未命中引用高亮提示
- [ ] 溯源精度：PDF 页码、字符偏移与原文跳转
- [ ] 相关性下限：低分证据过滤，进一步降低上下文噪声
- [ ] 评测体系：构建运营问答评测集，量化忠实度与引用命中率
- [ ] 部署：Docker 多阶段构建、反向代理与 HTTPS

---

## 十、文档索引

- [项目方案](docs/云策Agent项目方案.md)
- [功能文档](docs/云策Agent功能文档.md)
- [技术笔记：图文联动轻量化 RAG](docs/图文联动轻量化RAG技术笔记.md)
- [前端技术栈](docs/图文联动轻量化RAG前端技术栈.md)
- [前后端接口对齐标准](docs/前后端接口对齐标准.md)
- [技术价值与工程记录](docs/技术价值与工程记录.md)
- [开发基线](ARCH_BASELINE.md)
