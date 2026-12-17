# A股量化打板平台｜网页版部署说明

## 当前形态
本版本采用 FastAPI 同源托管网页：浏览器打开 `/ui/`，页面通过同一服务访问 `/api/v1/*`，不需要单独安装 Windows 客户端，也不需要配置前端跨域。

## 本地/内网运行
```bash
python -m pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
浏览器访问 `http://服务器IP:8000/ui/`；API 文档 `http://服务器IP:8000/docs`。

## Docker 运行
```bash
docker build -t quant-limitup-web:1.3 .
docker run --rm -p 8000:8000 quant-limitup-web:1.3
```
然后访问 `http://服务器IP:8000/ui/`。

## 重要上线限制
- 当前仅适合本机或可信内网演示。尚未实现用户登录、权限隔离、CSRF/速率限制、持久化数据库、备份与审计，不可直接暴露到公网或承载真实资金。
- 模拟账户、订单和成交保存在服务进程内存，服务重启会清空；多进程部署会出现状态不一致。
- 行情为 DEMO 演示数据；Level-2 只是事件聚合原型；竞价数据未接入。
- 实盘委托关闭，不存在券商下单通道。

## 公网部署前必须完成
1. 用户认证与账户级数据隔离，密码哈希、会话安全、管理员权限和审计日志。
2. PostgreSQL 持久化与迁移、备份恢复；Redis/WebSocket 推送与多实例状态管理。
3. HTTPS、反向代理、安全响应头、密钥管理、访问白名单和限流。
4. 授权行情源、Level-2协议适配、断线恢复与数据质量监控。
5. 独立安全评审和模拟盘长时间压测。实盘若未来启用，必须独立交易服务、人工二次确认和熔断机制。

## 测试
```bash
python -m compileall -q app tests
python -m pytest -q
```


## 公网访问保护（V1.3.1）
公网部署必须在 Render 环境变量中设置：
- `APP_USERNAME`：登录用户名
- `APP_PASSWORD`：高强度登录密码（不要写进代码或提交到 GitHub）

网页和所有 API 均启用 HTTP Basic 登录保护；`/health` 仅供平台健康检查使用。若未配置用户名或密码，应用会拒绝提供业务访问（503），不会以无密码方式开放。浏览器首次访问会弹出用户名/密码框。
