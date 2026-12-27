# Mobile Watch for fnOS

在飞牛 NAS 上查看手机经过代理的 HTTP/HTTPS 请求。按域名筛选记录，检查完整 URL、请求头、响应头、Cookie、查询参数、耗时和正文，提供接近 Proxypin 的逐请求详情体验。

**v1.4.3** · fnOS 原生应用 · x86-64 · Python 3.11+ · 浅色 / 深色模式

[功能](#功能) · [安装](#安装) · [快速验证](#快速验证) · [连接手机与 HTTPS](#连接手机与-https) · [配置与端口](#配置与端口) · [限制与常见问题](#限制与常见问题)

![Mobile Watch 桌面版三栏布局](docs/images/desktop.png)

> 完整抓包会记录 URL、Authorization、Cookie 和正文等敏感内容。只应在自己的手机、可信 NAS 和可信网络中使用。获得 Mobile Watch 应用访问权限的飞牛用户可以查看同一批记录。

## 功能

- **逐条请求**：同一 TCP 连接上的多个 HTTP/1.1 请求分别生成记录，不再只保留首次交换。
- **HTTPS 解密**：NAS 本地生成专用 CA 和按域名签发的叶证书；上游服务器证书仍使用系统 CA 正常校验。
- **完整报文详情**：保留完整 URL、请求头与响应头的顺序和重复字段、Cookie 原值、查询参数、状态码、响应头耗时和完整响应耗时。
- **正文查看**：自动识别 JSON、Form、文本、Hex 和安全栅格图片；支持 gzip、deflate 预览，其他压缩格式可下载原始字节。
- **原始字节下载**：正文单独存储、按需加载，不塞进每 1.5 秒刷新一次的记录列表。下载内容是去除 HTTP chunk 分帧后的原始实体字节，仍保留 Content-Encoding。
- **继续完整转发**：单条正文达到保存上限后只停止保存多余部分，手机与服务器之间的实际转发不被截断，界面会明确标记。
- **域名与全文元数据搜索**：可搜索域名、完整 URL、方法、状态、请求头和响应头；正文按需加载，不参与每轮全局搜索。
- **请求类型快捷筛选**：最近请求可按 XHR、HTML、图片、静态资源和其他类型筛选；综合 Content-Type、Sec-Fetch-Dest、X-Requested-With 和 URL 扩展名判断。
- **复制完整 HTTP 报文**：在概览或请求/响应页复制标准起始行、有序头和完整文本正文。gzip/deflate 会先解压，并重新计算文本 Content-Length；二进制正文请下载原始字节。
- **移动端与桌面端**：手机全屏详情、桌面三栏布局、暂停刷新、复制当前详情、清空记录和 APP 事件导出。
- **HTTPS 开关**：在页面右上角「HTTPS」中下载 CA 或切换解密。切换对新连接生效，无需重启应用。
- **域名设置**：在「HTTPS」弹窗中直接配置 httpsBypass 和 legacyTlsDomains，支持换行或逗号分隔、通配域名、格式校验和去重，保存后对新连接生效。

## 记录与正文保留

记录最多保留 300 条，超出后删除最早记录及其正文。记录列表保存在内存中，正常重启后清空；当前运行的正文保存在应用私有数据目录的 `bodies/` 中，清空记录或淘汰记录时同步删除。

默认每个请求正文和响应正文最多保存 **64 MiB**，可通过 `maxBodyBytes` 调整。正文以文件形式按需读取，因此查看大报文不会让整个 `/data` 轮询接口膨胀。正文预览最多读取解压后的前 1 MiB，Hex 预览最多显示前 256 KiB；已保存的原始字节可单独下载。

APP 自主上报接口继续使用旧的隐私过滤规则，不会因为本次升级而自动接受原始敏感字段。手机代理抓包与 APP 上报是两种不同的数据来源。

## 安装

### 1. 检查环境

适用于 x86-64 飞牛 NAS。构建需要 Bash、Git、fnpack、curl、tar 和 sha256sum。运行需要 NAS 的 `/usr/bin/python3` 为 3.11 或更高版本，并能导入 `h11` 和 `cryptography`。

```bash
uname -m
/usr/bin/python3 -c 'import sys, h11, cryptography; print(sys.version, h11.__version__, cryptography.__version__); assert sys.version_info >= (3, 11)'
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
3. 从飞牛 App 或桌面点击 **Mobile Watch**。看板沿用飞牛会话，无需额外账号。

看板通过飞牛网关 `/app/mobilewatch/` 打开，不提供独立的局域网网页入口。**不要将 28889 或 29884 当作看板地址，也不要映射到公网。**

## 快速验证

### APP 事件回归

在 **NAS 本机**、仓库根目录运行：

```bash
curl -i http://127.0.0.1:28889/event \
  -H 'Content-Type: application/json' \
  -H 'X-Watch-Action: event' \
  --data-binary @examples/event.json
```

返回 **204 No Content** 后，在看板搜索 `remaining`，选择 `inventory-api`。此测试只验证 APP 事件接口，不验证手机代理链路。

### HTTP 与 HTTPS 代理回归

应用运行后，可在 NAS 本机直接测试内部 SOCKS 入口：

```bash
curl --socks5-hostname 127.0.0.1:29884 http://example.com/ -o /dev/null
curl --socks5-hostname 127.0.0.1:29884 \
  --cacert /var/apps/mobilewatch/var/ca/mobilewatch-ca.cer \
  https://example.com/ -o /dev/null
```

第二条命令让 curl 信任 Mobile Watch 的本地 CA。看板应分别出现 HTTP 和 HTTPS 的逐请求记录，并能查看响应正文。该测试只访问保留的示例站点；实际手机仍需按下节配置。

## 连接手机与 HTTPS

### 1. 配置代理

以 Potatso 为例，在客户端新增一个 Shadowsocks 节点：

| 客户端选项 | 填写内容 |
| --- | --- |
| 类型 | Shadowsocks |
| 服务器 | 手机能够访问的 NAS 域名或 IP，不含 `https://` 或网页路径 |
| 端口 | 默认 `28888`，如修改过则以 `proxyPort` 为准 |
| 加密方式 | `aes-256-gcm` |
| 密码 | 本机设置文件中的 `password`，与飞牛登录密码无关 |

### 2. 安装并信任本地 CA

在 Mobile Watch 页面右上角点击 **HTTPS → 下载 CA 证书**。证书只含公钥；CA 私钥和叶私钥仅保存在 NAS 的应用私有目录，不通过网页提供。

- **iPhone / iPad**：建议用 Safari 打开本应用并下载证书。在“设置 → 通用 → VPN与设备管理”安装描述文件，然后到“设置 → 通用 → 关于本机 → 证书信任设置”对 Mobile Watch Local CA 启用完全信任。
- **Android**：通常在“安全 → 加密与凭据 → 安装证书 → CA 证书”中安装。不同厂商菜单名称可能不同。

**先安装并信任 CA，再启动手机代理。** 如果手机尚未信任 CA，开启解密时 HTTPS 会握手失败。可在页面暂时关闭解密，此时新 HTTPS 连接恢复为普通加密隧道，只显示域名、端口和连接信息。

### 3. 开始抓包

启动代理，确认网站或应用流量匹配代理规则，再打开一个新页面。回到 Mobile Watch，根据时间、域名、完整 URL 或状态码查找记录。

代理模板启用 HTTP Host / TLS SNI sniff，尽量恢复目标域名。手机若直接使用 IP、应用使用证书固定或不允许用户 CA，仍可能无法解密。

## 配置与端口

应用首次启动时自动创建 `/var/apps/mobilewatch/var/settings.json`。该文件以及 `ca/`、`bodies/` 都含敏感信息，不应提交到 GitHub 或公开分享。

| 配置项 | 用途 |
| --- | --- |
| `password` | 首次运行随机生成的代理密钥，至少 16 个字符 |
| `proxyPort` | 可选，代理监听端口，默认 28888；修改后重启应用并同步手机配置 |
| `block` | 可选，追加到拒绝规则的 IP 网段数组，使用 CIDR 格式 |
| `httpsDecrypt` | 是否解密新 HTTPS 连接，默认 `true`；也可在页面中切换 |
| `httpsBypass` | 可选域名数组；精确域名及其子域名使用加密隧道，不做 MITM；可在 HTTPS 设置页编辑 |
| `legacyTlsDomains` | 可选域名数组；仅这些域名允许旧版 TLS 重协商，支持 `*.example.com` 通配写法，证书与主机名校验保持开启；可在 HTTPS 设置页编辑 |
| `maxBodyBytes` | 每个请求或响应正文最多保存的字节数，默认 67108864 |

`httpsBypass` 示例：

```json
{
  "httpsBypass": ["pinned.example.com", "bank.example.org"]
}
```

`httpsDecrypt`、`httpsBypass` 和 `legacyTlsDomains` 均可在页面中保存，对新连接生效。手工修改这些配置或 `maxBodyBytes` 后需重启应用。`legacyTlsDomains` 只用于确实报告 `UNSAFE_LEGACY_RENEGOTIATION_DISABLED` 的旧服务器，不要全局放宽 TLS 安全策略。

| 入口 | 用途 | 访问范围 |
| --- | --- | --- |
| `/app/mobilewatch/` | 看板、记录、正文、CA 下载与设置 | 飞牛应用网关鉴权 |
| `28888/TCP + UDP` | Shadowsocks 代理 | 已配置密钥且网络可达的客户端 |
| `127.0.0.1:28889/event` | APP 事件上报 | NAS 本机 |
| `127.0.0.1:29884` | HTTP/HTTPS 请求解析与转发 | 应用内部使用 |

代理模板默认使用 `223.5.5.5` 解析域名，拒绝私网、组播等目标。完整规则见 [proxy-template.json](app/proxy-template.json)。路由器放行、DDNS 和系统级开机自检不由此安装包配置。

## 自有服务 APP 上报

每次请求完成后，服务端仍可向本机 `127.0.0.1:28889/event` 发送最大 16 KiB 的 JSON 调试事件。该接口保留原有的白名单过滤、路由模板和 Cookie 统计行为，示例见 [examples/event.json](examples/event.json)，过滤逻辑见 [app/debug_event.py](app/debug_event.py)。

请不要因为手机抓包已能保存完整报文，就把真实令牌、用户资料或完整生产报文转发给 APP 调试接口。

## 限制与常见问题

| 现象或限制 | 说明 |
| --- | --- |
| HTTPS 握手失败 | 先确认手机已安装并“完全信任”当前 CA。证书固定、双向 TLS 或 Android 应用不信任用户 CA 时，可关闭解密或配置 `httpsBypass`。 |
| UNSAFE_LEGACY_RENEGOTIATION_DISABLED | 目标服务器使用过时的 TLS 重协商。优先升级服务端；临时将对应域名加入 `legacyTlsDomains`，仅对该域名启用旧版兼容。 |
| 只有域名和端口 | 该连接未启用解密、被 bypass，或没有形成可解析的 HTTP/1.1 请求。 |
| HTTP/2 | 本地 TLS 两端 ALPN 只协商 HTTP/1.1，一般客户端会自动使用 HTTP/1.1。强制 h2-only 的客户端不支持。 |
| HTTP/3 / QUIC | UDP 443 保持直连，不做解密，也不会出现 HTTP 正文。 |
| WebSocket | 展示 Upgrade 请求和 101 响应；升级后双向转发后续帧，但暂不提供逐帧解析。 |
| Brotli / Zstandard 正文 | 原始字节仍完整保存和转发；为避免高压缩比内容耗尽内存，不自动解压这些格式，请下载原始字节查看。 |
| 正文显示“已截断” | 只是保存达到 `maxBodyBytes`，实际网络转发未截断。可调大限制后重新抓包。 |
| 手机使用 IP 直连 | sniff 无法从不含 SNI/Host 的流量恢复域名；证书固定也可能导致无法解密。 |
| 看板没有记录 | 检查是否暂停刷新、是否选中域名，以及手机流量是否确实经过该节点。 |
| 飞牛中点不开应用 | 确认应用正在运行、当前账号有权限，再从飞牛桌面重新打开。28889 不是网页入口。 |

### 在 NAS 上检查运行状态

```bash
appcenter-cli status mobilewatch
ss -lntu | grep -E ':(28888|28889|29884) '
tail -n 50 /var/apps/mobilewatch/var/watch.log
```

提交问题时请先移除日志、截图、URL 和报文中的私人地址、Cookie、Authorization、令牌与用户资料。

## 开发与测试

| 文件 | 职责 |
| --- | --- |
| [app/index.html](app/index.html) | 移动端与桌面布局、筛选、完整报文详情、正文预览和 HTTPS 设置 |
| [app/watch.py](app/watch.py) | 网关、内存记录、正文端点、CA 下载、代理进程与本机事件入口 |
| [app/relay.py](app/relay.py) | SOCKS、HTTP/1.1 逐请求转发、TLS MITM、动态证书和正文捕获 |
| [app/debug_event.py](app/debug_event.py) | APP 事件校验和隐私过滤 |
| [app/ui/config](app/ui/config) · [cmd/main](cmd/main) | 飞牛应用入口与启停脚本 |
| [build.sh](build.sh) · [manifest](manifest) | 构建流程、平台和版本信息 |

```bash
python3 -B test_event.py
python3 -B -m unittest -v test_relay.py
node test_ui.js
```

测试覆盖同连接多请求、完整转发、保存上限、重复响应头、gzip 预览、CA 与叶证书，以及请求类型筛选、标准 HTTP 报文和 gzip 复制。代理核心来自 [SagerNet/sing-box](https://github.com/SagerNet/sing-box/tree/v1.14.11)，HTTP/1.1 状态机使用 [h11](https://github.com/python-hyper/h11)，证书使用 [cryptography](https://cryptography.io/)。
