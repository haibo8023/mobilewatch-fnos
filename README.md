# Mobile Watch for fnOS

飞牛 x86-64 原生应用，用于查看自有设备的代理连接和自有服务主动上报的调试数据。

## 安装

在装有 fnpack 的 x86-64 飞牛上执行 `bash build.sh`。需要 Python 3.11 或更高版本、h11、curl、tar、sha256sum。构建脚本下载并校验 [sing-box 1.14.11](https://github.com/SagerNet/sing-box/releases/tag/v1.14.11) 的 Linux amd64 压缩包，也可用 SING_BOX_ARCHIVE 指定本地压缩包。第三方程序及许可见 [sing-box 源码](https://github.com/SagerNet/sing-box/tree/v1.14.11)。仓库不包含二进制程序。

有开发者证书时使用签名构建。本地调试可执行 `bash build.sh --nosign`，未签名 FPK 仅供本机调试。通过应用中心手动安装 out/mobilewatch.fpk 并启动。启动前确认 28888、28889 和本机 29884 未被占用。已有独立服务时应先备份并停止旧服务，不能同时绑定相同端口。

## 使用和访问范围

从飞牛桌面打开应用，或访问 `http://NAS内网地址:28889/`。查看、搜索和清空均无需账号，允许访问的客户端都能读取并删除全部记录。仅在可信网络使用，禁止将看板端口转发到公网。浏览器使用明文 HTTP。记录仅保留在内存中，最多 300 条，重启后清空。

首次启动创建 `/var/apps/mobilewatch/var/settings.json`。lan 为本机内网 IPv4，clients 为允许访问的私网 CIDR 数组（默认所在 /24），hosts 为可选额外访问主机名列表。反向代理会以代理本机身份访问，请在代理入口限制访问。更改配置后重启应用。代理独立使用 Shadowsocks aes-256-gcm，端口 28888，password 为随机密钥，仅在本机读取，不要提交此文件。DNS 默认由 223.5.5.5 解析。若重新安装需保持手机配置，请安全备份并恢复设置文件。

## 能看到什么

- TCP / UDP 显示时间、目标域名或 IP、端口。HTTPS 在终端加密，无法通过连接记录读取请求头和正文。
- 明文 TCP 80 仅解析每条连接第一次 HTTP/1 请求、响应的部分字段。复用连接中的后续请求不会逐条展示，不存原始报文。
- 自有服务可以在请求结束时发送一条 JSON 事件，将其显示为 APP 行。点击展开查看请求方法、响应状态、允许的头字段及响应摘要。仅在 NAS 本机调用，不要发送原始令牌、Cookie 或用户数据。

```sh
curl -i http://127.0.0.1:28889/event \
  -H 'Content-Type: application/json' -H 'X-Watch-Action: event' \
  -d '{"service":"demo","method":"GET","status":200,"requestHeaders":{"Accept":"application/json"},"responseHeaders":{"Content-Type":"application/json"},"body":{"ok":true,"count":3,"duration_ms":21}}'
```

返回 204 表示接收成功。单次事件最多 16 KiB。body 仅接收 ok、count、total、page、duration_ms、error_code 的整数或布尔值。头字段清单见 app/debug_event.py。service 使用固定服务名。事件需由服务端主动上报，不能自动读取其他应用的 HTTPS。

## 代码

- app/watch.py 负责看板、访问控制、清空和代理生命周期。
- app/index.html 包含页面、搜索和实时刷新。
- app/relay.py 处理明文 HTTP 首次交换的有限字段。
- app/debug_event.py 校验调试事件。
- cmd/main 管理飞牛启动、停止与状态检查。

运行 `python3 -B test_event.py` 检查事件过滤。
