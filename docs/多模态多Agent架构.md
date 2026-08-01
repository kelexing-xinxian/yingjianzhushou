# 多模态多 Agent 架构

## 目标

默认问答入口为 `MultiAgentOfficeBookAgent`。清晰知识问答由 7 个逻辑 Agent 协作完成；闲聊、版本澄清等旧流程继续使用 `OfficeBookAgent`，保证现有会话行为兼容。

## Agent 与状态

1. Supervisor Agent：任务图、事件、超时和最终组装。
2. Perception Agent：文本意图、图片 OCR、Qwen-VL 视觉理解和输出模态。
3. Retrieval Agent：BGE 文本检索、CLIP 图文检索和用户图片相似检索。
4. Evidence Agent：证据充分性、百度补证、来源与最终一致性审计。
5. Answer Agent：DeepSeek 证据约束生成与 Reflection。
6. Visual Agent：知识库配图、Z-Image-Turbo 示意图和证据数值图表。
7. Media Agent：Qwen3-TTS 和证据锁定的 OpenMAIC 视频任务。

Agent 之间只交换 `RequestContext`、`EvidenceItem`、`Artifact` 等类型化对象。图片生成结果属于“示意图”，不得作为事实证据；图表只使用证据中可定位的数值。

## 请求协议

1. `POST /api/chat/uploads` 上传最多 4 张 PNG/JPEG/WebP，返回不透明 `attachment_id`。
2. `POST /api/chat/stream` 传入 `query`、`attachments` 和 `output_modes`。
3. SSE 增加 `agent_status` 与 `artifact` 事件，最终响应增加 `artifacts`、`warnings`、`multimodal` 和 `quality_review`。
4. `GET /api/media/jobs/{job_id}` 查询 OpenMAIC 任务；完成后返回 `output_url`。

服务端按 `attachment_id` 重新解析文件，客户端提交的本地路径永远不会被信任。

## OpenMAIC 边界

OpenMAIC 是视频生成主引擎，但不是事实来源。Media Agent 生成 `openmaic_spec.json`，其中包含审核后的脚本、证据、配图、播音文件和以下硬约束：

- `evidence_locked=true`
- 不允许增加证据之外的参数或产品能力
- 视频脚本必须与已审核文本一致
- 图片保留来源，AI 图片标记为示意图

支持两种部署方式：

- `OPENMAIC_API_BASE`：调用独立 OpenMAIC 服务的 `/jobs` 接口。
- `OPENMAIC_COMMAND`：调用固定 commit 的本地 checkout，命令可使用 `{spec}` 和 `{output}` 占位符。

OpenMAIC 未配置或执行失败时，文字问答、图片和音频仍正常返回，视频卡片展示明确失败原因。

## 运行与验收

```powershell
python -m unittest discover -s tests -v
python -m web.server
```

验收至少覆盖：纯文本问答、图片+文本问答、知识库配图、无数值时拒绝生成图表、TTS 未配置降级、OpenMAIC 未配置降级、伪造附件路径拦截和视频任务状态查询。
