# 大肥龙生图 MCP

为 Codex 提供本地 stdio 生图 MCP，支持通过 **CC Switch 图形界面添加一个 MCP**，也保留独立安装器、手动配置站点和自动素材 Skill。

**官方 ChatGPT 登录、线路不明、付费未授权或无法验证当前 provider 凭据时，禁止使用本 MCP 付费生图。** 官方会话可使用客户端提供的原生图像工具，其可用性和费用由相应服务决定。

## CC Switch 图形界面安装

> **费用提醒：本页的一键导入配置默认 `DFL_IMAGE_ALLOW_PAID=1`，代表持续允许符合条件的付费生图。只有确认所选 API 账号、价格和授权范围并同意后才导入启用。如仅检查安装或不愿付费，请在启用前将其改为 `0`。切换账号前也应改为 `0`，以免新账号继承该授权。官方登录和未确认线路依然被拒绝。**

### 首次准备

使用已安装的 CC Switch 和 Codex。电脑还需要 Node.js 18 或更高版本及其 npx、Python 3.11 或更高版本及 venv、pip。建议使用 64 位 Python 3.12。Windows 支持 Python Launcher 的 `py -3` 或 `python.exe`，macOS/Linux 支持 `python3` 或 `python`。

缺少这些运行时的用户需要先用各自的图形安装程序或操作系统软件管理器安装，并让 Codex 能通过 PATH 找到它们。CC Switch 负责管理和同步 MCP 注册，运行时由本机提供。无需安装 uvx。Windows 请使用与 Codex 相同的普通用户，避免管理员启动。

### 已有旧版安装时先处理同名注册

- 新用户直接进入下一节。
- 如果当前 `dafeilong_image_assets` 由旧安装器管理，请先正常卸载旧注册，再让 CC Switch 同步。可以直接要求 Codex 在已审查的旧源码目录执行安装器的 `uninstall` 并验证其他配置保持不变，明确要求保留凭据、不要执行 `clear-key`。用户无需自行输入终端命令。该卸载会移除受管理的运行脚本和 Skill，保留凭据、虚拟环境与所有权清单。
- 如果希望继续保留旧安装器管理的 MCP 和自动 Skill，可以直接沿用原有安装方式，无需再添加第二个同名 MCP。
- 如果同名 MCP 已由 CC Switch 管理，请在 GUI 编辑现有条目，或者核实后仅移除该条目再导入。已有同 ID 的导入不会覆盖原条目。不要让 CC Switch 重写仍由安装器标记管理的注册区块，也不要删除其他 MCP 或手动清除安装器标记。

### 添加一个 MCP

1. 在 CC Switch 的 Codex 页面选择你本人信任的自定义 API 账号，确认它已保存为当前 Codex provider。无需为每个账号分别添加 MCP。
2. 打开 MCP 页面，添加本地 stdio MCP，ID 填 `dafeilong_image_assets`，开启 Codex 应用。如果界面提供 JSON 配置输入框，粘贴下方单个服务器对象。也可以直接复制仓库的 `ccswitch-mcp.json`。
3. 当前配置已固定到包含启动器且经过审核的完整 Git 提交 SHA；直接复制即可。不要使用未固定的分支或省略提交标识。
4. 大肥龙原地址可保留空模型。其他站点在 GUI 的 `DFL_IMAGE_MODEL` 填供应商提供的准确图片模型 ID。模板的 `DFL_IMAGE_ALLOW_PAID` 默认字符串 `1`，表示持续付费授权。仅安装验收时请先改为 `0`，确认账号、价格并愿意付费时才使用 `1`。
5. 保存并启用。导入会同步配置。完全退出并重新打开 Codex，首次启动等待公开代码和依赖准备完成。如果客户端没有保留示例的超时字段，请在其支持的超时设置中为首次安装预留足够时间。

```json
{
  "command": "npx",
  "args": [
    "--yes",
    "--ignore-scripts",
    "--no-audit",
    "--no-fund",
    "--no-update-notifier",
    "--loglevel=error",
    "--logs-max=0",
    "--package",
    "https://codeload.github.com/caizhiyuan72/Dafeilong-Image-MCP/tar.gz/0ccf2190fdb7517bdf9c01be31e372171abede02",
    "--",
    "dafeilong-image-mcp"
  ],
  "env": {
    "DFL_IMAGE_SOURCE": "ccswitch",
    "DFL_IMAGE_MODEL": "",
    "DFL_IMAGE_ALLOW_PAID": "1"
  },
  "startup_timeout_sec": 1200,
  "tool_timeout_sec": 240
}
```

