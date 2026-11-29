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
