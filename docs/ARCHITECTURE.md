# 智能文案工作台 · 架构与原理全览

> 版本：v2.4.0（代码实际功能）｜梳理日期：2026-09-15
> 代码根目录：`Claw/`

---

## 一、项目定位

面向短视频电商（抖音 / 小红书 / 视频号 / 快手）的 **AI 文案生产桌面工具**，把"看图写文案 → 对标爆款改写 → 优化分镜 → 跨平台适配"串成一条工作流，核心卖点是**去 AI 痕迹**和**平台差异化**。

| # | 模块 | 输入 | 输出 |
|---|------|------|------|
| M1 | 图文智能整合 | 产品实拍图 + 7 维产品信息 | 结构化素材卡 → 原创文案 |
| M2 | 对标文案改写 | 爆款文案（搜索/粘贴/链接抓取） | 五层拆解报告 → 适配改写文案 |
| M3 | 文案优化分镜 | 已有文案 | 优化后文案 + 视频分镜脚本 |
| M4 | 多平台适配 | 源平台文案 | 目标平台风格文案 / 批量多平台文案 |

---

## 二、技术栈

| 层 | 技术 | 说明 |
|----|------|------|
| 后端 | Python 3.10 + FastAPI + uvicorn | 单文件 `app.py` 承载全部路由，端口 **8877** |
| HTTP 客户端 | aiohttp | 全异步调用 LLM API、抓取网页 |
| 前端 | 原生 HTML/CSS/JS（零框架） | `index.html` + `style.css` + `app.js`（1646 行） |
| 桌面壳 | pywebview（WebView2）+ PyInstaller | 双进程：Python 后端 + 嵌入式浏览器窗口 |
| 启动器 | tkinter GUI | 另一种轻量启动方式（开系统浏览器） |
| LLM 接入 | 统一客户端 | OpenAI 兼容协议 + Anthropic 协议，多 profile 切换 |

依赖（`requirements.txt`）：`fastapi`、`uvicorn`、`python-multipart`、`aiohttp`、`aiofiles`、`pywebview`、`pyinstaller`、`Pillow`。已移除 jinja2，首页改用直接读 HTML 返回。

---

## 三、目录结构

```
智能文案工作台/
├── app.py                    # FastAPI 主应用（路由拆分到 routers/）
├── config.py                 # 配置管理：多 profile、路径、平台特征
├── desktop_main.py           # pywebview 桌面入口（subprocess 拉起后端）
├── gui_launcher.py           # tkinter 启动器（拉起后端 + 开浏览器）
├── llm_config.json           # LLM 配置（多 profile，含 API Key）
├── copywriting_desktop.spec  # PyInstaller 打包配置
├── build_desktop.bat         # 打包脚本
├── 启动工作台.bat             # 一键启动
├── requirements.txt
├── overview.md               # v2.1 交付报告
│
├── modules/                  # 业务逻辑层
│   ├── llm_client.py         # 统一 LLM 客户端（双协议/性能统计/JSON 解析）
│   ├── image_analyzer.py     # 图片视觉分析 + 信息整合
│   ├── copy_generator.py     # 原创文案 + 对标改写
│   ├── platform_adapter.py   # 对标拆解 + 跨平台适配
│   ├── optimizer.py          # 文案诊断优化
│   ├── storyboard.py         # 分镜脚本生成
│   ├── url_fetcher.py        # URL 抓取 + 平台登录引导（v2.1 新增）
│   ├── search_service.py     # 搜索适配器（Tavily/SearXNG/DuckDuckGo，v2.2）
│   ├── fetcher_adapter.py    # 抓取适配器（AutoGLM/MediaCrawler/直抓，v2.2）
│   ├── asr_service.py        # 音视频转写（faster-whisper/通义，v2.2）
│   └── video_analyzer.py     # ffmpeg 抽帧 + 视觉模型理解（v2.3）
│
├── prompts/                  # Prompt 工程层
│   ├── de_ai.py              # 去 AI 化规则 + 各模块专家 Prompt（20KB）
│   ├── platform_styles.py    # 四平台人设/话术/心理模型
│   └── copy_templates.py     # 5 种文案结构模板
│
├── templates/index.html      # 前端主页面（4 模块单页应用）
├── static/css/style.css      # 样式
├── static/js/app.js          # 前端全部交互逻辑
│
├── uploads/                  # 上传图片
├── output/                   # 生成文案落盘
└── desktop/                  # 图标、版本信息、Inno Setup 脚本
```

