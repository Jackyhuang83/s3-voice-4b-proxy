# GDGS P3 扩展：Gemini 原生联网搜索与识图（2026-11-29）

**范围澄清**：用户询问“没有 Gemini 联网搜索吗？”——此前 PR #53（已合并但仍未 VPS 上线）仅包含 DeepSeek 与 OpenAI。本阶段补充 **Gemini 官方 Google Search Grounding**，一并放入首次生产上线，避免多次生产修改。不得修改已运行的 UI v3、WebVoice、WebAuth 鉴权、A03/A04、Caddy/Cloudflare、ESP32。

**先核对成熟资料**：
- Google 官方 Google Search Grounding（原生 `generateContent`）：https://aistudio.google.com/docs/google-search?generate-content=true ，现成 `tools:[{"google_search":{}}]`，原生 REST endpoint `/v1beta/models/<model>:streamGenerateContent?alt=sse`。
- 官方多模态图片：https://aistudio.google.com/docs/image-understanding?generate-content=true ，原生 `inline_data:{"mime_type":"image/jpeg","data":"base64"}`；不开发 OCR / Vision 模型。
- https://aistudio.google.com/docs/openai ：普通 Google OpenAI-compatible Chat Completions **不等同**原生 Google Search 工具。Gemini 原生服务端搜索必须切到 Google 官方原生 endpoint，不能简单透传 OpenAI `tools`。
- 现行 Google Interactions API 已是推荐接口；既有 `generateContent` 仍为官方完整支持的成熟 API。此增量需求需保留既有 Chat Completions 20 轮聊天上下文及 SSE，优先选择已证实兼容历史消息/图片的原生 `streamGenerateContent` 作为**最小格式映射**。不引入新 Docker、SDK、服务端状态存储或后端搜索引擎。
- https://aistudio.google.com/docs/terms#grounding-with-google-search 中 Google 对 Grounded Results/搜索建议的展示、禁缓存及数据使用规定需要核对并落实；敏感图片/私密聊天需要注意 Google API 服务条款及计费。

## 本增量阶段完整路线（100 权重点；单一集中的 PR #54，原 P0～P3 路线不变）

| 阶段 | 权重 | PR | 交付 / 依赖 | 验收 |
|---|---:|---:|---|---|
| G0 官方协议、费用与展示条款 | 20% | 1/1 的前置 | 基于 PR #53 已合并基线；核实 Google原生搜索/多模态/引用/条款 | 官方资料、用户既有模型端点、UI 影响和代码白名单均有明确依据 |
| G1 最小 Gemini 原生适配 | 45% | 1/1 | 现有私人模型目录新增 opt-in `web_search:gemini_native`；仅谷歌官方 host/model 可用；原生 `x-goog-api-key`，Google StreamGeneration/SSE 内容与引用映射；复用 `＋图片` | 旧 GPT/DeepSeek/chat/voice 字节和端点仍能工作，不新开发网页搜索/图片识别 |
| G2 集成 CI、安全负向与原发布器校验 | 25% | 1/1 | 现有 Chrome UI/20回合 WebChat/Audio/网关 CI；Gemini 请求/引用/图片/非法端点及一键发布回退测试 | 所有 CI 真实绿色，源安全门禁未降低，官方原生 API 不使用第三方代理密钥 |
| G3 与 PR #53 一次性发布验收 | 10% | 1/1 | G2+真实 VPS 私人模型 official Google 直连且真实 Google Search/图片请求通过；修正一键发布器固定 Git SHA+Blob 后单次上线 | 已验收现有文字/语音不回归，真实来源可点、图片生效、授权访问、回滚实测；不达标停止，不声称上线 |

合并 PR #53 的新增发布器还需将其 `COMMIT/NEW` 字节哈希更新为 PR #54 的合并后不可变提交；**不能从开发分支运行未经固定的发布器**。任何用户的私人 API key 均不能离开 VPS 或传入 GitHub。官方模型名称根据已有私人配置核对，第三方 OpenAI 兼容网关不保证 `google_search`，不能自动启用。

**PR 控制**：本次是原阶段的供应商兼容补充，集中一个 PR，不拆分；此前 P0 及 P1/P2 无重复工作。出现 CI 失败原 PR 修复。没有官方成熟方案时停止自研并陈述缺口。

## 2026-11-29 P3 发布收尾：修复 CSP 及可验证的单次部署

