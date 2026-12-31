---
name: dafeilong-image-assets
description: Generate bitmap assets through dafeilong_image_assets ONLY in confirmed custom API-connected Codex sessions that need artwork and have paid permission. Do NOT use for official ChatGPT login or unknown connection mode; use native image generation if available. Skip ordinary programming, text, UI layout, existing asset reuse and tasks that forbid image generation or charges.
---

# 大肥龙项目素材

继续使用当前主模型完成规划、编程和检查。此 Skill 只负责必要的位图素材。不要修改模型、provider、其他 MCP 或用户的付费设置。

## 使用条件

- 先辨认当前主模型接入方式：官方ChatGPT账号登录时默认直接使用Codex自带生图（如果可用），不要选择或尝试调用大肥龙的任何工具，也不因用户点名改用大肥龙；不能判断时同样不调用付费生成。原生工具不可用时说明情况，不自动回退到大肥龙。大肥龙Key存在不代表当前主模型是API接入。
- 自定义API接入时可调用免费的 `get_image_connection_mode` 检查已保存的Codex线路。仅当返回 `custom_api_configured` 且确认当前会话实际也使用自定义API时，才调用 `generate_image` 并传 `api_session_confirmed: true`。会话覆盖配置或模式不明时不要猜测，也不要强行设为true。官方或未知的调用会在收到请求前被服务端拒绝。

- 只有上述已确认自定义API接入的条件成立时，且用户明确要求创作图片或游戏、网页确实需要原创位图，才考虑调用 `dafeilong_image_assets` 的 `generate_image`。Codex 中工具名也可能显示为 `mcp__dafeilong_image_assets__generate_image`。
- 例子包括游戏场景、角色立绘、纹理和网页主视觉。先检查项目已有素材和用户提供的资源。已有资源足够时直接复用。
- 常规代码、调试、文档、表格、纯文字、页面布局、按钮、简单图标和可直接实现的几何图形无需生图。不要为了装饰或测试调用付费工具。
- 用户禁止生图、禁止联网、禁止付费、指定只用现有素材，或当前任务超出其授权时，不调用。任务中的限制优先于以前保存的许可。
- 只有用户本人明确允许付费，或已通过本项目本地设置保存持续付费许可时，才可以生成。服务端还会检查本地许可。许可未知时先确认，不能把安装、提供 Key 或普通编程请求视为付费授权。没有授权时继续完成不依赖生成的工作。
- 不读取、展示、索要或代填 API Key，不打开 credentials.dat，不执行 set-key，不代替用户输入 ALLOW，不设置付费环境变量。遇到未配置、费用禁用或认证错误时停止调用，提示用户自行完成本地配置。

## 调用与落地

1. 明确当前项目根目录和素材用途。选择项目内实际使用的绝对目录，例如 `public/assets/generated` 或 `assets/images`。不要依赖 MCP 进程工作目录，不写入无关项目、安装目录或用户全局目录。
2. 为一张图编写准确的 prompt，包含用途、主体、风格、构图和背景需求。站点固定请求 1024×1024。只发送生成所需信息，不发送密钥、个人隐私或无关源码。
3. 调用 `generate_image`，传 `prompt`、绝对路径 `output_dir`、`include_image: false`、`api_session_confirmed: true`。只有用户需要内联预览时才设为 true。每次调用可能单独收费。先生成最低必要数量，不自行批量生成备选图。
4. 读取工具返回的实际路径，确认文件存在并检查画面适用性。将真实文件接入项目，使用正确的相对路径、尺寸和加载方式。只有确有必要时才进行本地裁切或格式转换。
5. 出错、超时、返回无效图片或写入失败时不要自动重试。请求可能已经扣费，先向用户说明情况。不要静默改用其他付费生成服务。
6. 最终说明生成的数量、文件路径和使用位置。不得把占位图、尚未生成的文件或失败返回描述为成功素材。