---

## 四、整体架构

### 4.1 分层与请求流向

```
┌──────────────────────────────────────────────────────────┐
│  桌面端（二选一）                                          │
│  ① pywebview 窗口 (desktop_main.py)                       │
│  ② tkinter 启动器 → 系统浏览器 (gui_launcher.py)           │
└───────────────┬──────────────────────────────────────────┘
                │  http://127.0.0.1:8877
┌───────────────▼──────────────────────────────────────────┐
│  FastAPI 应用 (app.py)                                    │
│  ┌────────────────────────────────────────────────────┐  │
│  │  路由层：M1/M2/M3/M4 业务 API + 系统配置 API        │  │
│  └──────────────┬─────────────────────────────────────┘  │
│  ┌──────────────▼─────────────────────────────────────┐  │
│  │  业务模块层 (modules/)                              │  │
│  │  ImageAnalyzer · CopyGenerator · PlatformAdapter   │  │
│  │  CopyOptimizer · StoryboardGenerator · UrlFetcher  │  │
│  └──────────────┬─────────────────────────────────────┘  │
│  ┌──────────────▼─────────────────────────────────────┐  │
│  │  Prompt 层 (prompts/)                               │  │
│  │  de_ai 规则 · platform_styles · copy_templates      │  │
│  └──────────────┬─────────────────────────────────────┘  │
│  ┌──────────────▼─────────────────────────────────────┐  │
│  │  LLMClient (llm_client.py)                          │  │
│  │  OpenAI 协议 ⇄ Anthropic 协议 · 视觉/文本双路       │  │
│  └──────────────┬─────────────────────────────────────┘  │
└─────────────────┼────────────────────────────────────────┘
                  │  HTTPS (aiohttp)
        ┌─────────▼─────────┐
        │  外部 LLM API      │
        │  DeepSeek / MiMo / │
        │  Qwen / 硅基流动等  │
        └───────────────────┘
```

### 4.2 关键设计特征

- **单后端进程，全异步**：所有路由 `async def`，LLM 调用和网页抓取都走 aiohttp，批量生成用 `asyncio.gather` 并发。
- **无状态 API + 文件落盘**：每次生成结果写 `output/` 目录（uuid 命名），但前端运行态靠 `STATE` 总线维持。
- **双模型路由**：`LLMClient.chat()`（文本）与 `LLMClient.vision()`（图片）完全独立，分别用 `model` 和 `vision_model`，互不干扰。
- **Mock 降级**：未配置 API Key 时，图片分析返回 `model_used: "mock"` 标记，前端识别后跳过视觉信息，文案模块返回占位文本，保证流程可跑通。

---

## 五、后端路由总表（app.py）

### 5.1 业务路由