原 G0-G3 路线不新增阶段：G0 20%、G1 45%、G2 25%、G3 10%。PR #53、#54 已合并，不能继续在已合并 PR 上修改；本次仅用 **一个范围受限的 P3 修复 PR**，不重复 Google / GPT / DeepSeek 的原有模型对接。

- **G0：** W3C CSP3 证实 srcdoc、blob、data 文档会继承嵌入页面 CSP；原 iframe 的 Google 官方内联 Search Suggestions CSS 被主界面 `style-src 'self'` 阻断。Google 官方要求显示搜索建议。成熟修复是浏览器标准 iframe sandbox + 单独的子页面 CSP，而不是把主页面改为 `unsafe-inline`。
- **G1：** 新增一个极小静态子页面 `/webui/grounding-frame.html`，页面本身使用独立、精确哈希许可的接收脚本和仅在子页面允许的内联 CSS；`sandbox` 不含 `allow-same-origin`，官方建议内容只在子页面中显示。父页面没有在自己的 DOM 注入 Google HTML，`WebAuth` 登录代码、WebVoice、A03/A04、Cloudflare 均不修改。
- **G2：** Chrome 浏览器 CI 在与生产相同的 CSP Header 下检查原有 375/430/768/1280 尺寸、WebChat SSE、图片、用户认证、Google CSS 实际生效、提供商恶意脚本不得污染顶层页面。新文件纳入不可变 SHA 校验和原有 release / rollback 模拟 CI。
- **G3：** 生产仅使用原 `webchat_official_release.py` 的可逆单次发行流程。只允许原先完整字节的稳定版安装；必须先有真实可用的官方模型 API Key、一次新闻搜索与识图 canary 成功；备份私有模型文件，原位更新 Docker bind mount，单独重启 WebAuth，HTTP 读回 CSS/JS/子页、检查容器身份。失败回退原文件并删除新增静态子页，不修改 A03/A04/CF/WebVoice。
- **执行门禁：** ChatGPT 当前仅连接 GitHub、无 VPS SSH/终端连接；不能把仓库合并或 CI 测试伪称 VPS 已上线。没有官方直连可用模型时停止、保留线上稳定版，禁止绕过安全门禁。
- **验收区分：** 官方文档核实 ≠ GitHub CI ≠ 真实模型工具 + 图片验收 ≠ VPS HTTP/容器验收 ≠ iPhone Safari 最终体验。任何失败保留现有 UI v3。

参考：https://www.w3.org/TR/CSP3/ ，https://aistudio.google.com/docs/google-search ，https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy/frame-src 。

## 生产 G3 修复：已验证的现有 broker 与真实回滚

线上第一次尝试返回 `WEBCHAT_RELEASE_BLOCKED:Blocked:RELEASE_SAFETY_GATE_FAILED`；只读诊断进一步确认原稳定版 `index.html`、`app.css`、`app.js` 3 个文件准确匹配原始 SHA，而 `tools/ai/webui_text.py` 是不同版本。该脚本在发布前退出，尚未执行升级和重启。新增 Grounding 页面不存在是预期状态，不应作为独立故障进行试错。

本修复保留原 `G0 20%/G1 45%/G2 25%/G3 10%` 路线，只追加一次 G3 兼容性修复 PR：

- 接受 GitHub 历史中 **精确已审查** 的 P1、P2、PR #53、PR #54 版本 SHA，且必须同时满足静态 UI v3 全部原始 SHA；
- 其他版本只有在 Python 完整 `ast.dump(...,include_attributes=False)` 与通过 Git Blob 校验的原始 broker 一致时才可视作仅注释/格式本地变动。用标准库解析 AST，不执行待检查代码；拒绝任何源码语义改动、未知导入、额外函数或模块常量；
- 仍未知或不一致时输出 `UNREVIEWED_BROKER_SOURCE_BLOB:<git-blob-sha>`，不涉及 API key、设备身份、个人数据。保持生产不变，必须审计实际改动后才可放行；
- 生产成功时预先备份原始完整字节并保护其他容器不变；发生 HTTP/认证失败时恢复 **真实 VPS 的原始 broker**，不再用仓库旧版 SHA 覆盖现场修复。
- Gemini、OpenAI、DeepSeek 的实际官方密钥和网页能力仍须通过原真机前 `live_canary` 安全门禁；没有真实服务验收时不能宣称 100% 或正式上线。

