# Mobile Watch for fnOS

飞牛 x86-64 原生应用，用于查看自有设备的代理连接和自有服务主动上报的调试数据。

## 浏览连接

手机版上方列出最近访问的域名和目标 IP，点击“展开全部”可以查看所有目标。选择目标后，下方仅显示匹配的记录。点击任一记录可查看概览、请求、响应和 Cookies。桌面版支持三栏联动。可搜索、暂停界面刷新、复制当前详情或清空全部记录。暂停显示时服务仍在接收连接。

新建的明文 HTTP 记录只统计首个请求中的 Cookie 数量及响应中 Set-Cookie 的总数和带有 Secure、HttpOnly、SameSite 属性的数量。不会保存 Cookie 名称或值。没有采集的内容不会显示为零。旧记录没有传输协议时标为“连接”。

## 安装

在装有 fnpack 的 x86-64 飞牛上执行 `bash build.sh`。需要 Python 3.11 或更高版本、h11、curl、tar、sha256sum。构建脚本下载并校验 [sing-box 1.14.11](https://github.com/SagerNet/sing-box/releases/tag/v1.14.11) 的 Linux amd64 压缩包，也可用 SING_BOX_ARCHIVE 指定本地压缩包。第三方程序及许可见 [sing-box 源码](https://github.com/SagerNet/sing-box/tree/v1.14.11)。仓库不包含二进制程序。

有开发者证书时使用签名构建。本地调试可执行 `bash build.sh --nosign`，未签名 FPK 仅供本机调试。通过应用中心手动安装 out/mobilewatch.fpk 并启动。启动前确认 28888、28889 和本机 29884 未被占用。已有独立服务时应先备份并停止旧服务，不能同时绑定相同端口。

## 使用和访问范围

飞牛 App 和桌面使用内置网关 /app/mobilewatch/，沿用飞牛会话，无需单独登录。网关只提供看板、数据和清空接口，禁止事件上报。看板不监听局域网 IP，也不提供独立网页入口。28889 只在 127.0.0.1 接收本机调试事件。获得应用访问权限的用户都能读取和清空记录。最多保留 300 条，重启后清空。

首次启动创建 `/var/apps/mobilewatch/var/settings.json`。旧版 lan、hosts 和 clients 字段不再使用。代理独立使用 Shadowsocks aes-256-gcm，端口 28888，password 为随机密钥，仅在本机读取，不要提交此文件。DNS 默认由 223.5.5.5 解析。若重新安装需保持手机配置，请安全备份并恢复设置文件。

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