| 方法 | 路径 | 模块 | 功能 |
|------|------|------|------|
| POST | `/api/analyze-image` | M1 | 上传图片 → 视觉分析 |
| POST | `/api/integrate-info` | M1 | 视觉结果 + 7 维信息 → 结构化素材卡 |
| POST | `/api/generate-copy` | M1 | 素材卡 → 原创文案 |
| GET | `/api/search-reference` | M2 | 搜热门文案（含兜底示例）；v2.3 前端搜索 UI 已移除，端点保留备用 |
| POST | `/api/analyze-reference` | M2 | 对标文案五层深度拆解（返回 JSON） |
| POST | `/api/rewrite-copy` | M2 | 拆解结果 + 产品信息 → 适配改写 |
| POST | `/api/fetch-url` | M2 | 抓取 6 平台 URL 正文（v2.1 新增） |
| GET | `/api/platform-login-guides` | M2 | 4 平台登录引导数据（v2.1 新增） |
| POST | `/api/optimize-copy` | M3 | 文案诊断 + 优化 |
| POST | `/api/generate-storyboard` | M3 | 文案 → 分镜脚本（JSON + 格式化文本） |
| POST | `/api/adapt-platform` | M4 | 源平台 → 目标平台风格转换 |
| POST | `/api/batch-generate` | M4 | 串行批量生成（旧版） |
| POST | `/api/batch-generate-v2` | M4 | `asyncio.gather` 并行批量（v2.1） |
| POST | `/api/transcribe-media` | M2 | 上传本地音视频转写（faster-whisper/通义，v2.2） |
| POST | `/api/transcribe-url` | M2 | 视频链接下载后转写（yt-dlp，v2.2） |
| POST | `/api/import-dataservice` | M2 | 蝉妈妈/新榜 CSV/JSON/Excel 导入（v2.2） |
| POST | `/api/analyze-video` | M2 | 上传本地视频→ffmpeg 抽帧→视觉理解（v2.3） |
| POST | `/api/analyze-video-url` | M2 | 视频链接→下载抽帧→视觉理解（v2.3） |
| GET | `/api/video-ffmpeg-status` | M2 | 检测本机 ffmpeg 是否可用（v2.3） |

### 5.2 系统路由

| 方法 | 路径 | 功能 |
|------|------|------|
| GET | `/` | 返回 `index.html` |
| GET | `/api/config` | 前端初始化：API 状态、模型名、平台特征、产品维度 |
| GET/POST | `/api/llm-config` | 读取（脱敏）/ 保存当前 profile 配置 |
| GET | `/api/llm-profiles` | 列出全部 profile |
| POST | `/api/llm-config/save-as` | 另存为新 profile |
| POST | `/api/llm-config/switch` | 切换激活 profile |
| DELETE | `/api/llm-config/profiles/{name}` | 删除 profile |
| GET | `/api/llm-test` | 测试连通性（先试 `/models`，再发 chat） |
| GET | `/api/llm-perf` | 性能基准（avg/min/max/p50/p95） |
| GET/POST | `/api/model-history` | 模型变更历史 |
| GET | `/api/outputs` | 列出输出文件 |
| GET | `/api/module-configs` | 读取 M1~M4 模块级模型配置（v2.3） |
| GET/PUT | `/api/module-configs/{module_id}` | 读取/更新单个模块模型配置（v2.3） |

---

## 六、四大工作流原理

### 6.1 M1 图文智能整合

```
产品图片 ──► /api/analyze-image
              │ base64 编码
              ▼
         LLMClient.vision()  ← 视觉模型(vision_model)
              │  VISION_ANALYSIS_EXPERT_PROMPT
              ▼
         视觉描述文本 ──┐
                        │  /api/integrate-info
7 维产品信息 ───────────┤
(钩子/卖点/痛点/人群/   │  InfoIntegrator.integrate()
 场景/体验/背书)        │  INFO_INTEGRATION_EXPERT_PROMPT
                        ▼
              结构化素材卡 (JSON)
              · product_profile     一句话定位/核心优势
              · copy_angles[]       文案切入点+钩子句
              · key_messages[]      关键信息
              · tone_guide          情感基调
              · consumer_insights   消费者洞察
              · differentiation     差异化
              · risk_points[]       风险点
                        │  /api/generate-copy
                        ▼
              CopyGenerator.generate_original()
              · 注入平台 system_prompt（platform_styles）
              · 注入 DE_AI_RULES
              · AIDA/PAS/4U 模型 + 6 项自检清单
                        ▼
                   原创文案（落盘 output/）
```

**要点**：
- 视觉分析与文本生成用**不同模型**（`vision_model` vs `model`），这是诊断报告中确认的正确路由。
- 无 Key 时视觉分析返回 mock，前端 `integrateInfo()` 检测 `model_used === 'mock'` 后不传视觉描述，避免把占位文本喂给整合步骤。
- 素材卡是后续 M2/M3/M4 的数据源头，通过前端总线共享。

