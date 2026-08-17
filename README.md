# Riftbound 卡牌同步工具

以 Riot Developer API 的 `RiftboundContentDTO` 为主数据源，合并中国大陆官网图鉴中的简体中文名称、能力描述、趣味文本、类型、稀有度等字段，并将中英文卡图下载到本地。

## 环境要求

- Python 3.11 或更高版本
- Riot Developer API Key

项目已经创建 `.venv`。如需重新创建：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

运行时使用 `certifi` 提供跨平台 CA 根证书，避免部分 macOS Python 安装无法验证 HTTPS 证书。

## 配置

真实配置文件是 `config.toml`，已加入 `.gitignore`，不会被 Git 跟踪。示例配置保存在 `config.example.toml`。

登录 Riot Developer Portal 后，把获取到的 Key 填入：

```toml
[riot]
api_key = "RGAPI-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
region = "americas"
locale = "en"
```

Development API Key 通常会过期。脚本遇到 HTTP 401 或 403 时会提示检查 Key。

### Riot API 限流

常见 Development API Key 的应用级限制为：

```text
20 requests / 1 second
100 requests / 2 minutes
```

本工具每次同步只调用一次 `/riftbound/content/v1/contents`；卡牌图片从 Riot 的资源 CDN 下载，不消耗该 Developer API 调用额度。因此一次完整同步正常只占用一次 Riot API 请求。若服务器返回 HTTP 429，脚本会完整遵守响应中的 `Retry-After` 后再重试。

## 使用方法

同步元数据并下载图片：

```bash
.venv/bin/python sync_cards.py
```

只同步元数据：

```bash
.venv/bin/python sync_cards.py --skip-images
```

强制重新下载已有图片：

```bash
.venv/bin/python sync_cards.py --force-images
```

使用其他配置文件：

```bash
.venv/bin/python sync_cards.py --config /path/to/config.toml
```

## 输出内容

默认输出到 `data/`：

```text
data/
├── riftbound_cards.json
├── unmatched_cn_cards.json
├── ambiguous_cn_cards.json
├── sync_report.json
└── images/
    ├── en/<SET>/
    └── zh-CN/<SET>/
```

### `riftbound_cards.json`

保留 Riot `RiftboundContentDTO` 的顶层结构，并在匹配成功的卡牌中加入：

```json
{
  "localizations": {
    "zh-CN": {
      "name": "遗弃",
      "description": "无效化一个法术……",
      "flavorText": "",
      "image": {
        "frontURL": "https://...",
        "frontLocalPath": "images/zh-CN/UNL/34674-front.webp"
      }
    }
  }
}
```

英文图片本地路径写入 Riot 卡牌原有的 `art.localPath`。

### 未匹配和歧义记录

- `unmatched_cn_cards.json`：中国官网存在、但 Riot 主数据中没有对应项的记录。
- `ambiguous_cn_cards.json`：存在多个候选项，脚本无法安全判断的记录。

脚本不会猜测合并这些记录。它们的中文图片仍会下载并在诊断文件中记录本地路径。

## 测试

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## 数据源说明

- 主数据：Riot Developer API `/riftbound/content/v1/contents`
- 简中补充：中国大陆官网图鉴 `/xcx/card/searchCardCraftWeb`

中国大陆官网接口不是公开文档化 API，字段和请求方式未来可能变化。同步失败时应先检查 `sync_report.json`、控制台错误和两个数据源当前的响应。

## 免责声明

Riftbound Card Sync is not endorsed by Riot Games and does not reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games and all associated properties are trademarks or registered trademarks of Riot Games, Inc.
