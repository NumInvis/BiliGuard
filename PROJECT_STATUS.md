# 莫宁宁的币插件 - 项目现状与规范分析报告

## 一、项目基本信息

| 项目 | 内容 |
|------|------|
| **插件名称** | astrbot_plugin_monningsignin |
| **版本** | v2.0.0 |
| **作者** | 鬼神莫能窥 |
| **位置** | `/root/ai/astrbot/data/plugins/astrbot_plugin_monningsignin/` |
| **Git状态** | 无Git仓库（裸目录） |
| **主文件** | `main.py` (122KB, ~2900行) |
| **数据库** | `data/signin.db` (532KB, 生产数据) |
| **备份文件** | `main.py.backup`, `main.py.bak2`, `restore_main.py` |

---

## 二、功能模块清单（现有全部保留）

| 模块 | 文件 | 核心命令 | 状态 |
|------|------|---------|------|
| **签到系统** | `signin_service.py` | `/签到` | 可用，有竞态 |
| **银行系统** | `bank_service.py` | `/银行`, `/存款`, `/取款` | 可用，有竞态 |
| **商店系统** | `shop_service.py` | `/商店`, `/购买`, `/使用` | 可用，有竞态 |
| **占卜系统** | `shop_service.py` | `/占卜`, `/Allin` | 可用 |
| **股票系统** | `stock_service.py` | `/股市`, `/买入`, `/卖出`, `/持仓`, `/k线` | 可用，有竞态 |
| **税收系统** | `tax_service.py` | `/税收`, `/经济` | 可用，有严重竞态 |
| **工作系统** | `work_service.py` | `/找工作`, `/应聘`, `/领工资` | 可用，有竞态 |
| **结社系统** | `society_service.py` | `/结社`, `/加入结社` | 可用，有竞态 |
| **成就系统** | `achievement_service.py` | `/成就`, `/授予成就` | 可用，有bug |
| **好感度系统** | `favor_system.py` | `/好感度`, `/赠送` | 可用 |
| **慈善系统** | `charity_service.py` | `/慈善` | 可用 |
| **管理员系统** | `admin_service.py` | `/新赛季`, `/admin` | 可用，有崩溃风险 |
| **公告系统** | `announcement_service.py` | `/发布公告` | **不可用**（表未创建） |
| **帮助系统** | `help_commands.py` | `/签到帮助` | **死代码**（main.py中复制了一份） |
| **LLM集成** | `main.py` | 自动注入好感度信息 | 可用，有安全风险 |

---

## 三、AstrBot规范符合性检查

### 3.1 插件基础结构

| 规范项 | AstrBot要求 | 当前状态 | 问题 |
|--------|-------------|---------|------|
| **继承Star** | `class Plugin(Star)` | 符合 | `class EconomyPlugin(Star)` |
| **构造函数** | `__init__(self, context: Context)` | 部分符合 | 缺少 `config: AstrBotConfig` 参数 |
| **初始化方法** | `async def initialize(self)` | **不符合** | 未实现，后台任务在`__init__`中启动 |
| **销毁方法** | `async def terminate(self)` | **不符合** | 未实现，后台任务无法清理 |
| **注册装饰器** | `@register(...)` | 符合 | 已使用 |

### 3.2 配置系统

| 规范项 | AstrBot要求 | 当前状态 | 问题 |
|--------|-------------|---------|------|
| **配置文件** | `_conf_schema.json` | **不存在** | 所有配置硬编码在 `config.py` |
| **配置读取** | 自动传入 `__init__` | **不符合** | `from config import CONFIG` 硬编码导入 |
| **动态配置** | `config.save_config()` | **不符合** | 运行时正则修改 `config.py` 源文件 |
| **WebUI配置** | 自动渲染 | **不支持** | 无 `_conf_schema.json`，无法在WebUI配置 |

### 3.3 命令系统

| 规范项 | AstrBot要求 | 当前状态 | 问题 |
|--------|-------------|---------|------|
| **命令注册** | `@filter.command("name")` | 符合 | 已使用 |
| **命令别名** | `alias={...}` | 未使用 | 大量命令无别名，用户体验差 |
| **命令参数** | AstrBot自动解析 | **不符合** | 全部手动 `parts = message_str.split()` |
| **指令组** | `@filter.command_group("name")` | **未使用** | 所有命令平铺，无组织结构 |
| **权限控制** | `@filter.permission_type(filter.PermissionType.ADMIN)` | **不符合** | 手动检查 `user_id in CONFIG.ADMIN_IDS` |

### 3.4 数据存储

| 规范项 | AstrBot要求 | 当前状态 | 问题 |
|--------|-------------|---------|------|
| **数据目录** | `StarTools.get_data_dir("plugin_name")` | **不符合** | 使用 `os.path.join(os.path.dirname(__file__), "data", ...)` |
| **KV存储** | `self.put_kv_data()` / `self.get_kv_data()` | **未使用** | 全部使用SQLite |
| **大文件** | `data/plugin_data/{plugin_name}/` | **不符合** | 数据放在插件目录下 |
| **数据库路径** | 规范路径 | **不符合** | `data/signin.db` 在插件目录内 |