### 6.2 M2 对标文案改写

```
获取对标文案 ──┬─ 关键词搜索 → DuckDuckGo HTML 解析
              ├─ 链接抓取   → url_fetcher 平台识别+正文提取
              └─ 手动粘贴
                        │  /api/analyze-reference
                        ▼
              PlatformAdapter.analyze_reference()
              REFERENCE_ANALYSIS_PROMPT（爆款逆向工程师）
              temperature=0.4, response_json=True
                        ▼
              五层拆解报告 (JSON)
              ① surface_structure    叙事弧线/节奏/标点
              ② psychology_chain     注意力钩子/信任阶梯/情绪曲线/社交货币
              ③ conversion_funnel    停留/阅读推进/决策推动/行动触发
              ④ viral_formula        爆款公式+必要条件+最适合
              ⑤ risk_warning[]       风险预警
                 replicable_elements[] 可复刻要素
                        │  /api/rewrite-copy
                        ▼
              CopyGenerator.rewrite_from_reference()
              · 注入拆解结果 + 爆款公式 + 产品卡
              · 改写三原则：神似形不似 / 产品即主角 / 适配平台
              · temperature=0.85
                        ▼
                   改写文案
```

**搜索兜底机制**：DuckDuckGo 请求失败或无结果时，`_fallback_results()` 返回按平台定制的示例文案模板，保证 UI 不空。

**链接抓取**（`url_fetcher.py`）：
- 6 平台 URL 正则识别（小红书/抖音/视频号/快手/微博/B站）。
- aiohttp 抓取（浏览器 UA、5 次重定向、2MB 上限）。
- 自写 `HTMLParser` 提取 title/description/article 正文，跳过 nav/header/footer/script。
- 平台特定清洗（小红书去"发布于/点赞收藏"，抖音去 @和#话题 等）。
- 失败时给出友好提示（需登录/反爬/超时），并引导用"平台登录引导"手动操作。

### 6.3 M3 文案优化 + 分镜

```
待优化文案 ──┬─ /api/optimize-copy
             │   CopyOptimizer.optimize()
             │   COPY_OPTIMIZATION_PROMPT（文案诊断医生）
             │   · 5 维质量评分
             │   · 7 大病灶识别
             │   · 输出【优化后文案】+【诊断报告】
             │   temperature=0.7
             ▼
         优化后文案 ──┐
                      │  /api/generate-storyboard
                      ▼
              StoryboardGenerator.generate()
              STORYBOARD_PROMPT（10 年短视频导演）
              · 开场 3 秒法则 / 镜头语法 / 运镜节奏
              · temperature=0.6, response_json=True
              ▼
              分镜 JSON: shots[]
                number/duration/type/visual/narration/
                camera/subtitle/emotion_tag/note
              + production_tips
              ▼
              format_storyboard_for_display() → 可读文本
```

优化结果解析用多分隔符兼容（`【优化后文案】`/`[优化后文案]`/`**优化后文案**`/`优化后文案：` 等）。

### 6.4 M4 多平台适配 + 批量生成

```
源文案 + 源平台 → 目标平台
        │  /api/adapt-platform
        ▼
  PlatformAdapter.adapt_for_platform()
  · 注入双方 PLATFORM_FEATURES（tone/style/structure）
  · 适配 6 原则 + DE_AI_RULES
  · temperature=0.8
        ▼
  目标平台文案

批量生成：
  素材卡 + N 个平台
        │  /api/batch-generate-v2
        ▼
  asyncio.gather(*[generate_original(...) for p in platforms])
        ▼
  {平台: 文案} 字典（并发，总耗时≈最慢的一个）
```

平台特征（`config.py` PLATFORM_FEATURES）：

