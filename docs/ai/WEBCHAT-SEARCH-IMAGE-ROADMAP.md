# GDGS WebChat 网络搜索 + 图片输入：成熟接口复用计划（2026-11-29）

**基线**：已线上成功验收的 UI v3：`release/s3-voice-ui-v3-20261128`，PR #52 已合并。**不修改生产 VPS、VoiceCore、Cloudflare、WebGateway、WebAuth 的设备通道或 4B 固件。**

## 用户本期需求（锁定）
1. 模型能查询**实时新闻**。优先调用模型供应商已经提供的官方**服务端联网搜索工具**，不得自研搜索引擎/网页爬虫。仅对**经私人模型目录显式声明有工具能力**的模型启用联网；未知第三方代理网关绝不自动声称支持。
2. 聊天输入区提供「添加图片」按钮，能选择照片/截图，看到本地预览、移除并随文字发送给**已验证支持图片输入的模型**。采用官方 Chat Completions `image_url` 数据 URL 或 Responses `input_image` 内容块，不自研视觉推理/上传存储服务。

## 已核对成熟方案及证据
- DeepSeek 官网：`https://api-docs.deepseek.com/guides/web_tools/`，2026-11-13 `deepseek-flash` 在 Chat Completions `tools:[{type:'deepseek_web_search'}]` 通过官方服务端搜索；如果开启思考模式搜索更慢/成本不一，由服务端决定是否搜索。官方文档 `https://api-docs.deepseek.com/guides/vision/` 确认 `image_url` Data URL 多模态，支持 JPEG/PNG/GIF/WebP。
- OpenAI 官网：`https://developers.openai.com/api/docs/guides/tools-web-search.md`：Responses `tools:[{type:'web_search'}]` 是当前官方推荐路径；`https://developers.openai.com/api/docs/guides/images-vision.md`：Chat Completions 和 Responses 都支持输入图片。OpenAI 的搜索工具独立计费。
- 本仓库现状：`tools/ai/webui_text.py` 当前仅代理 `/chat/completions` 文本 SSE，不传工具也只接受文本；`webui/app.js` 无附件 UI；现有 model catalog 仅 `id,label,model,base_url,api_key`。保留全部其余稳定功能。

## 全阶段路线（100权重点，单一集中 PR，GDGS 轻量功能例外）
| 阶段 | 阶段权重 | PR 数 | 交付及依赖 | 验收 |
|---|---:|---:|---|---|
| P0 官方/开源调研与基线 | 15% | 0（纳入本期单 PR） | 已有稳定版、provider API 官方源码/文档、许可、网关及成本路径核查 | 明确后端接口与限制；保留完整旧版供回退 |
| P1 两种能力的最小适配 | 45% | 1（**集中一个 PR**） | P0 通过；在现有 WebChat 最小扩展 `web_search` 模型配置/选择开关和 Safari 本地图像选择，官方服务端搜索/视觉接口不重写 | 原有普通 GPT/DeepSeek 文本请求完全兼容；搜索仅显式 opt-in；图片字节上限/格式/owner auth 正确；UI 保留旧控件 |
| P2 自动 CI 与安全隔离验收 | 25% | 0（在原 PR 内修） | P1；官方格式模拟、正反例、未授权、模型不支持、图片超限、SSE 出错、Safari 模拟浏览器布局 | GitHub P1 文本/安全、UI 回归、音频保持、特性测试全绿；不能把模拟声称为真实新闻 |
| P3 稳定版发布及验收 | 15% | 0（原 PR 合并，VPS 只读预检及单次可逆更新） | P2；私人模型配置真实 endpoint 能力、计费确认、备份、源字节校验、Safari 真实图片/新闻验证 | 使用者真实联网新闻附来源、真实图片识别，生产文本/登录/语音不回归；可一键回退 |

GDGS 原则上各阶段 2–3 PR；本期只有两个紧密耦合、同一个 WebChat SSE 的小功能，**为避免此前 PR 碎片化，本期经轻量例外集中在一个 PR**，CI 失败原 PR 修复，0 个旁支修复 PR。所有进度按上表验收证据计，而不是仅按代码行数。

