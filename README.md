# Mobile Watch for fnOS

在飞牛 NAS 上查看手机和自有服务的网络活动。按域名筛选最近连接，点开一条记录查看请求方法、响应状态和耗时。手机上可以逐条查看，桌面上可以在同一屏对比不同目标。

**v1.3.0** · fnOS 原生应用 · x86-64 · Python 3.11+ · 浅色 / 深色模式

[界面预览](#界面预览) · [安装](#安装) · [快速验证](#快速验证) · [连接手机](#连接手机) · [配置与端口](#配置与端口) · [常见问题](#常见问题)

![桌面版三栏布局，左侧选择域名，中间查看最近请求，右侧查看 HTTP 状态和响应头](docs/images/desktop.png)

> 截图由当前版本界面配合模拟数据生成。Mobile Watch 只显示经过本应用代理的连接，以及自有服务主动上报的事件。无需在手机上安装根证书，也不会解密 HTTPS。

## 界面预览

手机上先选域名，再从下方的「最近请求」里点开一条记录。点「展开全部」可以浏览更多域名和 IP。搜索框支持目标、端口、状态码、路由、查询参数和已过滤的请求与响应 JSON，例如输入 `443` 或 `200`。

| 域名与最近请求 | 概览 | 请求 |
| :---: | :---: | :---: |
| <img src="docs/images/mobile-list.png" alt="手机端域名列表与最近请求" width="270"> | <img src="docs/images/overview.png" alt="连接目标、时间、端口和 HTTP 耗时" width="270"> | <img src="docs/images/request.png" alt="APP 请求地址、查询参数和过滤后的请求正文" width="270"> |

| 响应 | Cookies |
| :---: | :---: |
| <img src="docs/images/response.png" alt="自有应用上报的状态码和 JSON 响应摘要" width="270"> | <img src="docs/images/cookies.png" alt="明文 HTTP 的 Cookie 数量和安全属性统计" width="270"> |
| 自有服务上报的 JSON 摘要 | 明文 HTTP 的安全属性统计 |

- **暂停刷新**方便对照两条记录。暂停期间，后台仍会接收新连接。
- **导出 APP** 会将当前筛选结果中的 APP 事件保存为 JSON 数组。在详情底部也可单独导出一条。导出只含已过滤的应用事件，不含其他代理连接。下载的文件可能仍包含服务名、主机名等信息，请检查后再分享。
- **复制**只复制当前详情页的可见信息。分享前请检查目标地址和服务名。
- **清空记录**会清空所有用户共享的记录，包括被筛选隐藏的条目，操作前会要求确认。
- **记录保留**上限为 300 条，超出后先移除最早的记录。记录保存在内存中，正常重启应用后清空。

### 一行记录代表什么

| 来源 | 一行代表 | 详情页可见内容 |
| --- | --- | --- |
| TCP / UDP，包括 HTTPS | 一次代理连接 | 时间、目标域名或 IP、端口、传输协议、记录编号 |
| 明文 HTTP/1，TCP 80 | 一条连接上的首次请求和响应 | 方法、部分请求头与响应头、状态码、响应头耗时、Cookie 统计 |
| 自有服务上报的 APP 事件 | 服务主动发送的一次调试事件 | 服务名、路由模板、查询参数、耗时、允许的头字段、请求和响应 JSON、Cookie 统计 |

同一条连接可能承载多个请求，因此**连接数不等于请求数**。HTTPS 记录没有解密后的请求头、响应正文或 Cookie 信息。明文 HTTP 也不保存原始正文。Cookies 页只统计请求 Cookie 数量、响应 Set-Cookie 数量，以及其中带有 Secure、HttpOnly、SameSite 属性的条数，不保留名称或值。未采集到的数据和实测为零会分别显示。

## 安装

### 1. 检查环境

适用于 x86-64 飞牛 NAS。构建需要 Bash、Git、fnpack、curl、tar 和 sha256sum。运行需要 NAS 的 `/usr/bin/python3` 为 3.11 或更高版本，并能导入 `h11`。

```bash
uname -m
/usr/bin/python3 -c 'import sys, h11; print(sys.version, h11.__version__); assert sys.version_info >= (3, 11)'
command -v fnpack
```

### 2. 从源码构建 FPK

```bash
git clone https://github.com/haibo8023/mobilewatch-fnos.git
cd mobilewatch-fnos
bash build.sh
```

默认使用 fnpack 配置的开发者证书。没有签名证书、仅做本机调试时，可改用 `bash build.sh --nosign`。未签名包仅供本地使用。

构建脚本会下载 [sing-box 1.14.11 的 Linux amd64 发布包](https://github.com/SagerNet/sing-box/releases/tag/v1.14.11)，校验 SHA-256 后打包。若 NAS 不能直接下载，可使用已下载的原始压缩包，校验步骤仍会执行。

```bash
SING_BOX_ARCHIVE=/path/to/sing-box-1.14.11-linux-amd64.tar.gz bash build.sh
```

### 3. 在飞牛中打开

1. 在飞牛应用中心选择手动安装，选取构建生成的 `out/mobilewatch.fpk`。
2. 启动 Mobile Watch。若以前部署过独立版本，先备份设置并停止占用相同端口的旧进程。
3. 从飞牛 App 或桌面点击 **Mobile Watch**。看板沿用飞牛会话，无需额外账号。获得应用访问权限的用户都能查看和清空记录。

看板通过飞牛网关 `/app/mobilewatch/` 打开，不提供独立的局域网网页入口。**不要将 28889 当作看板地址或映射到公网。**

## 快速验证

在 **NAS 本机**、仓库根目录运行下面的命令。无需连接手机。示例事件由 [examples/event.json](examples/event.json) 提供，使用保留的示例域名，命令只访问 NAS 本地接口。

```bash
curl -i http://127.0.0.1:28889/event \
  -H 'Content-Type: application/json' \
  -H 'X-Watch-Action: event' \
  --data-binary @examples/event.json
```

返回 **204 No Content** 后，在看板搜索 `remaining`，选择 `inventory-api`。请求页会显示分页参数和数量，响应页会显示剩余库存 9。点击详情底部的「导出本条 JSON」可保存示例。这里的 200 是服务上报的业务状态码。此测试不验证手机到 NAS 的网络路径。

```json
{
  "service": "inventory-api",
  "method": "POST",
  "origin": "https://api.example.org",
  "route": "/v1/items/{id}/availability",
  "query": {"page": 2, "limit": 10, "order": "asc"},
  "requestHeaders": {"Accept": "application/json", "Content-Type": "application/json"},
  "requestBody": {"quantity": 3, "filters": {"available": true, "sort": "stock"}},
  "status": 200,
  "durationMs": 42,
  "responseHeaders": {"Content-Type": "application/json", "Cache-Control": "no-store"},
  "responseBody": {"ok": true, "data": {"stock": 12, "remaining": 9, "status": "ready"}},
  "cookieStats": {"cookies": 2, "setCookies": 1, "secure": 1, "httpOnly": 1, "sameSite": 1}
}
```

<details>
<summary>自有服务接入规范与字段限制</summary>

每次请求完成后，由服务端向本机接口发送一个 JSON 对象，最大 16 KiB。请在发送前选取需要的字段，不要发送完整报文、登录凭证或用户资料。

| 字段 | 要求 |
| --- | --- |
| `service` | 必填，1–80 个字符，可用英文字母、数字、点、下划线和短横线 |
| `method` | 必填，GET、POST、PUT、PATCH、DELETE、OPTIONS 或 HEAD |
| `status` | 必填，100–599 的整数 |
| `requestHeaders`、`responseHeaders` | 可选对象。仅显示 Accept、Content-Type、Content-Length、Content-Encoding、Date、Cache-Control，每个值最多 160 个字符 |
| `origin`、`route` | 可选。固定 HTTP(S) 源和路由模板，例如 `/v1/items/{id}`。仅使用固定小写路径段、版本号或占位符，不传入实际 ID、URL 查询串、用户信息或片段。 |
| `query` | 需要 route。允许分页字段 page、pageSize、limit、offset，以及 sort、order、format、active 的受限值。 |
| `durationMs` | 非负整数，表示服务处理耗时，单位毫秒。 |
| `requestBody`、`responseBody` | 可选 JSON 对象或数组。兼容旧的 `body` 响应字段。仅保留白名单中的数字、布尔值、固定枚举和嵌套结构。数组每层最多读取前 30 项，超过 5 层的子结构不保留。 |
| `cookieStats` | 可选统计对象。cookies、setCookies、secure、httpOnly、sameSite 均为 0–10000 的整数。不要发送 Cookie 名称或值。 |

调用方应提供固定的服务名和路由模板。过滤器无法判断合法路径段中是否夹带私人信息。没有上报的项目不会从手机流量中补全。只在本机使用此接口，不要转发到公网。

请求字段无效可能返回 400，缺少必要的操作头或从网关上报返回 403，事件体过大返回 413。过滤逻辑见 [debug_event.py](app/debug_event.py)。

</details>

## 连接手机

以 Potatso 为例，在客户端新增一个 Shadowsocks 节点。建议先在可信网络验证服务，再测试远程连接。

| 客户端选项 | 填写内容 |
| --- | --- |
| 类型 | Shadowsocks |
| 服务器 | 手机能够访问的 NAS 域名或 IP，不含 `https://` 或网页路径 |
| 端口 | 默认 `28888`，如修改过则以 `proxyPort` 为准 |
| 加密方式 | `aes-256-gcm` |
| 密码 | 本机设置文件中的 `password`，与飞牛登录密码无关 |

选中节点并启动代理，确认测试网站已匹配代理规则，再打开一个新网页。回到 Mobile Watch，根据时间和目标查找新连接。若客户端在本地解析域名，看板可能只显示目标 IP。

## 配置与端口

应用首次启动时自动创建 `/var/apps/mobilewatch/var/settings.json`。只在受信任的 NAS 管理环境中查看此文件。升级或重装前请妥善备份，避免把文件、密钥或节点二维码提交到 GitHub。

| 配置项 | 用途 |
| --- | --- |
| `password` | 首次运行随机生成的代理密钥，至少 16 个字符 |
| `proxyPort` | 可选，代理监听端口，默认 28888。修改并重启应用后，客户端也需同步 |
| `block` | 可选，追加到拒绝规则的 IP 网段数组，使用 CIDR 格式 |

| 入口 | 用途 | 访问范围 |
| --- | --- | --- |
| `/app/mobilewatch/` | 看板、记录列表、清空 | 飞牛应用网关 |
| `28888/TCP + UDP` | Shadowsocks 代理 | 已配置密钥且网络可达的客户端 |
| `127.0.0.1:28889/event` | APP 事件上报 | NAS 本机 |
| `127.0.0.1:29884` | 明文 HTTP 转发 | 应用内部使用 |

代理模板默认使用 `223.5.5.5` 解析域名，并限制访问私有地址等目标。完整规则见 [proxy-template.json](app/proxy-template.json)。路由器放行、DDNS 和系统级开机自检均不由此安装包配置。

## 常见问题

| 现象 | 建议先检查 |
| --- | --- |
| 飞牛中点不开应用 | 确认应用正在运行、当前账号有权限，再从飞牛桌面重新打开。直接访问 28889 不会显示网页。 |
| 看板能打开，但没有记录 | 先做「快速验证」，再检查是否暂停刷新、是否选中了特定域名，以及手机流量是否经过该节点。 |
| 能打开 NAS 管理页，代理却超时 | 管理页和代理使用不同端口。分别检查代理端口、路由器入站规则、域名解析以及客户端网络是否支持目标地址。 |
| 只看到 443 和域名 | 这是加密连接的正常展示。调试自有 HTTPS 服务时，可由服务端主动上报所需摘要。 |
| 详情没有后续请求 | 明文 HTTP 仅处理每条连接的首次交换；连接复用时，不会为后续请求逐条生成详情。 |

### 在 NAS 上检查运行状态

```bash
appcenter-cli status mobilewatch
ss -lntu | grep -E ':(28888|28889|29884) '
tail -n 30 /var/apps/mobilewatch/var/watch.log
```

端口检查示例使用默认配置。监听成功仅说明本机服务已启动，公网可达性需要从外部网络验证。提交问题时请先移除日志中的私人地址、域名和凭证。

## 开发与项目结构

| 文件 | 职责 |
| --- | --- |
| [app/index.html](app/index.html) | 移动端与桌面布局、筛选、详情、实时刷新 |
| [app/watch.py](app/watch.py) | 网关、内存记录、代理进程与本机事件入口 |
| [app/relay.py](app/relay.py) | 明文 HTTP 首次交换的有限字段与 Cookie 统计 |
| [app/debug_event.py](app/debug_event.py) | APP 事件校验和字段过滤 |
| [app/ui/config](app/ui/config) · [cmd/main](cmd/main) | 飞牛应用入口与启停脚本 |
| [build.sh](build.sh) · [manifest](manifest) | 构建流程、平台和版本信息 |

在源码根目录运行 `python3 -B test_event.py` 可验证事件过滤。代理核心的源码和许可见 [SagerNet/sing-box](https://github.com/SagerNet/sing-box/tree/v1.14.11)，HTTP 解析使用 [h11](https://github.com/python-hyper/h11)。