| 平台 | 字数 | 语气 | 结构 |
|------|------|------|------|
| 抖音 | ≤500 | 短平快、强节奏、前3秒钩子 | 钩子→痛点放大→产品解决→效果展示→行动号召 |
| 小红书 | ≤1000 | 细腻种草、闺蜜感 | 封面吸引→个人体验→细节拆解→对比效果→购买引导 |
| 视频号 | ≤600 | 生活化、真诚推荐 | 场景引入→真实体验→产品亮点→走心推荐→社交分享 |
| 快手 | ≤400 | 接地气、老铁文化、直给 | 直击痛点→产品亮相→效果炸裂→价格优势→老铁上车 |

---

## 七、LLM 统一客户端（llm_client.py）

### 7.1 双协议路由

```
LLMClient.chat() / vision()
       │
       ├── api_protocol == "openai"
       │     POST {api_base}/chat/completions
       │     Authorization: Bearer {key}  (或自定义 auth_header)
       │     视觉: image_url + base64 data URI
       │     支持 response_format: json_object
       │
       └── api_protocol == "anthropic"
             POST {api_base}/messages
             x-api-key + anthropic-version: 2023-06-01
             system 单独字段（不进 messages）
             视觉: image source base64
```

`_build_headers()` 支持三种认证：
1. 自定义头名（如小米 MiMo 用 `api-key` 头）；
2. Anthropic 的 `x-api-key`；
3. 标准 `Authorization: Bearer`。

### 7.2 横切能力

| 能力 | 实现 |
|------|------|
| 性能统计 | 类级 `perf_stats`，记录 vision/chat/connect 耗时（有界，每类保留最近 200 条），`/api/llm-perf` 输出 avg/min/max/p50/p95 |
| 模型历史 | 类级 `model_history` 列表，保存/切换配置时追加（有界，保留最近 100 条） |
| 连通性测试 | `test_connection()`：OpenAI 先 GET `/models`，失败再发 chat；Anthropic 直接发 chat |
| JSON 解析 | `extract_json_from_llm_output()` 三策略：① ` ```json ` 代码块 ② ` ``` ` 代码块 ③ 括号匹配栈提取最外层 `{}`（处理字符串转义） |
| Mock 降级 | 各业务模块在无 Key 时返回 mock 数据，不调 LLM |

---

## 八、Prompt 工程体系（prompts/）

### 8.1 去 AI 化引擎（de_ai.py）

三层规则叠加到所有生成类 Prompt：

- **12 条严禁**：模板开头、连接词堆砌、总结句、强调句、并列结构、重复句式、生硬指代、长难句、解释括号、AI 营销腔、空洞情感词、互联网黑话。
- **10 条必须**：口语化、情绪化、个人化、细节感、节奏感、接地气、真实感、互动感、缺陷暴露、场景具体。
- **3 组 AI 风→真人改写示例**（few-shot）。
- 另有 `NATURAL_WRITING_GUIDE`：开头 6 策略 / 正文 7 要点 / 收尾 5 方式 / 句式节奏。

### 8.2 专家人设矩阵

| Prompt | 人设 | 温度 | 输出 |
|--------|------|------|------|
| VISION_ANALYSIS_EXPERT_PROMPT | 12 年电商视觉分析总监 | 0.7 | 四层视觉分析文本 |
| INFO_INTEGRATION_EXPERT_PROMPT | 15 年产品文案策略总监 | — | 严格 JSON 素材卡 |
| REFERENCE_ANALYSIS_PROMPT | 爆款文案逆向工程师 | 0.4 | 五层拆解 JSON |
| COPY_OPTIMIZATION_PROMPT | 文案诊断医生 | 0.7 | 【优化后文案】+【诊断报告】 |
| STORYBOARD_PROMPT | 10 年短视频导演 | 0.6 | 分镜 JSON |
| ORIGINAL_COPY / REWRITE | 10 年新媒体文案总监 | 0.8 / 0.85 | 成稿文案 |

### 8.3 平台风格（platform_styles.py）

`PLATFORM_STYLES` 为四平台各定义 `system_prompt`（专家人设 + 创作法则 + 话术 DNA + 心理触发链 + 质量红线）和 `user_template`，通过 `get_platform_prompt(platform)` 取用。

