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