## 实施边界
- **不自研**：网络爬虫、搜索索引、第三方搜索引擎、视觉识别、图片数据库、内容审核模型、WebVoice 编解码器。
- **允许的最小接线**：现有 Chat Completions/Responses SSE 内容字段映射；私人模型 catalog 增加 `web_search` 枚举与 `vision` Boolean；浏览器内建 `input[type=file]`、FileReader/Canvas 生成兼容 data URL 并显示本地图片预览；仅一个当轮图片，最大压缩后 2MiB，禁止外部图片 URL 防 SSRF，服务器不持久化图片内容。
- **模型能力必须显式配置**：无标记的旧 catalog 完全维持文字聊天；`web_search: "deepseek"` 仅用于支持 DeepSeek Web Tools 的 Chat Completions；`web_search: "openai_responses"` 仅用于 OpenAI Responses 支持的模型；`vision: true` 仅用于已经确定支持图像输入的模型。若第三方网关不支持工具，禁用标记，不增加自研代理。
- **成本**：GPT Web Search 有搜索调用费用；无显式打开「联网」开关不发工具；图片走模型视觉 token 计费。查询不成功要明确错误，不伪造实时消息和引用。
- **安全**：每轮最大请求限制、白名单 MIME+图片魔数+base64、Owner/Origin 校验保留、私密 API key 不到浏览器、跨站图片 URL 禁止、敏感信息不写日志。服务端只回传文本及已验证的可公开来源（需按官方格式），不能以 HTML 插入内容。
- **发布和回退**：现有 4B/语音、Cloudflare、Caddy 和文本服务稳定字节备份；新功能应作为可逆的 UI+Chat Broker 变更，不允许直接在线写私人 API key；CI PASS 不等于 VPS/真实 Safari PASS。


## 配置使用说明：私人模型目录 opt-in（不得提交 API Key）

现有模型条目可增加两种字段；默认省略时原有纯文字链路完全不变。

- DeepSeek V4.1 Flash 官方服务端联网：新增 web_search: "deepseek"，且必须先确认模型为 deepseek-flash、官方联网工具可用。服务端执行搜索和网页抓取，不使用自写爬虫。
- OpenAI 官方联网：新增 web_search: "openai_responses"，只能用于实际支持 Responses API 的模型与网关；OpenAI 官方工具调用可能收费。
- 图片理解：新增 vision: true，仅适用于真实支持图片输入的模型。点击图片按钮后使用浏览器原生选择器和 Canvas 转成不超过 2MiB 的 JPEG 数据 URL，使用供应商官方输入字段传输。
- 例如已配置的 DeepSeek 模型可在原条目结尾补充 ", \"web_search\": \"deepseek\", \"vision\": true"；**不能把第三方通用兼容网关自动当成支持这些工具的官方 API。**
- 原先的 API Key、owner 密码、ModelAPI 配置不上传 GitHub，也不暴露给浏览器。模型列表只返回 web_search 和 vision 的布尔标志。
- 对未配置能力的模型，网页仍显示「联网」「＋ 图片」按钮，但置灰并说明原因；已配置能力的模型默认点亮「联网」，用户可关闭以节省搜索调用费用。
- 近期新闻验收必须检查真实服务端搜索及来源链接；仅看到模型回答“我搜索了”不算联网验收。
- 现有私人模型目录如果由 WebAuth 在启动时加载，更新目录可能需要受控重启 WebAuth；在真实 VPS 隔离验收前不得擅自重启任何运行中服务。

## 成本、验收、回退

OpenAI 官方 Web Search 独立计费、视觉输入消耗模型 Token；DeepSeek Web Tools 截至 2026-11-29 官方说明工具本身不另计费用但模型 Token 计费。仅用 GitHub Mock 测试时不会调用真实模型。
先验证官方工具模拟格式与 Safari/Chrome 浏览器，再在隔离环境尝试真实 provider endpoint 和模型 Key，再根据已验证的稳定版源文件/服务配置执行原子备份、部署/回退。任何失败停止、不降安全门禁。

## P3：经审查的一键实机发布（仅需一次执行）