### 3.5 消息发送

| 规范项 | AstrBot要求 | 当前状态 | 问题 |
|--------|-------------|---------|------|
| **被动消息** | `yield event.plain_result()` | 符合 | 已使用 |
| **主动消息** | `self.context.send_message(umo, chain)` | 未使用 | 无主动消息需求 |
| **富媒体** | `event.chain_result([...])` | 未使用 | 全部纯文本 |
| **事件钩子发送** | `event.send()` | **不符合** | `on_llm_response` 中使用 `yield`（应使用 `event.send()`） |

### 3.6 事件钩子

| 规范项 | AstrBot要求 | 当前状态 | 问题 |
|--------|-------------|---------|------|
| **LLM请求钩子** | `@filter.on_llm_request()` | 符合 | 已使用 |
| **LLM响应钩子** | `@filter.on_llm_response()` | 符合 | 已使用 |
| **消息装饰钩子** | `@filter.on_decorating_result()` | 未使用 | 无需求 |

### 3.7 后台任务

| 规范项 | AstrBot要求 | 当前状态 | 问题 |
|--------|-------------|---------|------|
| **任务启动** | 在 `initialize()` 中启动 | **不符合** | 在 `__init__` 中用 `asyncio.create_task` |
| **任务引用** | 保存task引用 | **不符合** | 无引用，异常被静默吞掉 |
| **任务清理** | 在 `terminate()` 中取消 | **不符合** | 无 `terminate()` 方法 |

---

## 四、代码质量问题汇总

### 4.1 致命问题（会导致崩溃或数据损坏）

| # | 问题 | 文件位置 | 影响 |
|---|------|---------|------|
| 1 | `/新赛季` 调用不存在方法 `_grant_achievement` | `main.py:888` | **命令崩溃** |
| 2 | 运行时修改 `config.py` 源文件 | `main.py:893-1046` | **配置损坏** |
| 3 | 签到竞态（重复签到） | `signin_service.py:30-103` | **重复发奖** |
| 4 | 银行存取款竞态（可透支） | `bank_service.py:36-210` | **负余额** |
| 5 | 税收分红竞态（超发） | `tax_service.py:109-139` | **奖池负数** |
| 6 | 转账非原子+自动创建垃圾账户 | `main.py:1139-1149` | **资金丢失/垃圾账户** |
| 7 | 商店购买竞态（超限额） | `shop_service.py:35-89` | **超额购买** |
| 8 | 股票交易竞态（价格操纵） | `stock_service.py:162-316` | **价格异常** |
| 9 | LLM正则误触发经济操作 | `main.py:1849-1939` | **误扣资金** |
| 10 | `announcements` 表未创建 | `main.py:61-291` | **公告功能崩溃** |

### 4.2 高危问题

| # | 问题 | 文件位置 | 影响 |
|---|------|---------|------|
| 11 | N+1查询性能灾难 | `main.py:410-421`, `tax_service.py:141-151` | **严重性能问题** |
| 12 | 裸 `except:` 捕获所有异常 | 全项目20+处 | **调试困难/吞掉系统异常** |
| 13 | `SELECT *` 硬编码列索引 | `main.py:345-365`, 多个service | **schema变更后数据错位** |
| 14 | 硬编码敏感凭证 | `config.py:141-145` | **安全风险** |
| 15 | 时区问题（无时区信息） | 全项目 | **跨天判断错误** |
| 16 | `help_commands.py` 死代码 | `help_commands.py` | **维护困难** |
| 17 | 重复代码遍布全项目 | 8+个service | **维护困难** |
| 18 | 后台任务无引用 | `stock_service.py:42-44` | **孤儿任务/内存泄漏** |

### 4.3 中等问题

| # | 问题 | 文件位置 |
|---|------|---------|
| 19 | 塔罗牌效果处理冗长 | `main.py:577-758` |
| 20 | `cmd_signin` 函数超280行 | `main.py:551-758` |
| 21 | 好感度计算公式不合理 | `main.py:1082-1086` |
| 22 | 成就配置错误（`rich_colorful`标记为purple） | `achievements.py:32` |
| 23 | 商店商品名未做Python转义 | `main.py:969` |
| 24 | 浮动精度损失 | 多处 |
| 25 | 管理员检查重复6+次 | `main.py` 多处 |
| 26 | `on_message` 空操作但加DB开销 | `main.py:1743-1753` |

---

## 五、数据文件现状

### 5.1 文件列表