该修复仅触及既有发布脚本、发布 CI 和交接文档，不修改 WebChat 前端、后端服务源代码或 WebVoice/A03/A04。

## 2026-11-29 生产收口：只执行一次的 Git 三方合并

用户生产第二次预检依然发现 `UNREVIEWED_BROKER_SOURCE_BLOB:79926dd0967`（只显示用户提供的前缀，未取得 VPS 文件内容）。停用多轮 VPS 手工诊断，不再要求用户上传私有源码/API Key。一次性发布器自动在 VPS **本地** 使用 Git 官方 `git merge-file -p` 三方合并，而不是以字符串补丁覆写未知源码：`current=当前线上真实 broker`、`base=GitHub 中精确 SHA 已审查版本`、`other=PR#56 官方功能 broker`。

安全准则：

- 先验完整 UI v3 静态文件哈希、WebAuth 认证、Docker 只读挂载、其他容器身份；所有下载的原始基线与发布资产经过 SHA Git blob 验证。
- 在 root-only 0700 私有临时目录中执行 Git 三方合并，`git merge-file -p` 标准输出仅留在内存；冲突/错误立即停止，不应用 `--ours`、`--theirs`、`--union`。
- 只选与当前 broker 相似度大于 80%、无冲突且可编译的候选，优先最接近的精确审查祖先；禁止合并后的任何官方认证、页面 CSP、模型能力、工具请求、回调处理、HTTP/SSE 安全函数发生 AST 偏差；所有模块导入、全局赋值和顶层可执行语句与官方输出的 AST 完全一致，拒绝新增危险的顶层副作用。
- 本地仅新增、无装饰器与默认值的独立辅助函数才可自动保留；其它未核对的生产功能改动如果不能安全无冲突地保留，必须在修改前安全停止。不可把“Git 无冲突”等同于业务已验证。
- 自动验证官方 Gemini/OpenAI/DeepSeek 的真实搜索+图片能力；任一通过才写入可用能力标记。之后先完整备份线上真实 broker 与私有模型文件，再原子发布并只重启一次现有 WebAuth；网关/语音/A03/A04/Cloudflare/ESP32 一律不触碰。
- HTTP/CSP/容器身份和静态文件验证失败时恢复 **原始线上真实 broker**、原始模型文件、原始前端及移除新增 frame；不允许丢失现场改动。
- GitHub CI 覆盖三方合并后的本地辅助函数保留、认证函数更改禁止、恶意顶层赋值禁止、HTTP失败后严格回滚。生产仍须用户唯一一次执行，因本会话没有 VPS 终端连接；若无法无损合并就永久保留稳定环境，不再引导反复盲试。

Git 官方成熟方案：https://git-scm.com/docs/git-merge-file ，本次没有自研三方合并算法，也没有改写现有 WebChat/语音实现。

## G3 后端原有行为保护与真实发布门禁（2026-11-29）

在连续三次只读安全停止后，确认不能通过无限添加 Git 合并算法保证生产可用。当前无法连接 VPS，也没有读取 `79926dd0967…` 开头的真实后端内容或私有模型目录；仍禁止生产部署。

本次 G3 源码侧最小修复（一个 PR）：

1. 对齐已经验证过的 VPS 普通文字 API 行为：固定 `User-Agent: S3-Voice-WebUI/1.0`，正常问答恢复既有 **90 秒**上游请求超时；官方联网搜索单独 120 秒。不修改兼容 `/v1/chat/completions` 请求体、已有 20 回合 SSE、WebAuth 权限和语音。
2. 仅重用 DeepSeek 官方 `deepseek_web_search`/ `deepseek_read_url`、OpenAI 官方 Responses `web_search`、Google 原生 `generateContent` + `google_search`；**不推断第三方兼容路由具备这些专有工具**。仅当私有目录已含合法的直连供应商配置且真实官方 canary 通过时启用搜索/vision。若没有，安全停止，不自动替换用户原模型配置。
3. 在原只读预检与发布器加入不泄露 key 的阶段标识（已验证资产下载 / 本地代码兼容 / 官方直连模型检查 / 真实 canary），避免下次出现只有 `Blocked` 但看不出是哪一步。不再要求用户反复手动测试。
4. 保持生产原文件字节备份、Caddy/Cloudflare/A03/A04/WebVoice 不变；自动代码合并仍需无冲突 + 严格安全检查。该过程只能证明源代码兼容性，**不能替代缺失的真实现场源码审计和供应商认证**。

