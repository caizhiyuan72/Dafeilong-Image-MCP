# 大肥龙生图 MCP

为 Codex 安装一个独立的本地 stdio MCP 和项目素材 Skill。继续使用当前主模型和 provider，无需手动填写 CC Switch 配置。

**线路保护：官方 ChatGPT 登录或无法确认自定义 API 接入时不走大肥龙，不消耗站内额度。** 只有保存的 Codex 配置中检测到自定义 API 端点，并且模型确认当前会话确实使用该线路，才允许调用付费生图。官方登录使用可用的原生图像工具；本工具不会保证原生生图一定可用或免费。

本项目支持大肥龙及兼容 OpenAI 图片生成接口的中转站。用户自行准备对应站点的生图 API Key，在本机终端选择图片模型并决定是否持续授权付费。图片模型独立于 Codex 主模型，无需切换主模型或修改 provider。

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

不要把 Key 发送给聊天助手、写入命令行参数、提交到 Git、粘贴到 `config.toml`、放在提示词或截图中。安装器没有接收明文 Key 的命令行参数，也不会从 CC Switch、其他应用、浏览器或其他 provider 的配置中导入 Key。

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
| `DFL_IMAGE_API_KEY` | 当前进程提供的原大肥龙站点 Key，优先于本地私有存储 |
| `DFL_IMAGE_ALLOW_PAID` | 使用环境变量 Key 时必须明确为 `1` 才允许付费调用。其他值禁用付费 |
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

服务端强制检查本地付费许可。它无法自行理解完整聊天上下文，因此用户对单次任务的限制还依赖客户端遵守。希望彻底阻止后续付费请求时，请执行 `disable-paid`，并确保没有另行设置允许付费的环境变量。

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

## 安装目录和配置保护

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

## 命令与参数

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

## 升级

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

## 卸载

如需同时删除本项目保存的 Key，请先在本机运行 `clear-key`。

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


## 首次发布验收

Windows Python 3.12：19 项离线测试通过；真实桌面 Codex CLI 自动发现、隔离环境安装、MCP initialize / tools/list、重复安装及卸载均通过；其他配置逐字节保持不变。未使用真实 Key、未额外产生生图费用。macOS/Linux 安装方式尚未在真实设备验收，自动生图触发率也不作保证。
