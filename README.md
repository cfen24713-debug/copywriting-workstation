# 智能文案工作台（Copywriting Workstation）

面向短视频电商场景的本地 AI 文案创作工作台。上传产品图、粘贴对标链接或视频，由大模型自动完成「素材整合 → 原创生成 → 对标改写 → 去 AI 味优化 → 分镜脚本 → 多平台适配」全流程，产出可直接发布到抖音 / 小红书 / 视频号 / 快手的成稿。

后端基于 FastAPI，前端为原生 HTML/CSS/JS，默认仅监听 `127.0.0.1:8877`，可浏览器打开，也可用 pywebview 打包成 Windows 桌面应用。

---

## 一、它解决什么问题

做短视频电商文案的人通常要在好几个工具之间来回切：先用识图工具看产品图，再去搜对标爆款，然后手写改写，再分别改成四个平台的语气，最后还要拆分镜。这个项目把这条链路收进一个本地工作台：

- **产品信息靠"喂"不靠"想"**：上传产品图（甚至对标视频），视觉模型直接抽出卖点、人群、场景，避免凭空编产品参数。
- **四个平台一套话术**：抖音要钩子、小红书要闺蜜感、视频号要真诚、快手要直给——平台语气和长度约束内置在提示词里，不用每次自己写 prompt。
- **去掉 AI 味**：内置去 AI 化写作规则，输出更像真人带货口播，而不是八股文。
- **模型随便换**：OpenAI 兼容协议和 Anthropic 协议都支持，可以接 DeepSeek、通义、硅基流动、小米 MiMo、商汤、阶跃、本地 Ollama 等；每个业务模块还能单独指定用哪个模型（比如 M1 用便宜模型跑批量，M3 用强模型写分镜）。
- **数据不出本机**：服务只跑在 localhost，配置文件和生成产物都在本地，不依赖任何第三方 SaaS 账号。

---

## 二、主要功能

四大核心模块（对应界面上的 M1~M4）：

| 模块 | 能力 | 关键接口 |
|---|---|---|
| **M1 图文整合 + 原创生成** | 上传产品图 → 视觉模型识别 → 与手填卖点整合成产品素材卡 → 生成原创文案；支持四平台并行批量生成 | `POST /api/analyze-image`、`POST /api/integrate-info`、`POST /api/generate-copy`、`POST /api/batch-generate-v2` |
| **M2 对标拆解 + 改写** | 粘贴对标文案 / 链接 / 视频稿，五层深度拆解（钩子、结构、痛点、话术、行动指令），再套到自己产品上二次创作 | `POST /api/analyze-reference`、`POST /api/rewrite-copy`、`GET /api/search-reference` |
| **M3 优化 + 分镜** | 给已有文案做去 AI 味/节奏优化，并按平台生成分镜脚本（镜头数 1~20，含运镜、配音、重点） | `POST /api/optimize-copy`、`POST /api/generate-storyboard` |
| **M4 多平台适配** | 把一篇成稿改写成另一个平台的语气、长度和标签风格 | `POST /api/adapt-platform` |

配套能力：

- **素材获取**：通用网页直抓；小红书/抖音/快手/视频号可走 AutoGLM 浏览器 Agent 或本地 MediaCrawler（Playwright）降级链。
- **视频转文字**：对标视频链接（yt-dlp 下载）或本地音视频文件，用 faster-whisper（本地免费）或通义听悟 API 转写，转写稿自动进 M2 拆解。
- **视频理解**：上传本地视频或视频链接，ffmpeg 抽 2~16 帧，交给视觉模型逐帧理解内容/产品/场景/节奏（`POST /api/analyze-video`、`POST /api/analyze-video-url`）。
- **联网搜索**：Tavily / SearXNG / DuckDuckGo 三适配器自动降级，用于产品资料和对标素材检索。
- **数据导入**：粘贴蝉妈妈 / 新榜导出的 CSV/JSON/Excel 路径，自动识别文案列。
- **配置管理**：多套 LLM Profile 一键切换；M1~M4 可分别选"跟随全局 / 指定 Profile / 本模块自定义 Key"；界面上可在线测连通性、看性能统计。

---

## 三、安装方法

### 环境要求