> 已启用：`user_template` 由 `CopyGenerator._format_user_template()` 与产品素材卡安全合并（占位符缺失字段留空，异常时回退素材卡 JSON）。

### 8.4 文案结构模板（copy_templates.py）

`COPY_STRUCTURES` 定义 5 种文案类型（种草/短视频口播/好物推荐/测评对比/教程分享），每种含 structure / psychology_model / tone / key_elements / 分步比例；`PLATFORM_COPY_TYPE_MAP` 映射平台→默认文案类型。

---

## 九、配置管理（config.py）

### 9.1 多 Profile 机制

`llm_config.json` 结构：
```json
{
  "profiles": {
    "配置名": { api_base, api_key, model, vision_model, ... }
  },
  "active": "当前激活的配置名",
  "module_configs": {           // v2.3：M1~M4 模块级独立模型
    "m1": { "mode": "default|profile|custom", "profile": null, "custom": null }
    // m2/m3/m4 同构；default=跟随全局，profile=指定配置，custom=本模块内联自定义
  }
}
```

- 旧版扁平格式自动升级为 profiles 格式（`_read_store` 兼容）。
- 不能删除当前激活 profile，至少保留一个。
- 支持另存为、切换、重命名、删除。

### 9.2 配置加载优先级

```
LLM_DEFAULTS（内置默认）
    ↓ 覆盖
当前激活 profile（llm_config.json）
    ↓ 覆盖
环境变量（LLM_API_KEY / LLM_API_BASE / LLM_API_PROTOCOL /
         LLM_AUTH_HEADER / LLM_MODEL / VISION_MODEL）  ← 最高优先级
```

### 9.3 热更新

保存/切换/删除 profile 后调用 `reload_llm_config()`：
1. 重新 `load_llm_config()`；
2. 赋值 `config.LLM_CONFIG = new_cfg`；
3. **显式重绑定**各业务模块的 `LLM_CONFIG` 属性（`ia.LLM_CONFIG = new_cfg` 等）。

旧版只更新了 `config` 模块，各业务模块 `from config import LLM_CONFIG` 拿到的是旧引用；现在直接重绑模块属性，函数运行时查模块全局即可拿到新配置。

### 9.4 安全处理

- API Key 读取时脱敏返回（`前4位****后4位`），前端不回填明文，避免误存假 Key。
- 前端保存时：输入框为空或含 `****` 则不提交 Key 字段，保留原值。
- 环境变量设置 Key 时，前端输入框禁用并提示。

> ⚠️ **安全提醒**：当前 `llm_config.json` 中存有明文真实 API Key（TokenPlan/MiMo）。该文件若随项目分发或提交 Git 会导致密钥泄露，建议：① 加入 `.gitignore`；② 轮换已暴露的 Key；③ 生产环境改用环境变量或系统密钥环。

### 9.5 路径双模式

| 模式 | 判断条件 | 上传/输出/配置目录 |
|------|----------|-------------------|
| 开发模式 | 无 `CW_CONFIG_FILE` 环境变量 | 项目目录下 `uploads/`、`output/`、`llm_config.json` |
| 桌面模式 | 有 `CW_CONFIG_FILE` | `%APPDATA%/CopywritingWorkstation/` |

---

## 十、桌面端双进程架构

### 10.1 pywebview 模式（desktop_main.py）

```
用户启动 exe
    │
    ▼
desktop_main.py (主进程, pywebview)
    │ subprocess.Popen + CREATE_NO_WINDOW
    │ 环境变量 CW_CONFIG_FILE/CW_UPLOAD_DIR/CW_OUTPUT_DIR 指向 AppData
    ▼
app.py (子进程, uvicorn 127.0.0.1:8877)
    │ 日志只写 app.log，不输出控制台
    │
    │ 主进程轮询端口（最多 30 秒，60 次×0.5s）
    ▼
pywebview 打开 1400×900 窗口 → 加载 http://127.0.0.1:8877
    │
    ▼
窗口关闭 → terminate 子进程 + kill 占用 8877 端口的进程
```