使用支持导入链接的 CC Switch 版本时，发布者也可将已固定提交的服务器对象包装为 {"mcpServers":{"dafeilong_image_assets":{...单服务器对象...}}}，按 UTF-8 编码，进行 Base64 编码及 URL 百分号编码，放入 `ccswitch://v1/import?resource=mcp&apps=codex&config=<URLEncodedBase64JSON>`。导入前检查预览中的 ID、应用、命令、参数、提交 SHA 和付费开关。不要在链接或 JSON 内包含 Key。仓库中 [ccswitch-import-link.txt](ccswitch-import-link.txt) 含已生成的一键导入链接（复制到浏览器地址栏打开并确认）；如浏览器不支持自定义协议，使用上面的 GUI JSON 导入方式。

### 离线检查与付费授权

可以直接发给 Codex 下面这段话。

> 请检查 dafeilong_image_assets 的工具列表。仅在已确认自定义 API 会话时调用 get_image_connection_mode，告诉我是否配置就绪和是否开启付费。不要打开配置文件、展示凭据、查询模型或真实生图。

| 检查结果 | 下一步 |
| --- | --- |
| `ccswitch_configured` 和 `paid_disabled` | 已找到符合要求的本地绑定，付费仍关闭 |
| `custom_api_configured` 和 `ccswitch_ready` | 本地条件已满足，生成前仍须确认当前实际会话与已保存线路一致 |
| `ccswitch_blocked` | 检查自定义账号、凭据绑定和图片模型，修正后完整重启 Codex |
| `official_or_unknown` | 停止使用本 MCP 生图，官方会话可使用可用的原生工具 |

公开导入模板默认值为 `1`。导入启用前请确认站点、图片接口、账号权限、价格和数据处理方式。若已改为 `0`，只有用户本人可以在 CC Switch 的 MCP 环境变量中重新改为 `1`。保存同步并完整重启 Codex 后生效。这是持续付费许可，后续符合条件的图片请求可能产生费用。撤销时改回 `0`，立即关闭旧 Codex 进程并重新启动。修改配置不会撤回已经发出的请求。

`--yes` 仅允许 npx 非交互获取指定的公开软件包，不赋予生图付费权限。启动器不会查询图片 API、查询余额、测试生图或调用模型列表。

### 多账号与线路保护

