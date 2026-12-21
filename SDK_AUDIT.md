# OntBreeding v2.1 — Harness 宿主 SDK/服务审计（真实接口，非臆造）

目标：插件把用户问题提交给"当前用户的 Agent + 模型 + 会话"执行、订阅输出、取消。
全部接口经 `cordis_inspect` 读取真实签名后使用；插件不持有模型、不调用模型 API、不静默选 agent。

## 采用的宿主服务
- `sessionController`（= `ctx.remote.session`，硬依赖注入 `inject:['sessionController']`）
  - `create(request)` → `{sessionId}`：新建一个宿主会话（用用户默认模型/预设）。
  - `resolveAgent(sessionId)` → `{agent}` | `{error}`：确认该会话的 Agent 可用（不取 list[0]）。
  - `prompt(request, signal)`，`@Remote('prompt')`：
    `request = { requestId, sessionId, mode:'queue'|'steer', content:[{type:'text', text}], clientTimeZone? }` → `{accepted:true}`。
    （`signal` 必须传入，内部会 `signal.throwIfAborted()`。）
  - `follow(request, signal)`，`@Remote({mode:'stream'})` → `AsyncIterable<SessionFollowFrame>`：
    `request = { address:{kind:'session', sessionId}, assistantStream:true }`；
    frame ∈ `{type:'snapshot'}` | `{type:'event', event:{type,seq,time,data}}` | `{type:'assistant-stream', frame:{type:'start'|'chunk'|'end', chunk?}}`。
    - 文本增量：`assistant-stream.chunk.type === 'text-delta'`（`chunk.text`）。
    - 工具：`event.type==='tool/call'`（`data.name/arguments`）、`'tool/result'`（`data.error`）。
    - 结束：`event.type==='turn/end'`（`data.turn`）。
  - `cancel(request)`：`request={sessionId}` → `{accepted:true}`（客户端断开时调用）。

## 插件如何落实（`index.js` /research）
1. 未传 `sessionId` 时 `sessionController.create({})` 建会话 → 首个 SSE 事件回传 `sessionId`（追问复用同一会话）。
2. 先启动 `follow({address,assistantStream:true}, ac.signal)` 消费者，再 `prompt({...content:[{type:'text',text:研究指令}]}, ac.signal)`。
3. 把 frame 映射为 SSE：`status / session / tool / tool_result / delta / done / error`；`turn/end` 发 `done` 并结束。
4. `res.on('close')` 且未 `done` → `cancel({sessionId})` 取消。超时上限 600s（复杂多工具轮次用）。

## 纪律
- 不复制模型、不用插件自有 token、不做第二 Agent 循环；推理全由宿主 Agent Controller 完成。
- 未绑定会话时不静默选第一个 agent：`pickAgent` 只在明确传入 `sessionId` 时用 `agents.get(sessionId)`/`currentInitiator()`。
- 前端只渲染 `delta/done` 与 `tool` chips，不展示拆解/核心槽/门控。

## 工具注册（同一能力，双调用者）
`ctx.tools.register(ToolDefinition)` 注册 6 个 `ont_find_*`/`ont_get_*` 工具（全局，前端 `/q` 与宿主 Agent 共用同一 Python 查询引擎）。ToolDefinition=`{name,description,parameters,output,execute}`。