参考官方文档：
- https://api-docs.deepseek.com/guides/web_tools/
- https://api-docs.deepseek.com/guides/vision/
- https://platform.openai.com/docs/guides/tools-web-search
- https://ai.google.dev/gemini-api/docs/google-search

**CI 判定：** 本 PR 需原 WebChat Mock SSE、User-Agent/90 秒回归、官方工具映射、发布器可逆模拟测试全部通过方可合并。真实 VPS G3 仍为 0%，项目 90%。未经环境可证实不允许发布成功声明。

### 已配置的私人兼容网关：仅作为官方工具候选（修订 G3 发布计划）

原始配置中的 `https://ai.vpsnat.com/v1` 是现有已信任的模型 API 网关，因此可以复用用户**已有的私有目录条目**进行只读发布前能力测试，无须复制密钥到新文件或 GitHub。严格限制 HTTPS 主机与 `/v1` 路径（子域名或其他路径不得匹配）。GPT 型号尝试标准 Responses `web_search`，DeepSeek Flash 型号尝试官方 Chat Completions 托管搜索，**只有真实返回文本、来源引用、供应商工具调用证据且成功处理图片，才在原模型条目中持久化能力标志**。否则保留全部原始配置并在修改容器前停止。没有提供任何理由认为代理必然支持这些工具，更不能使用该通道伪装 Gemini 原生 Google Grounding；Gemini 必须另有官方原生 API 地址和密钥。

这不是为第三方重新开发搜索功能，只是对已经配置的同一个 HTTP API 主机使用对应供应商的成熟原生协议，验证实际是否透传；不通过则完全不升级。

## G3 一次运行自动验收门禁（2026-11-29）

对应需求：“一次性验收好”，不再让使用者逐条诊断、反复改容器。此次 **1 PR** 只更新既有受保护发布脚本及 mock 测试。权重沿用 G0 20%（已完成）/ G1 45%（已完成）/ G2 25%（源码 CI）/ G3 10%（生产验收尚待）。

**实际生产验收标准**（不等于 GitHub CI）：

1. 原始 WebUI 静态 SHA、私有模型目录权限、WebAuth 只读挂载、Caddy/A03/A04/voice 容器状态检查通过。
2. 未审查本地 broker 只允许使用精确 SHA 的官方 Git 三方合并且不得改动安全关键函数；任何冲突或不明源码语义都停在修改前，保存原稳定服务。
3. 真实私有模型 API 上游搜索＋图像＋HTTPS 来源引用 canary 通过后才生成能力配置；未通过不升级、不备份、不重启。
4. 生成受控备份并且只允许 WebAuth 容器重启；发布全文件+子 iframe CSP 后通过内部 HTTP SHA、头部与其他容器身份检查。
5. **新增生产真链路**：在原本已运行的 WebAuth 容器内通过已有 `S3_WEBUI_OWNER_SECRET` + `S3_WEBUI_ORIGIN` 建立一次真实 owner 登录（不传给 GitHub/终端）、读取已登录模型能力、POST 图片+联网请求到 `/webui/api/chat`，检查真实 SSE 回复包含文本、HTTPS 来源、结束标记，以及对未在问题中透露颜色的 64×64 纯蓝 PNG 的颜色识别；最后登出临时会话。提前拒绝未登录读取模型列表。**不能用 mock 结果冒充真实模型验收**。
6. 任一产线验收失败执行旧版精确字节恢复并重启回原始状态；只有全部通过后才输出 `WEBCHAT_G3_AUTOMATED_ACCEPTANCE_PASS`。
7. 该流程自动证明服务端 owner 鉴权与模型调用，可由浏览器持续使用；不能代替真实 iPhone Safari / Cloudflare Access 的客户端主观视觉与语音听觉测试，不能仅据该结果声称实机 Safari 已验收。

**注意**：本会话并无 VPS SSH/Cloudflare Access 控制连接，CI 与测试仅能验证控制逻辑；即便脚本已经合并，未在 VPS 上执行前仍维持 G3 0%/项目 90%。安全门禁会输出函数和行号的非秘密错误代码，不再只给 `Blocked`。只有经用户授权的实际 VPS 执行才能进一步确认。