- `IS_FROZEN`（`sys.frozen`）判断是否 PyInstaller 打包环境，打包时 stdout/stderr 重定向 devnull。
- `--backend-only` 参数：只跑 uvicorn 不开窗口（用于调试/外接浏览器）。
- 工具函数：`find_free_port` / `check_port` / `kill_port_process`。

### 10.2 tkinter 启动器（gui_launcher.py）

轻量替代：480×380 窗口，检测端口 → `subprocess.Popen` 启动 `python app.py` → 开系统浏览器；可停止服务（netstat + taskkill）；退出启动器不停止服务。

### 10.3 打包（copywriting_desktop.spec + build_desktop.bat）

- 入口 `desktop_main.py`，`console=False`，UPX 压缩，图标 `desktop/app_icon.ico`。
- datas 打包 templates/static/modules/prompts/config.py/app.py/图标。
- hiddenimports：uvicorn 子模块、fastapi、starlette、aiohttp、aiofiles、webview（含 winforms 平台）、clr_loader、pythonnet、PIL。
- excludes：matplotlib、numpy、pandas、tkinter、unittest、test、distutils、setuptools。
| `build_desktop.bat` / `启动工作台.bat` 硬编码 Python 路径 | [已修复] 改为 py -3 → PATH python → 常见安装路径依次查找，硬编码仅作兜底 |

> ⚠️ dist 中出现 PyQt5、pythonnet 等包，说明打包可能混入了不必要依赖（spec 的 hiddenimports 含 pythonnet/clr_loader），会增大体积，可按需精简。

---

## 十一、前端架构（index.html + app.js）

### 11.1 结构

- **单页应用**：左侧 4 模块导航 + 右侧工作区，`switchModule(n)` 切换 `.module-panel.active`。
- 每个模块独立的输入区/输出区，结果卡片带"复制/优化/分镜/适配"快捷按钮。
- 全局组件：loading 遮罩、toast、设置弹窗、平台登录引导弹窗。

### 11.2 全局数据总线（v2.1 核心）

```javascript
STATE.exports = {
    integration: null,   // M1 素材卡
    copy_m1: null,       // M1 文案
    copy_m2: null,       // M2 改写文案
    copy_m3: null,       // M3 优化文案
    batch_results: null, // 批量结果 {平台: 文案}
    platform_m1: null,   // M1 选的平台
}
```

- `publishExport(key, value)`：模块产出后发布，同时刷新"引入"按钮状态。
- `importData(targetField, sourceKey)`：跨模块填充表单/文本域。
- 快捷按钮：M1 结果可"📤到模块2/3"，M4 可"📥从模块1/2/3 引入"，批量结果可直发 M3/M4。

### 11.3 配置弹窗

- profile 下拉切换/另存为/删除。
- 协议选择（OpenAI/Anthropic）联动提示文案。
- 快速预设表 `PRESETS`：DeepSeek、硅基流动、通义千问、TokenPlan-MiMo、小米 MiMo 官方（OpenAI/Anthropic 两种）、TokenPlan 代理。
- temperature 滑块、max_tokens、测试连接（先保存新 Key 再测）。

### 11.4 快捷键

- `Ctrl+1~4`：切换模块；
- `Ctrl+Enter`：提交当前模块主操作；
- `Esc`：关闭弹窗。

---

## 十二、关键设计决策总结

| 决策 | 理由 |
|------|------|
| 零前端框架 + 原生 JS | 桌面工具体量小，减少打包体积和构建步骤 |
| FastAPI 全异步 | LLM 调用是 IO 密集，async + aiohttp 提高并发；批量生成 gather 并行 |
| 统一 LLMClient 双协议 | 一套代码兼容 OpenAI/Anthropic 及各类中转代理（MiMo/硅基流动等） |
| 视觉/文本模型分离 | 多模态模型和文本模型可独立配置，适配不同供应商性价比 |
| Prompt 即代码 | 所有专家人设、去 AI 规则、平台风格以 Python 常量管理，版本可控 |
| 多 profile + 环境变量覆盖 | 方便在多个 API 供应商间切换，部署时用环境变量注入密钥 |
| Mock 降级 | 无 Key 也能演示全流程，降低试用门槛 |
| 双进程桌面架构 | 后端和 UI 隔离，崩溃互不影响；端口轮询保证就绪后再开窗口 |
| 前端数据总线 | 四模块不孤立，素材卡/文案可跨模块流转，形成完整工作流 |

