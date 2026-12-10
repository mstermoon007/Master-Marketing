# P11 首页 Banner 公网 Nginx 变更 Runbook

> 本 runbook 仅描述**授权后**的最小变更步骤，不代表已执行。未获得当次明确“推送到服务器”指令前，禁止修改生产 Nginx。

## 0. 授权与影响面

- [ ] 生产 Nginx 变更已单独授权，并约定低峰窗口。
- [ ] 影响面：全站 Nginx（`api.modouyu.top`）；变更失败必须立即回滚，不 reload。
- [ ] 已确认小程序端 `/marketing/home-banners` 请求路径与后端路由一致。

## 1. 现状与根因

只读探测（2026-12-10）显示：

```
GET https://api.modouyu.top/marketing/home-banners
→ 200 text/html（返回 Web 后台 index.html，而非 JSON）
```

根因：生产站点配置缺少 `/marketing/` 反代，请求落到 `location /` 的 SPA。仓库 [server/deploy/nginx-full.conf](../../server/deploy/nginx-full.conf) 已包含该片段，生产需补入现有 site 配置。

## 2. 最小变更（不整文件覆盖）

在现有 `/etc/nginx/sites-available/api.modouyu.top` 的 HTTPS `server` 块中，**在 `location /` 之前**加入：

```nginx
# 首页 Banner 公开接口（无需 JWT）
location /marketing/ {
    proxy_pass          http://127.0.0.1:8001;
    proxy_http_version  1.1;
    proxy_set_header    Host              $host;
    proxy_set_header    X-Real-IP         $remote_addr;
    proxy_set_header    X-Forwarded-For   $proxy_add_x_forwarded_for;
    proxy_set_header    X-Forwarded-Proto https;
    proxy_connect_timeout 5s;
    proxy_read_timeout    10s;
    proxy_send_timeout    10s;
}
```

> 只加这一段，不改 TLS、证书路径、`/api`、`/auth/`、`/health`、SPA root 等其他配置。

## 3. 执行步骤

1. 备份：
   ```bash
   cp /etc/nginx/sites-available/api.modouyu.top \
      /opt/jinribao/backups/nginx_api_$(date +%Y%m%d_%H%M%S).conf
   ```
2. 编辑加入上述 `location /marketing/` 片段。
3. 语法检查（必须通过，失败即恢复备份、不 reload）：
   ```bash
   sudo nginx -t
   ```
4. 低峰 reload：
   ```bash
   sudo systemctl reload nginx
   ```

## 4. 验证

```bash
curl -sS -D - https://api.modouyu.top/marketing/home-banners -o /tmp/banners.json
head -c 200 /tmp/banners.json
python3 -m json.tool /tmp/banners.json >/dev/null && echo JSON_OK
```

期望：
- [ ] `content-type: application/json`（不再是 `text/html`）；
- [ ] JSON 可解析，结构为 `{"ok":true,"data":{"banners":[...]}}`；
- [ ] POST 埋点返回 JSON：
  ```bash
  curl -sS -X POST https://api.modouyu.top/marketing/banner-events \
    -H 'Content-Type: application/json' \
    -d '{"bannerId":"<24位id>","event":"impression"}'
  ```
  期望 `{"ok":true,"data":{"tracked":true/false}}`，不再是 HTML。
- [ ] 小程序侧等待 5 分钟缓存过期（或重启小程序）后，运营配置生效。

## 5. 回滚

```bash
cp /opt/jinribao/backups/nginx_api_<时间戳>.conf /etc/nginx/sites-available/api.modouyu.top
sudo nginx -t && sudo systemctl reload nginx
```

回滚后复验 `/marketing/home-banners` 行为恢复为变更前状态。

## 6. 验收与归档（P11-C）

| 验收项 | 通过标准 |
|---|---|
| 公网 GET | 200 + `application/json` + `data.banners` 为数组 |
| 公网 POST | 返回 JSON；非法参数也返回 JSON 而非 HTML |
| 后台配图 | 3 条 Banner 配置 HTTPS `image_url`，首页展示真图（未配图时展示渐变兜底卡） |
| 埋点统计 | 触发曝光/点击后 `banner_daily_stats` 当日对应 Banner 数据增长 |
| 缓存 | 小程序 5 分钟缓存过期后运营配置生效 |
| 台账 | 记录 Nginx 生效时间、验证命令输出与验收人 |

> 全部通过后，才可在 `docs/PROJECT_STATUS.md` 将 P11 标记为结束。