```
astrbot_plugin_monningsignin/
├── main.py                    # 主入口 (122KB)
├── main.py.backup             # 旧版本备份 (106KB)
├── main.py.bak2               # 同期备份 (122KB)
├── restore_main.py            # 不完整恢复脚本 (16KB)
├── config.py                  # 硬编码配置 (9.6KB)
├── metadata.yaml              # 插件元数据
├── achievements.py            # 成就定义
├── db_manager.py              # 数据库管理（与main.py中重复定义）
├── db_schema.py               # 表结构定义（未实际使用）
├── utils.py                   # 工具函数（各service未导入）
├── fix_emojis.py              # 一次性危险脚本
├── help_commands.py           # 死代码
├── signin_service.py          # 签到服务
├── bank_service.py            # 银行服务
├── shop_service.py            # 商店服务
├── stock_service.py           # 股票服务
├── tax_service.py             # 税收服务
├── work_service.py            # 工作服务
├── society_service.py         # 结社服务
├── achievement_service.py     # 成就服务
├── favor_system.py            # 好感度系统
├── charity_service.py         # 慈善服务
├── admin_service.py           # 管理员服务
├── announcement_service.py    # 公告服务
├── grant_cycle_breaker.py     # 特殊成就脚本
├── grant_pioneer.py           # 特殊成就脚本
├── data/
│   ├── signin.db              # 生产数据库 (532KB)
│   └── economy.db             # 旧版残留 (12KB)
└── __pycache__/               # Python缓存
```

### 5.2 数据库表结构现状

| 表名 | 说明 | 状态 |
|------|------|------|
| `users` | 用户基础信息 | 正常 |
| `user_info` | 用户昵称 | 正常 |
| `tax_pool` | 税收池 | 正常 |
| `economy_history` | 经济历史 | 正常 |
| `inventory` | 背包 | 正常 |
| `purchase_log` | 购买日志 | 正常 |
| `lottery_log` | 占卜日志 | 正常 |
| `user_sign` | 签到记录 | 正常 |
| `user_daily_tarot` | 塔罗牌记录 | 正常 |
| `user_lottery_extra` | 额外占卜次数 | 正常 |
| `user_work` | 工作记录 | 正常 |
| `user_society` | 结社记录 | 正常 |
| `stock_prices` | 股票价格 | 正常 |
| `stock_holdings` | 股票持仓 | 正常 |
| `user_achievements` | 成就记录 | 正常 |
| `achievement_bonuses` | 成就加成 | 正常 |
| `user_relationship` | 用户关系描述 | 正常 |
| `announcements` | **公告表** | **未创建** |

---

## 六、与优秀插件对比分析

### 6.1 对比 `astrbot_plugin_qqadmin`（507行主文件）

| 维度 | qqadmin（优秀示例） | moning（当前） |
|------|-------------------|---------------|
| **主文件长度** | 507行 | 2896行 |
| **__init__** | 仅初始化，无业务逻辑 | 定义DBManager、注册命令 |
| **initialize()** | 有，启动后台任务 | **无** |
| **terminate()** | 有，清理资源 | **无** |
| **命令处理** | 委托给handle类 | 全部在主文件 |
| **配置系统** | `_conf_schema.json` + `AstrBotConfig` | **硬编码config.py** |
| **权限控制** | `@perm_required` 装饰器 | **手动检查** |
| **数据库** | 封装在data.py | 散落各处 |
| **数据目录** | `StarTools.get_data_dir()` | **插件目录内** |

### 6.2 对比 `astrbot_plugin_pokepro`（123行主文件）

| 维度 | pokepro | moning |
|------|---------|--------|
| **主文件长度** | 123行 | 2896行 |
| **架构** | 主文件只做路由，业务在core/ | 所有业务在主文件 |
| **配置** | `_conf_schema.json` | **无** |
| **LLM Tool** | `@filter.llm_tool()` | **未使用**（虽然解析LLM输出） |

---

## 七、关键发现总结

### 7.1 架构层面
1. **主文件过大**：`main.py` 2896行，违反单一职责原则
2. **配置系统违规**：无 `_conf_schema.json`，硬编码配置，运行时改源文件
3. **生命周期管理缺失**：无 `initialize()` / `terminate()`
4. **数据目录不规范**：未使用 `StarTools.get_data_dir()`

### 7.2 安全层面
1. **竞态条件泛滥**：13个经济操作点全部存在竞态
2. **LLM误触发**：正则解析可能误操作资金
3. **硬编码敏感信息**：管理员ID、密码明文存储
4. **自动创建账户**：转账可为任意字符串创建用户

### 7.3 质量层面
1. **重复代码**：8+个service重复定义工具函数
2. **裸except**：20+处，吞掉所有异常
3. **SELECT ***：依赖硬编码列索引，schema变更即崩溃
4. **死代码**：`help_commands.py` 完全未被使用

### 7.4 功能层面
1. **公告功能不可用**：表未创建
2. **新赛季命令崩溃**：调用不存在方法
3. **低保加成未生效**：代码逻辑错误

---

## 八、修改原则

1. **零功能删除**：现有13个子系统全部保留
2. **规范优先**：优先符合AstrBot官方规范
3. **安全优先**：先修复竞态和安全漏洞
4. **渐进重构**：不一次性重写，分模块逐步迁移
5. **数据安全**：任何数据库变更前自动备份