---

## 十三、已知问题与改进建议

### 13.1 已知问题修复状态

| 编号 | 问题 | 当前状态 |
|------|------|----------|
| P0-1~P0-4 | 路由不传 LLM 配置 / 缺 auth_header / 对标 prompt 无 JSON 要求 | ✅ 已修复（方法签名完整传参，prompt 末尾有 JSON 要求） |
| P1-1 | JSON 解析逻辑各写各的 | ✅ 已统一为 `extract_json_from_llm_output()` |
| P1-2 | 前端不判断 mock 数据 | ✅ app.js 第 242 行检测 `model_used==='mock'` |
| P1-3 | 优化结果解析脆弱 | ✅ 多分隔符兼容 |
| P1-4 | 适配 prompt 缺去 AI 规则 | ✅ 已注入 DE_AI_RULES |
| P1-5 | generate_original 不传 auth_header | ✅ 随 P0 统一修复 |
| P1-6 | 未使用的 IMAGE_INFO_INTEGRATION_PROMPT 导入 | ✅ app.py 已移除该导入 |
| P2-1 | api_auth 重复赋值 | ✅ 已修复 |
| P2-2 | aiohttp Session 每次新建未复用 | ⚠️ 未修复（低优先级，建议用应用级 Session 池） |
| P2-3 | platform_styles 的 user_template 未被使用 | [已修复] CopyGenerator._format_user_template 已启用该模板 |
| P2-4 | 类型标注错误 | ✅ 已修正为 dict |
| P2-5 | reload_llm_config 不更新模块引用 | ✅ 已显式重绑各模块 LLM_CONFIG |

### 13.2 其他发现

| 问题 | 建议 |
|------|------|
| 版本号不一致（历史问题） | [已修复] index.html 用 <!--APP_VERSION--> 占位符注入，desktop_main 从 config 单点导入，启动横幅读 APP_VERSION |
| `llm_config.json` 明文存 API Key | 加入 `.gitignore`，轮换已暴露 Key，桌面端可考虑 DPAPI 加密 |
| `build_desktop.bat` / `启动工作台.bat` 硬编码 Python 路径 | [已修复] 改为 py -3 → PATH python → 常见安装路径依次查找，硬编码仅作兜底 |
| dist 混入 PyQt5/pythonnet 等非必要依赖 | 精简 hiddenimports，pywebview 仅需 EdgeChromium 后端时可不打包 pythonnet |
| DuckDuckGo HTML 搜索易被反爬，结果不稳定 | 可接入官方搜索 API 或平台站内搜索；当前兜底示例已缓解 |
| 链接抓取对需登录页面无能为力 | 当前已提供登录引导弹窗（手动复制），属合理产品取舍 |
| 无鉴权的本地服务绑定（历史问题） | [已修复] app.py 已改为 host="127.0.0.1"，仅本地回环 |
| 输出文件只增不清理 | 可加定期清理或按会话归档 |

---

## 十四、启动方式速查

```powershell
# 开发模式（Web）
python app.py
# → http://localhost:8877

# 仅后端（外接浏览器/调试）
python app.py --backend-only
# 或打包后: 智能文案工作台.exe --backend-only

# tkinter 启动器
python gui_launcher.py

# 打包桌面版
.\build_desktop.bat
# → dist\智能文案工作台\智能文案工作台.exe
```

配置 API：打开后点右上角 ⚙️，或直接编辑 `llm_config.json`；也可用环境变量 `LLM_API_KEY` / `LLM_API_BASE` / `LLM_MODEL` / `VISION_MODEL` 注入。