- 发布脚本：`tools/ai/webchat_official_release.py`。复用既有、已通过验证的 `webui_v3_publish.py` 的只读基线、私有备份、HTML/CSS/JS 原子写入、HTTP 哈希读回及回滚函数，仅补充新 WebChat 文件、模型目录及 WebAuth 受控重载所必需的接线。
- 新增 CI：`.github/workflows/ai-webchat-release.yml` 和 `tests/ai/test_webchat_official_release.py`。模拟原版→候选部署、只重启 Auth、未知线上源码/不支持的 API/真实工具门禁失败不动生产、已更新幂等、HTTP 失败恢复完整原字节并二次重启 Auth。
- 发布前置：当前 VPS 必须仍是已验收的 UI v3 **精确 Git Blob 哈希**，WebAuth 与网关/A03/A04 运行中且容器身份不变，且私人 `/opt/s3-voice-webui/private/models.json` 是 0600 普通文件，并以只读文件方式绑定到 Auth 容器的 `/run/secrets/s3-webui-models.json`。不满足立即退出，无文件修改。
- **必须实测官方提供商**：从现有私人模型目录筛选直连 `api.deepseek.com` + `deepseek-flash`，或者直连 `api.openai.com` + 支持的 GPT 视觉模型。**不把用户的 `ai.vpsnat.com` 或任意第三方兼容网关误判为支持官方联网工具。** 自动发出每个符合条件模型一次很小的真实新闻搜索＋图片请求，需要已有 API Key、可用余额、可达网络，可能产生少量 API 费用。需同时收到来自供应商 SSE 的**搜索工具活动、搜索引用元数据及文本内容**才算验收通过；不能通过则 STOP，不触碰线上。
- 通过后仅对确实实测通过的私人模型条目添加 `web_search`/ `vision` 能力字段；其他模型维持原样。自动在现有私有 backups 目录备份原 HTML/CSS/JS、原 `webui_text.py` 及私人 `models.json`（0600），不向 GitHub/控制台输出密钥和用户内容。
- 私人目录被 Docker 以**文件 bind mount** 挂载，不能简单原子重命名文件，否则 Docker 仍映射旧 inode。脚本严格校验挂载路径后对私人模型文件原 inode 就地更新，随后**只重启一次 `s3-voice-webui-auth`**。原网关、A03/A04、Cloudflare、WebVoice 不重启；旧登录 session 可能需要重新登录，这是计划内影响。
- 新版 HTTP 读回及保护哈希校验通过才输出 `WEBCHAT_OFFICIAL_RELEASE_SUCCESS`。如任一步失败，恢复所有旧字节/密钥，并尝试仅再重启 Auth 验证回退。不会触碰物理 4B 或任何其他 Compose 项目。
- 这份发布流程无法从当前 ChatGPT 会话直接连接用户 VPS；正式执行需要用户在 VPS root 终端复制**一次**经过 GitHub 固定提交与 Git Blob SHA1 校验的启动命令。无私有官方 API Key、网关不兼容或机器环境不符合安全门禁，则脚本给出 `WEBCHAT_RELEASE_BLOCKED` 而非强行上线。这是按 GDGS 不牺牲已有稳定服务的要求。
- 验收层级：源码审查 → GitHub CI 模拟 → 真实官方 API 工具 + Vision 验证 → VPS HTTP/容器身份回读 → 最后 iPhone Safari 页面实际可见。**上游 API 验证/自动回滚通过不等于 Safari 手势实测完成**。


## 2026-11-29 续期：Gemini 原生 Google Search 与图片支持（PR #53 合并之后）

**事实基线**：#53 已于 2026-11-28 17:26 UTC 合并至集成分支 `release/s3-voice-ui-v3-20261128`，而非默认分支或线上 VPS；原 PR 不可继续提交变更，因此在同一稳定集成分支上使用唯一的紧密范围补充 PR。遵循 GDGS 原方案复用、无重写前端、原 WebVoice/WebAuth/Cloudflare 不变。

| 阶段 | 权重 | 本续期 PR 数 | 前置依赖 | 交付内容与明确验收 |
|---|---:|---:|---|---|
| P0 官方成熟方案核实 | 15% | 0（沿用同一补充 PR） | 已合并 #53 | 确认 Google Interactions API 的 `google_search`、`x-goog-api-key`、`Api-Revision`、`user_input/model_output`、Base64 image 和官方 `url_citation`，不同于 OpenAI `tools` |
| P1 最少接线 | 45% | 1（本补充 PR） | P0 | 模型目录 `gemini_interactions` 仅官方 host opt-in；保留旧聊天 SSE，使用官方非流式 Interactions 结果映射旧 SSE；非 Gemini 文字、搜索、图片和语音原代码逻辑不改 |
| P2 GitHub CI 安全/功能回归 | 25% | 0（原 PR 修复） | P1 | Gemini 官方消息、图片、搜索、引用 mock；不支持模型和第三方网关拒绝；发布器真实官方搜索+图片+来源 canary mock；原有 GPT/DeepSeek、UI、WebVoice、Auth 回归测试全通过 |
| P3 私有服务验收和可逆发布 | 15% | 0（同一补充 PR 发布） | P2 且获真实官方模型支持 | 现有 HTTPS 服务及私有 provider/key 验证；官方 Gemini 搜索搜索工具活动+引用+图片真实 API 可用；独立稳定源码/密钥备份、只重启 WebAuth、原 A03/A04/WebVoice/Cloudflare 保持稳定，iPhone Safari 验收；若任一门禁失败立即阻断，不宣称上线 |

**仍保留原来的 GPT/DeepSeek 普通文字聊天**；Gemini 搜索与视觉必须显式配置，官方 provider canary 过门禁才可激活。Gemini 最新回答由官方 Interactions JSON 汇总，通过现有 WebChat SSE 输出文本和引用；不把非流式接口说成上游实时逐 token 流式。没有用户私有 key/实际 VPS 访问，不把源码和 mock CI 验证当成 P3 通过。此阶段额外补充 1 个 PR，仅因 #53 已合并无法编辑原 PR，除此不新增工作流。