- `DFL_IMAGE_SOURCE=ccswitch` 只使用 `CODEX_HOME/config.toml` 中当前明确选中的自定义 provider，未提供 `CODEX_HOME` 时使用当前用户的 `~/.codex/config.toml`。采用自定义 Codex 目录时，请确保 GUI 启动的 MCP 收到相同的 `CODEX_HOME` 绝对路径。
- 典型受支持配置由 CC Switch 写入 `model_provider = "custom"` 和 `[model_providers.custom]`。该表必须同时具有可信 HTTPS `base_url` 和明确的 `experimental_bearer_token`。使用已有绑定时无需再次输入 Key。若 CC Switch 的“非接管切换时保留官方登录”已开启，第三方线路可能仍标记为 requires_openai_auth=true；本 MCP 为避免官方登录误用而拒绝该状态。需要纯 API 接入时，可在 CC Switch 图形设置中关闭该选项后重新选择第三方账号并重启 Codex（切回官方卡后由 CC Switch 恢复登录）。详见 [CC Switch 官方说明](https://github.com/farion1231/cc-switch/issues/10275)。本项目不会代你修改该设置。
- 程序通过标准 TOML 解析器读取有限大小的 Codex 配置文件，只选择当前 provider 表，不枚举其他账号。不会打开 CC Switch 数据库、`auth.json`、OAuth 存储或手动安装的 `credentials.dat`，不会回退到 `DFL_IMAGE_API_KEY` 或全局 `OPENAI_API_KEY`。
- 此版本保守拒绝仅有 `env_key` 的配置、动态认证、额外认证请求头、未知 provider 字段、要求 OpenAI 登录的配置、已知官方域名、本地代理和无法确认的线路。仅使用旧式 `auth.json` 的用户可以升级 CC Switch，或者继续使用独立手动安装方式。不要把全局登录凭据复制进 MCP 配置。
- 仅允许符合校验的 HTTPS 域名。实际发出授权请求前验证 DNS 返回的全部地址均为允许的公网地址，并连接已检查的地址，保留原域名的 HTTPS 证书校验和 Host。禁止环境代理、重定向及自动重试。离线检查不解析 DNS，因此就绪状态不能证明网络可达。
- MCP 在 Python 服务进程启动时绑定当前 provider、账号名称字段、端点、token、模型和付费设置。后续检查或生成时发现变化，会锁定该进程并拒绝继续使用，即使又切回原账号也需要重启。切换账号、切换线路、修改模型或授权后请完整退出并重启 Codex，再建立对应的新会话。
- 保存的配置不能证明正在运行的会话使用同一账号。启动参数、临时覆盖、客户端内部路由、两次读取之间发生又恢复的变化，以及远端中转站背后的登录方式无法被完全识别。当前会话未确认或与保存线路不一致时，不得设置 `api_session_confirmed=true`。已有请求也无法通过切换账号撤回。
- MCP 的持续授权属于此 MCP 配置。切换到另一账号并重启前应先将付费开关改回 `0`，确认新账号收费和权限后再由本人开启。已开启的 GUI 开关会随新进程继续生效。

### 模型与兼容性

CC Switch 没有为此 MCP 提供动态模型下拉框。请从供应商控制台获得准确模型名，手动填写 `DFL_IMAGE_MODEL`。仅当规范化地址恰好为 `https://ccc.caizhiyuanyuan.top/v1` 时，空值使用 `gpt-image-2.6-1k`。其他站点必须明确填写。根地址会按原有规则补充 `/v1`。

供应商需支持 `POST <Base URL>/images/generations`、Bearer 认证、单张 1024×1024 和 `response_format=b64_json`。只支持聊天生成、异步任务、返回 URL 或其他认证协议的服务无法直接使用。若当前主模型站点不支持该接口，可保留原有的手动安装方式并独立配置另一家生图站。不要自动改用其他账号或付费服务。

### 启动器与缓存

npx 从 codeload.github.com 下载固定 Git 提交的公开 tar.gz 压缩包，避开部分 npm 版本的 GitFetcher 打包错误。启动器直接以参数数组启动 Python，过滤安装子进程环境，使用 Python 隔离模式和固定直接依赖版本，仅从公开 PyPI 安装可用的二进制发行包。不会执行本项目安装器，不会改写系统运行时、CC Switch、provider、正式安装目录或用户 Skill。启动器没有后台更新任务。npx 及 Git 自身的缓存与网络行为由本机客户端管理。

| 平台 | 独立缓存位置 |
| --- | --- |
| Windows | `%USERPROFILE%\AppData\Local\dafeilong-image-mcp-cache` |
| macOS | `~/Library/Caches/dafeilong-image-mcp-cache` |
| Linux | `~/.cache/dafeilong-image-mcp-cache` |

缓存按 Python 身份、平台、启动器、运行代码和依赖文件内容区分。并发首次启动可能分别创建独立环境，只有安装与导入检查成功的环境会被复用。失败环境不会自动删除，也不会作为成功缓存启动。需要清理时先退出 Codex，仅在文件管理器中检查本项目专用缓存目录。启动器的进度和脱敏错误使用 stderr，服务 stdout 保留给 MCP 协议。

首次启动需要 codeload.github.com、npm 相关基础设施和 PyPI 可访问。运行时依赖的直接版本沿用 `requirements.txt`，尚未锁定全部传递依赖哈希。请在可信电脑和可信项目中使用 npx，核实实际运行的 Node、Git、Python 和固定提交。后续升级由用户主动更换经过审核的提交 SHA 完成。

### 使用已有本地 runtime

如果已有独立、可信、包含本版本代码的本地 Python 虚拟环境及 `server.py`，也可以直接在 CC Switch 注册，跳过 npx。把 `command` 设为该虚拟环境 Python 的绝对路径，将 `args` 设为 `-I`、`-B`、`server.py` 的绝对路径三个独立参数。保留示例中的三个环境变量。Windows 的 Python 位于虚拟环境的 `Scripts/python.exe`，macOS/Linux 位于 `bin/python`。

需要复用旧安装器的运行环境时，请先准备独立的公开运行脚本副本并核实其来源。旧安装器正常卸载后会保留虚拟环境，但会移除受管理的 `server.py` 和 `credentials.py`。不要将 GUI 注册指向已被卸载的脚本，也不要把私人凭据复制到公开源码目录。

### 可选的自动素材 Skill

单独添加 MCP 即可发现和调用工具。若希望 Codex 在游戏或网页项目确实需要原创位图时更主动地选择该工具，可在 CC Switch 的 Skills 页面从公开仓库 `https://github.com/caizhiyuan72/Dafeilong-Image-MCP` 导入 `skills/dafeilong-image-assets`，为 Codex 启用。已安装的同名 Skill 可以继续使用，不要重复注册。原有独立安装器仍自动安装 Skill。

使用 CC Switch 方式撤销注册时，在 MCP 页面关闭或移除该条目，完全退出并重启 Codex。Skill 可在 Skills 页面单独管理。该操作不会删除其他工具、站点账号或私人凭据。

## 独立手动安装方式

以下部分适用于需要独立凭据、独立图片站点或保留原安装器工作流的用户。仅使用上述 CC Switch 图形界面方案的用户可以跳过安装器及终端操作。

## 直接发给 Codex 的安装指令

**最简版，一句话复制给 Codex：**

> 请从 https://github.com/caizhiyuan72/Dafeilong-Image-MCP 安装大肥龙生图 MCP，按 README 审查并安装、离线验证，不修改其他配置；完成后告诉我如何在本地安全填写自己支持生图的 API Key。

详细版如下，适合希望明确安全边界的用户：

仓库发布并确认可访问后，将下面整段话复制给 Codex。

```text
请帮我安装 https://github.com/caizhiyuan72/Dafeilong-Image-MCP 。先将仓库克隆到用户目录下独立的新目录，若已有同名目录请先核实来源并保留我的改动。阅读 README.md，审查 install.py、credentials.py、server.py、probe.py、requirements.txt 和 Skill，确认没有读取其他软件密钥、上传凭据、修改主模型或覆盖其他 MCP 的行为。确认安全后，使用 Python 3.11 或更高版本运行仓库的 install.py install，自动安装独立虚拟环境、依赖、MCP 和素材 Skill。Windows 请优先使用可用的原生 Python 和 Codex 桌面 CLI，CLI 不在 PATH 时使用安装器自动查找或指定已核实的 codex.exe。安装后运行 install.py status，检查注册和离线 tools/list。不要读取、索取或设置我的 API Key，不要开启付费授权，不要真实生图，不要修改其他 MCP、主模型、provider 或 CC Switch。最后告诉我安装路径、验证结果、需要我本人在本机终端执行的隐藏输入密钥命令，以及如何重启 Codex。请保留源码目录供升级和卸载使用。
```

该指令需要 Codex 具备读取 GitHub、运行 Python 和写入对应用户配置目录的权限。遇到客户端要求的安装或写入审批时，用户需要按客户端提示决定是否批准。

## 提供的功能

- 独立 MCP 名称 `dafeilong_image_assets`，包含免费的 `get_image_connection_mode` 检查和付费的 `generate_image`。
- 独立 Skill 名称 `dafeilong-image-assets`。明确生图请求以及游戏、网页确实需要位图的开发任务可使用该工具。
- 默认地址为 `https://ccc.caizhiyuanyuan.top/v1`，原模型为 `gpt-image-2.6-1k`。可在 `set-key` 中设置其他站点并按数字选择模型，或手动指定模型 ID。
- 每次请求一张 1024×1024 图片，要求接口返回 `b64_json`。支持识别 PNG、JPEG、WebP 静态图片。
- 默认返回实际保存路径、尺寸和字节数。可显式要求返回内联图片。
- Windows 使用当前用户作用域的 DPAPI 保存本地凭据。macOS/Linux 使用权限受限的私有文件。
- 独立付费许可检查。未配置 Key 或未授权时，工具在发送生图请求前停止。
- 安装和状态检查使用真实的本地 MCP `initialize` 和 `tools/list` 握手，无需 API Key。

本项目没有提供图片编辑、参考图上传、批量生成、余额查询、自动购买额度、主模型切换或后台自动更新功能。

## 环境要求

- Python 3.11 或更高版本，带 `venv` 和 `pip`。建议先使用 64 位 Python 3.12 或 3.13，并确认依赖包提供对应平台的发行文件。
- 已安装支持本地 stdio MCP 和用户 Skill 的 Codex 客户端。
- Git 用于克隆仓库。首次安装需要可访问相应 Python 包源，或准备完整的离线 wheel 目录。
- Windows 原生桌面环境为主要目标。macOS/Linux 使用相同的 Python 安装入口。

安装器不会自动安装系统 Python、操作系统软件包、Codex 或 Git。使用脚本前应先审查仓库内容和依赖来源。

## 手动执行安装

以下命令均在已克隆的仓库根目录执行。不要将仓库克隆到安装器管理的运行目录中。

Windows PowerShell 示例

```powershell
git clone https://github.com/caizhiyuan72/Dafeilong-Image-MCP.git
Set-Location Dafeilong-Image-MCP
py -3 install.py install
py -3 install.py status
```

如果没有 Python Launcher，使用已核实的 `python.exe` 路径或者可用的 `python` 命令。

macOS/Linux 示例

```sh
git clone https://github.com/caizhiyuan72/Dafeilong-Image-MCP.git
cd Dafeilong-Image-MCP
python3 install.py install
python3 install.py status
```

Windows 原生 Codex CLI 不在 PATH 时，安装器会尝试常见安装位置、Windows 当前用户的 `OpenAI.Codex` 应用包位置和 PATH 中的 `codex.exe`。也可以明确指定可用的 CLI 路径。

```powershell
py -3 install.py install --codex "C:\实际安装位置\resources\codex.exe"
```

请使用支持 `codex mcp add` 的 CLI 可执行文件，避免指定仅用于启动图形界面的程序。

找到 CLI 后，安装器在临时隔离的 `CODEX_HOME` 中运行官方 `codex mcp add` 并验证命令与参数。临时调用不会接收本项目的 API Key。验证成功后，安装器将等效的 stdio 配置和超时设置写入用户配置的独立标记区块。

如果没有发现 CLI，安装器可直接使用经过 Python TOML 解析和一致性检查的配置。若发现的 CLI 执行失败，安装会停止。确认当前客户端支持该配置后，可明确指定 `--no-cli` 使用直接注册模式。

```powershell
py -3 install.py install --no-cli
```

使用隔离 CLI 验证的原因是尽量保留用户原有 `config.toml` 的内容、注释和格式。安装器不会对用户实际的配置运行 `codex mcp remove`，也不会调用 CC Switch。

## Windows 权限与旧版迁移

使用与 Codex 相同的 Windows 帐户，在**普通 PowerShell** 中执行 `install`、`set-key` 和 `disable-paid`。这三项操作会写入或替换文件。管理员终端可能创建所有者为 Administrators 的文件，导致普通进程无法读取。管理员终端的 `status` 成功不代表普通进程可用。

若旧版仅在管理员终端能读凭据，请先确认自己有可用的新 Key，且两个终端的 `CODEX_HOME` 相同。在原管理员终端运行 `py -3.12 install.py clear-key` 会删除本地保存的 Key 及授权，不会撤销站点 Key。然后在普通终端中运行 `py -3.12 install.py install`、`py -3.12 install.py set-key` 和 `py -3.12 install.py status`。若安装目录本身也拒绝访问，请停止并联系管理员检查目录所有者。不要给 Everyone 授权，也不要以管理员身份运行 Codex。

## 设置站点、API Key 和图片模型

请本人打开本机交互式终端，进入源码仓库目录，执行以下命令。

Windows

```powershell
py -3 install.py set-key
```

macOS/Linux

```sh
python3 install.py set-key
```

1. 输入 OpenAI-compatible Base URL。直接回车使用原大肥龙地址。输入 `https://relay.example` 会自动补成 `https://relay.example/v1`，输入 `https://relay.example/api/v1` 则保留该路径。填写 API 基础地址，不要附加 `/models` 或 `/images/generations`。
2. 核对终端显示的完整模型查询地址。确认信任该站点后，在隐藏输入提示中粘贴该站点自己的 Key。地址有误时按 Ctrl+C 取消。自定义站点应使用 HTTPS，HTTP 仅允许回环地址，`http://localhost` 会固定到 `127.0.0.1`。地址中禁止账号密码、查询参数、片段、空白、反斜杠和百分号编码。请勿将 Key 放入地址。
3. 程序只用本次输入的 Key 向显示的地址发送一次 `GET /models`，不跟随跳转、不自动重试、不读取其他应用的 Key，也不调用生图接口。查询会将 Key 交给所选站点，请事先核实站点可信度和收费规则。
4. 优先显示名称类似图片模型的候选项。输入当前列表中的数字选定模型，输入 `A` 显示全部有效 ID，输入 `M` 手动填写。没有匹配候选时直接展示全部有效 ID。列表不可用、格式不兼容或没有有效 ID 时进入手动输入。原大肥龙地址下手动输入时可直接回车选用 `gpt-image-2.6-1k`。模型名称仅供筛选，列出模型不能证明其支持生图、当前分组有权限或价格符合预期。
5. 核对所选模型和费用提示。只有输入完整大写 `ALLOW` 才持续授权符合条件的付费生图，其他回答保存配置并关闭付费。重新运行 `set-key` 可更换站点、Key、模型或授权。
6. 运行 `py -3 install.py status` 检查当前生效的凭据来源、站点类型、图片模型和付费状态。该命令只进行本地检查，不展示 Key 或完整站点地址，不查询模型、余额或账号权限。macOS/Linux 使用 `python3 install.py status`。
7. 完全退出并重新启动 Codex 桌面客户端，或重新启动 Codex CLI 会话。新建对话让客户端重新发现 MCP 和 Skill。

### 中转站兼容范围

站点需要接受 Bearer Key 认证和 `POST <Base URL>/images/generations`，支持所选模型以及 `n=1`、`size=1024x1024`、`response_format=b64_json`，并返回一张 `data[0].b64_json` 内联静态图片。仅支持聊天生图、异步任务、外部图片 URL 或专用认证协议的站点无法直接使用。`GET <Base URL>/models` 为可选发现接口，读取 `data[].id`，响应上限为 2 MiB，模型 ID 最长 256 个可打印字符。未提供列表的站点仍可手动配置。

安装、`status` 和模型选择均不进行真实生图测试。只有满足线路检查、当前会话确认和付费许可后，`generate_image` 才会发送图片请求。MCP 调用参数无法指定或覆盖站点、模型、Key 和付费许可。

不要把 Key 发送给聊天助手、写入命令行参数、提交到 Git、手动粘贴到 `config.toml`、放在提示词或截图中。独立安装器没有接收明文 Key 的命令行参数，也不会从 CC Switch、其他应用、浏览器或其他 provider 的配置中导入 Key。CC Switch 模式仅使用该应用已保存的当前 provider 明确绑定，原配置文件的保密性仍由本机账户、文件权限和 CC Switch 管理。

v2 凭据将站点地址、图片模型、Key 和付费许可保存在同一份原子替换的记录中。已有 v1 凭据自动沿用原大肥龙地址、原图片模型和已有授权，读取时无需重新设置。Windows 的本地凭据使用 DPAPI 当前用户作用域加密。macOS/Linux 的本地凭据文件为明文私有文件，安装目录要求当前用户所有且权限为 `0700`，文件权限为 `0600`。同一系统用户运行的其他程序仍可能访问其有权读取的资料。请保护自己的系统账户，避免在共享、同步或 Git 工作目录内存放凭据。

### 撤销授权或删除本地 Key

```powershell
py -3 install.py disable-paid
py -3 install.py clear-key
```

`disable-paid` 保留已保存的站点地址、图片模型和 Key，并关闭本地付费许可。`clear-key` 只删除本项目保存的凭据文件。macOS/Linux 将上述命令的 `py -3` 换为 `python3`。

### 可选环境变量方式

熟悉客户端进程环境的用户可以自行通过安全的环境管理方式设置下列变量。

| 变量 | 含义 |
| --- | --- |
| `DFL_IMAGE_SOURCE` | 未设置沿用原有环境 Key 优先逻辑。`manual` 仅用私有存储，`env` 仅用环境 Key，`ccswitch` 仅用当前 provider 的进程绑定。其他值拒绝 |
| `DFL_IMAGE_API_KEY` | 原有环境变量模式的大肥龙站点 Key。CC Switch 模式忽略此变量 |
| `DFL_IMAGE_MODEL` | CC Switch 模式的图片模型 ID，其他来源继续使用各自原有模型 |
| `DFL_IMAGE_ALLOW_PAID` | 环境 Key 和 CC Switch 模式只有精确字符串 `1` 才允许付费。私有存储模式可用其他值关闭已有许可，不能通过 `1` 提升未授权记录 |
| `DFL_IMAGE_OUTPUT_DIR` | 未传 `output_dir` 时的默认保存目录 |

环境变量 Key 始终使用原大肥龙地址和 `gpt-image-2.6-1k`，不会继承本地保存的自定义地址、模型或付费许可。使用自定义站点前，请从启动 MCP 的进程环境中移除 `DFL_IMAGE_API_KEY`。只设置 `DFL_IMAGE_ALLOW_PAID=1` 不会开启原本未授权的本地凭据。显式设置其他值可以关闭当前进程的付费生成。

部分 Codex 客户端会过滤传给 stdio MCP 的环境变量。因此，终端的 `status` 看到环境变量并不保证桌面 MCP 能收到相同变量。推荐使用 `set-key` 本地私有存储方式。安装器不会把这些变量的值写入 MCP 配置，也不会将 Key 作为 `codex mcp add` 的参数。

## 使用方法

先切换到实际自定义 API 接入的 Codex 会话；官方登录不要调用本 MCP 的生成工具。配置无法识别或会话使用覆盖参数时，不能仅凭本地配置推断当前线路。自定义线路识别通过后，工具仍需 `api_session_confirmed: true` 和用户付费许可。

重启后可先向 Codex 发送以下无费用验证请求。

```text
请检查 dafeilong_image_assets MCP 是否可用，确认工具列表中包含 generate_image，并检查 dafeilong-image-assets Skill 是否已安装。不要调用生图工具，不要读取凭据文件。
```

只有在已明确授权相应费用后，才使用下面这样的生成请求。

```text
请为当前项目生成一张原创的森林游戏背景，保存到项目的 assets/images 目录，使用大肥龙生图 MCP，只生成一张并把图片接入游戏。不要返回内联图片。
```

素材 Skill 还会指导 Codex 在真实需要位图的游戏或网页项目中选择该工具，同时优先复用现有素材。Skill 的自动选择取决于 Codex 客户端、当前任务、用户指令和其他已安装工具，无法保证每次对话都会自动触发。用户对本次任务明确禁止生成或费用时，Skill 要求停止生成。

服务端强制检查所选来源的付费许可。它无法自行理解完整聊天上下文，因此用户对单次任务的限制还依赖客户端遵守。CC Switch 用户应在 GUI 将 `DFL_IMAGE_ALLOW_PAID` 改回 `0` 并完整重启 Codex。独立安装器用户可以执行 `disable-paid`，并确保没有另行设置允许付费的环境变量。两种来源分别管理许可。

### 工具参数

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `prompt` | 字符串 | 必填 | 1–12000 个字符，不能全为空白 |
| `output_dir` | 字符串或 null | null | 建议传入当前项目实际素材目录的绝对路径 |
| `include_image` | 布尔值 | false | 为 true 时额外返回 MCP 内联图片 |
| `api_session_confirmed` | 布尔值 | false | 确认当前会话确实使用自定义API接入时才为true；官方或不明线路会拒绝付费请求 |

工具使用随机生成的文件名，例如 `dfl-a1b2c3d4e5f6.png`，以独占创建方式写入，避免覆盖已有文件。

未指定 `output_dir` 时，优先使用 `DFL_IMAGE_OUTPUT_DIR`，否则使用 MCP 进程工作目录下的 `dfl-images`。MCP 工作目录可能和项目目录不同，因此项目开发时应明确传入绝对路径。

服务端允许写入当前系统用户有权限访问的目标目录。它没有实现工作区路径沙箱。只应向可信客户端提供工具，并检查生成目标确实位于预期项目中。

## 独立安装器的安装目录和配置保护

默认使用 `CODEX_HOME` 环境变量指定的目录，未指定时使用用户主目录下的 `.codex`。

```text
<CODEX_HOME>/
  config.toml
  dafeilong-image-mcp/
    managed.json
    credentials.dat          # 本人设置 Key 后才创建
    credentials.py
    server.py
    probe.py
    requirements.txt
    venv-<随机标识>/
  skills/
    dafeilong-image-assets/
      SKILL.md
```

安装器只管理自己的 MCP 配置区块、指定运行文件和指定 Skill 文件。不会主动更改其他 MCP、模型、provider、旧版生图服务或 CC Switch 的配置。

- 遇到同名且无法证明归本安装器管理的 MCP 或 Skill 时停止。
- 发现受管理脚本、Skill 或配置区块被手工修改时停止，保留修改。
- 解析失败的 TOML 不会被覆盖。
- 配置写入使用同目录临时文件和原子替换。写入前检查内容是否发生并发修改。
- 安装器在提交注册之前执行 MCP 握手。正常捕获的安装错误会尝试回滚已写入的受管理文件。
- 用户配置文件原内容尽量逐字节保留。其他工具若重新排版或删除了安装器标记，安装器会拒绝自动接管该区块。
- 不要同时使用多个程序修改 Codex 配置。系统断电、进程被强制终止等情况可能留下锁文件或未完成的环境，脚本无法保证跨多个文件的系统级事务。

## 独立安装器命令与参数

| 命令 | 功能 |
| --- | --- |
| `install.py install` | 首次安装或升级；依赖未变化时复用现有虚拟环境 |
| `install.py status` | 检查文件、配置、Skill、MCP 真实离线握手以及本地授权状态 |
| `install.py set-key` | 本人填写站点、隐藏输入 Key、查询并选择图片模型，设置付费许可 |
| `install.py disable-paid` | 禁用已保存的付费许可 |
| `install.py clear-key` | 删除本项目保存的凭据 |
| `install.py uninstall` | 删除受管理的 MCP 注册、Skill 文件和运行脚本 |

所有子命令均支持 `--codex-home <目录>`，优先级高于环境变量 `CODEX_HOME`。参数写在子命令之后。

安装子命令还支持以下选项。

| 参数 | 用途 |
| --- | --- |
| `--codex <路径>` | 指定原生 Codex CLI 可执行文件 |
| `--no-cli` | 跳过 CLI 发现和隔离验证，直接注册经过解析检查的 TOML |
| `--wheelhouse <目录>` | 使用 `pip --no-index --find-links` 从本地安装依赖 |
| `--rebuild` | 创建新的虚拟环境，重新安装依赖并验证 |

`--codex` 和 `--no-cli` 不能同时使用。`status` 不调用真实图片接口，也不查询远端账户。

## 独立安装器升级

先确认源码目录没有需要保留的未提交修改，查看和审查上游变更后执行。

```powershell
git pull --ff-only
py -3 install.py install
py -3 install.py status
```

如果需要在当前 Python 版本下重新创建依赖环境，可执行以下命令。

```powershell
py -3 install.py install --rebuild
```

安装器不会主动覆盖 Key 或改变已有付费许可。完成后重启 Codex。依赖变化或强制重建时，新环境使用独立目录，旧环境保留以降低失败时破坏可用安装的风险。

## 独立安装器卸载

迁移到 CC Switch 时只执行 `uninstall`，保留凭据。下面包含 `clear-key` 的完整示例仅适用于明确希望同时删除私人凭据的用户。

```powershell
py -3 install.py clear-key
py -3 install.py uninstall
```

卸载只移除能确认归本安装器管理的注册区块、Skill 文件和运行脚本。不删除用户生成的图片、其他 Skill、其他 MCP、代码仓库或 provider 配置。

为避免误删，卸载保留虚拟环境目录、所有权清单和未明确清除的本地凭据，允许之后重新安装。确认不再需要后，可在文件管理器中手动检查并清理本项目独立的 `dafeilong-image-mcp` 目录。不要删除整个 `.codex` 或 `skills` 目录。环境变量需按原设置方式单独撤销。

## 离线验证

### 纯 Python mock 测试

在仓库根目录执行。安装器测试只使用 Python 标准库、临时目录和模拟子进程，不会运行真实 Codex、安装依赖、访问生图站点或写入用户现有配置。

```powershell
py -3 -m unittest discover -s tests -v
```

macOS/Linux

```sh
python3 -m unittest discover -s tests -v
```

测试覆盖安装、重复安装、升级失败回滚、临时 HOME、CLI 隔离、参数保密、配置冲突、旧 MCP 保留、卸载以及凭据许可逻辑。新增用例覆盖旧凭据兼容、自定义站点绑定、环境 Key 隔离、模型过滤与选择、安全 URL、拒绝重定向及 SDK 请求参数。模型查询使用模拟连接，不访问真实站点。服务端测试沿用原有依赖检测，使用已安装的私有虚拟环境 Python 运行相同命令可执行完整服务端模拟测试。所有测试均无需真实 Key，不进行真实生图。

### CC Switch 离线回归

保留已有 39 项测试。新增 `tests/test_ccswitch.py` 使用临时 Codex 配置和模拟环境覆盖多账号选择、单来源隔离、官方与未知线路拒绝、动态认证拒绝、端点校验、模型默认值、精确付费开关、启动绑定与检测变化后锁定。

安装了 Node 时还会离线检查启动器。测试用临时用户目录、模拟 Python 子进程和模拟安装结果检查失败恢复、缓存复用、参数数组、环境过滤及 stdout 隔离，不运行 npx 或 pip 安装。安装了 Python 运行依赖时会使用真实 OpenAI SDK 构造图片请求，在 HTTPX 传输边界模拟返回值，同时禁止真实 socket 连接。该测试检查所选站点、TLS 域名、认证、模型和请求结构。

完整验收需要在已有运行依赖的 Python 环境中运行上述测试，并确认未因缺少 Node 或 Python 依赖跳过相关用例。发布前另行检查固定 Git 提交的实际 npx 获取、Windows GUI 首次启动、重复启动、MCP 握手、账号切换和授权关闭。不要使用真实付费请求作为安装验收。

### 独立临时 CODEX_HOME 和真实 MCP 握手

需要提前准备与目标系统、Python 版本相匹配的完整 wheel 集合，包括传递依赖。下面的例子不访问 Python 包索引，也不需要真实 Key。

Windows PowerShell

```powershell
$TestHome = Join-Path ([System.IO.Path]::GetTempPath()) ('dfl-test-' + [guid]::NewGuid().ToString('N'))
py -3 install.py install --codex-home $TestHome --no-cli --wheelhouse .\wheelhouse
py -3 install.py status --codex-home $TestHome
py -3 install.py install --codex-home $TestHome --no-cli --wheelhouse .\wheelhouse
py -3 install.py uninstall --codex-home $TestHome
```

macOS/Linux

```sh
TEST_HOME="$(mktemp -d)"
python3 install.py install --codex-home "$TEST_HOME" --no-cli --wheelhouse ./wheelhouse
python3 install.py status --codex-home "$TEST_HOME"
python3 install.py install --codex-home "$TEST_HOME" --no-cli --wheelhouse ./wheelhouse
python3 install.py uninstall --codex-home "$TEST_HOME"
```

如果还需验证已安装的官方 CLI，可将示例中的 `--no-cli` 换成 `--codex` 和真实的 CLI 路径。安装器仍将 CLI 的注册验证限制在单独的临时目录中。

`status` 成功时应报告 `Offline initialize and tools/list: OK (generate_image).`。这只能证明本地服务可启动并发布工具，不能证明站点可用、Key 正确或余额充足。

## 费用、隐私和已知限制

- 图片请求会将提示词和用于认证的 Key 发送给指定的第三方站点。请自行核实站点、服务条款、价格、账户安全和数据处理方式。
- 本项目不保证任何订阅包含该站点的 API 额度。实际计费以服务方为准。
- `ALLOW` 是持续付费许可，直至用户撤销。项目没有实现每日预算、总额度上限或远端消费查询。
- 每次生成工具调用最多发起一次生成请求，SDK 自动重试关闭。多次工具调用可能产生多笔费用。
- 即使出现超时、返回格式错误或保存失败，服务方仍可能已经计费。请先核实，再决定是否重新请求。
- 图片返回数据上限为 20 MiB，解码像素上限为 16777216。只接受有效的单张内联静态图片，不自动下载接口返回的外部 URL。
- 依赖版本沿用提供的可用实现。发布前需要在实际目标环境验证这些版本的可下载性、兼容性和 MCP 客户端行为。依赖文件固定了直接依赖版本，尚未提供跨平台的完整传递依赖哈希锁。
- 本项目没有对生成效果、远端模型持续可用性、第三方服务收费或所有 Codex 版本的 Skill 自动触发作保证。


## 历史首次发布验收

以下为旧版独立安装器的历史记录。新增 CC Switch 方案需要另行完成平台和客户端验收。

Windows Python 3.12：19 项离线测试通过；真实桌面 Codex CLI 自动发现、隔离环境安装、MCP initialize / tools/list、重复安装及卸载均通过；其他配置逐字节保持不变。未使用真实 Key、未额外产生生图费用。macOS/Linux 安装方式尚未在真实设备验收，自动生图触发率也不作保证。