- Python 3.10+
- （可选）[ffmpeg](https://ffmpeg.org/)：视频抽帧必需；不装则视频理解功能不可用，其余功能正常。

### 步骤

```bash
# 1. 克隆并进入目录
git clone <your-fork-url>
cd copywriting-workstation

# 2. 安装依赖（建议先建虚拟环境）
pip install -r requirements.txt
# 桌面窗口版：pip install -r requirements-desktop.txt
# 开发/测试：pip install -r requirements-dev.txt
# 想复现已验证版本：pip install -r requirements.lock

# 3. 可选能力（按需）
pip install faster-whisper   # 本地免费视频转文字
pip install yt-dlp           # 下载抖音/快手/B站等对标视频
pip install openpyxl          # Excel 数据导入

# 4. 准备配置（Windows 用 copy，macOS/Linux 用 cp）
copy llm_config.example.json llm_config.json
# 然后编辑 llm_config.json，填入你自己的 api_key / api_base / model
```

### 配置 LLM

最小可用的 `llm_config.json`（OpenAI 兼容协议，以 DeepSeek 为例）：

```json
{
  "profiles": {
    "默认配置": {
      "api_protocol": "openai",
      "api_base": "https://api.deepseek.com/v1",
      "api_key": "sk-你的key",
      "model": "deepseek-chat",
      "vision_model": "deepseek-chat",
      "temperature": 0.8,
      "max_tokens": 4096
    }
  },
  "active": "默认配置"
}
```

也可以全部用环境变量覆盖（优先级高于配置文件）：

```bash
set LLM_API_KEY=sk-你的key
set LLM_API_BASE=https://api.deepseek.com/v1
set LLM_MODEL=deepseek-chat
```

搜索 / 抓取 / 转写相关的可选环境变量见 `config.py` 末尾（`TAVILY_API_KEY`、`SEARXNG_BASE_URL`、`MEDIACRAWLER_BASE_URL`、`TINGWU_API_KEY` 等），不配置时自动走兜底或禁用。

---

## 四、使用方法

### 方式一：浏览器版（开发模式）

```bash
python app.py
```

打开 <http://127.0.0.1:8877> ，在页面右上角「设置」里选一个模型 Profile，然后按 M1→M2→M3→M4 走流程。交互式 API 文档在 <http://127.0.0.1:8877/docs>。

### 方式二：Windows 桌面版

```bash
python gui_launcher.py
# 或双击「启动工作台.bat」
```

启动器会自动拉起后端并用 pywebview 开一个独立窗口。打包成 exe：

```bash
build_desktop.bat
# 产物在 dist/，配合 desktop/setup.iss 可用 Inno Setup 生成安装包
```

### 典型工作流

1. **M1**：上传产品图 → 视觉识别 → 补全卖点/人群/场景 → 点「生成原创」，可选四平台并行。
2. **M2**：粘贴一条对标爆款文案（或粘贴对标视频链接自动转写）→ 点「深度拆解」→ 把拆解结果连同自己产品素材卡一起「改写」。
3. **M3**：把满意的初稿贴进来「优化」去 AI 味，再一键「生成分镜」。
4. **M4**：选源平台和目标平台，把成稿改成另一平台的版本。
5. 所有成稿自动落盘到 `output/`，上传的原图在 `uploads/`，日志在 `logs/`。

---

## 五、输入输出示例

下面示例假设服务已在 `127.0.0.1:8877` 运行。所有接口统一返回 `{"success": true, ...}` 或 `{"success": false, "error": "..."}`。

### 1. M1 生成原创文案

```bash
curl -X POST http://127.0.0.1:8877/api/generate-copy ^
  -H "Content-Type: application/json" ^
  -d "{\"platform\":\"小红书\",\"copy_type\":\"种草文案\",\"product_brief\":{\"product_name\":\"冷萃咖啡冻干\",\"core_selling\":\"冷水3秒速溶，0添加蔗糖\",\"pain_point\":\"夏天想喝冰美式但咖啡店排队\",\"target_user\":\"20-35岁上班族\",\"scene\":\"办公室/通勤\",\"experience\":\"口感接近现萃，不酸不涩\"}}"
```

成功响应（节选）：

```json
{
  "success": true,
  "copy_text": "救命！这个冷萃冻干我已经囤了第三盒了😭\n早上到工位倒瓶矿泉水摇三下就是一杯冰美式…",
  "output_file": "output/copy_a1b2c3d4.txt"
}
```

四平台并行批量生成：

```bash
curl -X POST http://127.0.0.1:8877/api/batch-generate-v2 ^
  -H "Content-Type: application/json" ^
  -d "{\"platforms\":[\"小红书\",\"抖音\",\"视频号\",\"快手\"],\"product_brief\":{\"product_name\":\"冷萃咖啡冻干\"}}"
```

响应：`{"success": true, "results": {"小红书": "...", "抖音": "...", "视频号": "...", "快手": "..."}, "errors": null}`

### 2. M2 对标拆解 + 改写

先拆解：

```bash
curl -X POST http://127.0.0.1:8877/api/analyze-reference ^
  -H "Content-Type: application/json" ^
  -d "{\"reference_text\":\"别再去咖啡店排队了！这杯冷萃冻干冷水3秒即溶…\"}"
```

再改写（把上一步的 `analysis` 传回 `reference_analysis`）：

```bash
curl -X POST http://127.0.0.1:8877/api/rewrite-copy ^
  -H "Content-Type: application/json" ^
  -d "{\"platform\":\"抖音\",\"reference_text\":\"别再去咖啡店排队了！…\",\"reference_analysis\":{\"hook\":\"反向否定开场\"},\"product_brief\":{\"product_name\":\"冷萃咖啡冻干\"}}"
```

### 3. M3 生成 AI 分镜

```bash
curl -X POST http://127.0.0.1:8877/api/generate-storyboard ^
  -H "Content-Type: application/json" ^
  -d "{\"copy_text\":\"早上到工位倒瓶矿泉水摇三下就是一杯冰美式\",\"platform\":\"抖音\",\"shot_count\":6}"
```

成功响应：

```json
{
  "success": true,
  "storyboard": { "shots": [ {"shot": 1, "duration": "0-3s", "visual": "...", "voiceover": "..." } ] },
  "formatted": "【分镜脚本】\n总时长：约30秒 | 建议镜头数：6个\n镜头1（0-3s）：…",
  "output_file": "output/storyboard_1a2b3c4d.json"
}
```

### 4. M4 跨平台适配

```bash
curl -X POST http://127.0.0.1:8877/api/adapt-platform ^
  -H "Content-Type: application/json" ^
  -d "{\"copy_text\":\"姐妹们！这个我真的会无限回购…\",\"source_platform\":\"小红书\",\"target_platform\":\"抖音\"}"
```

### 5. 上传图片做视觉识别

```bash
curl -X POST http://127.0.0.1:8877/api/analyze-image -F "file=@product.jpg" -F "user_hint":"这是一款冷萃咖啡冻干"
```

### 6. 健康检查 / 配置

```bash
curl http://127.0.0.1:8877/api/config          # 当前能力状态（ffmpeg/whisper/yt-dlp 是否可用）
curl http://127.0.0.1:8877/api/llm-profiles   # 已配置的模型 Profile（不回显 api_key 明文）
```

---

## 目录结构

```
copywriting-workstation/
├── app.py                  # FastAPI 入口（127.0.0.1:8877）
├── config.py               # 版本号、路径、LLM 默认值、平台特性
├── desktop_main.py         # pywebview 桌面窗口
├── gui_launcher.py         # tkinter 启动器
├── llm_config.example.json # 配置模板（可提交 Git）
├── llm_config.json         # 本地真实配置（含 Key，已 gitignore）
├── routers/                # API 路由：copy / rewrite / optimize / adapt / media / system / common / pages
├── modules/                # 业务逻辑：llm_client、image_analyzer、copy_generator、
│                           #   platform_adapter、optimizer、storyboard、url_fetcher、
│                           #   search_service、fetcher_adapter、asr_service、video_analyzer
├── prompts/                # 平台风格、去 AI 化规则、文案模板
├── templates/index.html    # 单页前端
├── static/                 # css/js
├── desktop/                # 桌面打包资源（图标、版本信息、Inno Setup 脚本）
├── scripts/smoke_test.py   # 最小冒烟测试
└── docs/                   # 架构与历史文档
```

## 安全说明

- `llm_config.json` 包含你的真实 API Key，**已在 `.gitignore` 中排除，请勿提交**。开源前请确认仓库里没有任何带 Key 的历史文件。
- 服务默认只监听 `127.0.0.1`，不要改绑 `0.0.0.0` 暴露到公网——它没有鉴权。
- 上传文件名经过 basename + 扩展白名单清洗，防路径穿越；临时抽帧目录用完即删。
- 换 Key 直接编辑 `llm_config.json` 后重启 `app.py`。
- 本地 API 使用每次启动随机生成的令牌，并校验 Host/Origin；不要把服务改绑到局域网或公网。
- URL 抓取/下载会拒绝本机与内网地址；上传图片默认上限 20 MB，音视频默认上限 500 MB，可用 `CW_MAX_IMAGE_MB` / `CW_MAX_MEDIA_MB` 调整，上传文件默认保留 7 天（`CW_UPLOAD_RETENTION_DAYS`）。

## 许可证

[MIT](./LICENSE)
