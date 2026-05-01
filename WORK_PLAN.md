# 莫宁宁的币 v2.5 重构工作计划

> **制定日期**: 2026-05-02
> **目标版本**: v2.5.0
> **核心原则**: 零功能删除，规范优先，安全优先，渐进重构

---

## 总体策略

采用"**先止血，后正骨，再强身**"的三阶段策略：

1. **Phase 1（止血）**: 修复所有致命Bug和安全漏洞，让系统稳定运行
2. **Phase 2（正骨）**: 按AstrBot规范重构架构，建立工程化基础
3. **Phase 3（强身）**: 在稳固基础上增强游戏性和新增功能

---

## Phase 1: 致命Bug修复（预计 3-5 天）

### 目标
修复所有会导致崩溃、数据损坏或安全漏洞的问题，确保系统稳定。

### Step 1.1: 建立Git版本控制

**目的**: 所有后续修改都有版本追溯能力

**操作清单**:
- [ ] `git init` 初始化仓库
- [ ] 创建 `.gitignore`（忽略 `__pycache__`, `*.db`, `archive/`）
- [ ] 创建 `archive/` 目录，移入 `main.py.backup`, `main.py.bak2`, `restore_main.py`
- [ ] 删除 `fix_emojis.py`（危险的一次性脚本）
- [ ] 提交初始版本：`git commit -m "init: v2.0.0 初始提交"`
- [ ] 创建 `dev` 分支用于开发

**文件变更**:
```
新增: .git/, .gitignore, archive/
删除: fix_emojis.py, main.py.backup, main.py.bak2, restore_main.py
```

**验收标准**: `git log` 显示初始提交，工作区干净

---

### Step 1.2: 修复 `/新赛季` 命令崩溃

**问题**: `main.py:888` 调用 `achievement_service._grant_achievement(db, uid, ...)`，但方法不存在

**修复方案**:
- [ ] 在 `achievement_service.py` 中新增 `grant_achievement_with_db(db, user_id, achievement_id)` 方法
- [ ] 修改 `main.py:888` 调用新方法

**代码变更**:
```python
# achievement_service.py 新增
async def grant_achievement_with_db(self, db, user_id: str, achievement_id: str) -> bool:
    """在已有数据库连接上授予成就"""
    # 检查是否已拥有
    cursor = await db.execute(
        "SELECT 1 FROM user_achievements WHERE user_id = ? AND achievement_id = ?",
        (user_id, achievement_id)
    )
    if await cursor.fetchone():
        return False
    
    await db.execute(
        "INSERT INTO user_achievements (user_id, achievement_id, obtain_time) VALUES (?, ?, ?)",
        (user_id, achievement_id, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
    )
    return True
```

**验收标准**: `/新赛季 密码` 完整执行不报错

---

### Step 1.3: 修复数据库竞态条件（核心安全修复）

**问题**: 所有经济操作都是"先查后改"，无事务保护

**修复方案**: 引入事务上下文管理器，逐步替换所有经济操作

#### 1.3.1 创建事务层

**文件**: `db_manager.py`（重构现有文件）

```python
import aiosqlite
from contextlib import asynccontextmanager

class DatabaseManager:
    def __init__(self, db_path: str):
        self.db_path = db_path
    
    @asynccontextmanager
    async def transaction(self):
        """事务上下文管理器"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                await db.commit()
            except Exception:
                await db.rollback()
                raise
    
    async def execute_atomic(self, sql: str, params: tuple = ()) -> int:
        """执行单条SQL并返回rowcount"""
        async with self.transaction() as db:
            cursor = await db.execute(sql, params)
            return cursor.rowcount
```

#### 1.3.2 逐个修复竞态点

| # | 操作 | 文件 | 修复方式 |
|---|------|------|---------|
| 1 | 签到 | `signin_service.py:30-103` | 使用 `INSERT OR IGNORE` 到 `user_sign` 表（user_id+date唯一约束） |
| 2 | 银行利息 | `bank_service.py:36-91` | 利息计算与更新放入同一事务 |
| 3 | 银行存款 | `bank_service.py:116-157` | `UPDATE users SET balance = balance - ?, bank_balance = bank_balance + ? WHERE balance >= ?` |
| 4 | 银行取款 | `bank_service.py:159-210` | 同上，原子检查余额 |
| 5 | 转账 | `main.py:1139-1149` | 同一事务内扣款+收款，收款方先SELECT验证存在性 |
| 6 | 商店购买 | `shop_service.py:35-89` | 事务内检查限额+扣款+记录日志 |
| 7 | 赠送礼物 | `main.py:2261-2303` | 事务内检查限额+扣款+记录 |
| 8 | 股票买入 | `stock_service.py:162-233` | 事务内查价+扣款+更新持仓+更新股价 |
| 9 | 股票卖出 | `stock_service.py:235-316` | 事务内查持仓+计算收入+更新余额+更新股价 |
| 10 | 税收分红 | `tax_service.py:109-139` | `UPDATE tax_pool SET claimed = claimed + ? WHERE claimed + ? <= bonus_pool` |
| 11 | 结社加入 | `society_service.py:53-89` | 事务内检查冷却+更新 |
| 12 | 工作应聘 | `work_service.py:27-75` | 事务内检查余额+扣款+创建工作记录 |
| 13 | 领取工资 | `work_service.py:116-179` | 事务内检查时间+更新+加钱 |

**验收标准**: 并发执行 `/签到` ×10 次，不重复发奖；并发 `/存款 100` ×10 次，余额正确

---

### Step 1.4: 停止运行时修改 `config.py`

**问题**: `/admin shop` 命令用正则修改Python源文件

**修复方案**:
- [ ] 创建 `settings.json` 文件存储动态配置（商品列表、赛季信息）
- [ ] 创建 `settings_manager.py` 管理配置读写
- [ ] 修改 `/admin shop add/remove/edit` 命令操作 `settings.json`
- [ ] `config.py` 改为只读基准配置

**settings.json 结构**:
```json
{
    "current_season": 1,
    "shop_items": {
        "占卜券": {"price": 10, "daily_limit": 10, "desc": "..."},
        "...": "..."
    },
    "season_password": "moningningning",
    "admin_ids": ["1312857963"]
}
```

**验收标准**: `/admin shop add 测试 100 1 描述` 后 `settings.json` 更新，重启后生效，`config.py` 不被修改

---

### Step 1.5: 修复 `announcements` 表未创建

**问题**: `announcement_service.py` 定义了表但 `main.py` 的 `DBManager.init()` 遗漏

**修复方案**:
- [ ] 在 `main.py` 的 `DBManager.init()` 中添加 `announcements` 表创建SQL
- [ ] 保持 `AnnouncementService` 不变

**SQL**:
```sql
CREATE TABLE IF NOT EXISTS announcements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT,
    content TEXT,
    publish_time TEXT,
    publisher_id TEXT
)
```

**验收标准**: 首次使用 `/发布公告` 不报错

---

### Step 1.6: 修复 `help_commands.py` 死代码

**问题**: `main.py` 复制了帮助文本，`help_commands.py` 完全未被使用

**修复方案**:
- [ ] 删除 `main.py` 中的 `cmd_signin_help` 和 `cmd_advanced_signin_help` 实现
- [ ] 在 `main.py` 中导入 `HelpCommands`
- [ ] 命令处理器委托给 `self.help_commands`

**验收标准**: 修改 `help_commands.py` 后重启生效，无需改 `main.py`

---

### Step 1.7: LLM响应安全加固

**问题**: LLM解释命令格式时可能误触发经济操作

**修复方案**:
- [ ] 在 `favor_system.py` 的 prompt 中增加严格指令："只在明确决定奖励/惩罚时使用格式，解释规则时不输出"
- [ ] 在 `main.py` 的 `on_llm_response` 中增加操作上限（单次不超过总资产1%）
- [ ] `relationship_desc` 限制4个汉字以内

**验收标准**: LLM解释 `[扣除星声:100]` 用法时不触发实际扣除

---

### Step 1.8: 代码质量基础修复

#### 1.8.1 替换裸 `except:`

**清单**（20+处）:
- [ ] `main.py:355, 474, 488, 738, 1269, 1400, 1512, 1776, 1976, 2006, 2064, 2124, 2177, 2231, 2563, 2597, 2663, 2724`
- [ ] `signin_service.py:51`
- [ ] `announcement_service.py:104`

**替换为**:
```python
except (ValueError, TypeError, aiosqlite.Error) as e:
    logger.error(f"操作失败: {e}")
```

#### 1.8.2 替换 `SELECT *`

**清单**:
- [ ] `main.py:345-365` (`_get_user`)
- [ ] `signin_service.py:120-165` (`_get_user`)
- [ ] `tax_service.py:188-233` (`_get_user`)
- [ ] `admin_service.py`

**替换为显式列名**:
```python
# 原来
cursor = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
row = await cursor.fetchone()
# 现在
cursor = await db.execute(
    "SELECT user_id, balance, bank_balance, last_signin_date, consecutive_days, bank_last_date, favor_value FROM users WHERE user_id = ?",
    (user_id,)
)
```

#### 1.8.3 统一工具函数导入

**清单**（8个service文件重复定义）:
- [ ] `bank_service.py` - 删除本地 `today_str()`, `format_num()`，从 `utils.py` 导入
- [ ] `shop_service.py` - 同上
- [ ] `stock_service.py` - 同上
- [ ] `tax_service.py` - 同上
- [ ] `work_service.py` - 同上
- [ ] `society_service.py` - 同上
- [ ] `charity_service.py` - 同上
- [ ] `admin_service.py` - 同上

#### 1.8.4 时区统一

**方案**:
- [ ] 所有 `datetime.now()` 改为 `datetime.now(timezone.utc)`
- [ ] 数据库统一存储UTC时间
- [ ] 展示时转换到本地时区（如果需要）

**验收标准**: `grep -r "datetime.now()" --include="*.py" .` 无结果（除 `timezone.utc` 版本外）

---

## Phase 2: AstrBot规范重构（预计 5-7 天）

### 目标
将插件从"自定义架构"迁移到完全符合AstrBot官方规范的架构。

### Step 2.1: 配置系统重构

#### 2.1.1 创建 `_conf_schema.json`

**文件**: `_conf_schema.json`（插件根目录）

将 `config.py` 中的可配置项提取到schema：

```json
{
    "admin_ids": {
        "description": "管理员QQ号列表",
        "type": "list",
        "default": ["1312857963"]
    },
    "season_password": {
        "description": "赛季重置密码",
        "type": "string",
        "default": "moningningning"
    },
    "base_signin_reward": {
        "description": "基础签到奖励",
        "type": "int",
        "default": 10
    },
    "bank_normal_rate": {
        "description": "银行普通利率",
        "type": "float",
        "default": 0.01
    },
    "bank_vip_rate": {
        "description": "银行VIP利率",
        "type": "float",
        "default": 0.015
    },
    "stock_fee": {
        "description": "股票交易手续费",
        "type": "float",
        "default": 0.001
    },
    "lottery_limit": {
        "description": "每日占卜次数限制",
        "type": "int",
        "default": 6
    },
    "current_season": {
        "description": "当前赛季",
        "type": "int",
        "default": 1
    },
    "shop_items": {
        "description": "商店商品配置",
        "type": "dict",
        "default": {
            "占卜券": {"price": 10, "daily_limit": 10, "desc": "让卜灵给你占一卦吧！"},
            "莫塔里贵宾卡": {"price": 8888, "daily_limit": 1, "desc": "银行日1.5%，取星声免手续费"},
            "...": "..."
        }
    }
}
```

#### 2.1.2 修改插件类构造函数

**文件**: `main.py`

```python
from astrbot.core.config.astrbot_config import AstrBotConfig

class EconomyPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        # 不再硬编码导入 config.py
```

#### 2.1.3 迁移 `config.py` 到schema

- [ ] 将所有 `CONFIG.XXX` 引用改为 `self.config['xxx']`
- [ ] `config.py` 保留为常量定义（税率表、塔罗牌等不变配置）
- [ ] 动态配置（商品、赛季、密码）全部移到 `_conf_schema.json`

**验收标准**: 在AstrBot WebUI中可以看到插件配置面板

---

### Step 2.2: 生命周期管理

#### 2.2.1 实现 `initialize()`

**文件**: `main.py`

```python
async def initialize(self):
    """插件初始化"""
    # 获取规范数据目录
    from astrbot.core.star.star_tools import StarTools
    self.plugin_data_dir = StarTools.get_data_dir("astrbot_plugin_monningsignin")
    self.db_path = self.plugin_data_dir / "signin.db"
    
    # 初始化数据库
    self.db_manager = DatabaseManager(str(self.db_path))
    await self.db_manager.init()
    
    # 初始化各服务
    self.signin_service = SigninService(self.db_manager, self.config)
    self.bank_service = BankService(self.db_manager, self.config)
    # ... 其他服务
    
    # 启动后台任务（保存引用）
    self._stock_update_task = asyncio.create_task(self.stock_service.start_price_updater())
    self._market_sentiment_task = asyncio.create_task(self.stock_service.start_sentiment_updater())
```

#### 2.2.2 实现 `terminate()`

```python
async def terminate(self):
    """插件卸载时清理"""
    # 取消后台任务
    if hasattr(self, '_stock_update_task'):
        self._stock_update_task.cancel()
    if hasattr(self, '_market_sentiment_task'):
        self._market_sentiment_task.cancel()
    
    # 关闭数据库连接（如果有连接池）
    await self.db_manager.close()
    
    logger.info("莫宁宁的币插件已卸载")
```

#### 2.2.3 规范数据目录

**变更**:
- [ ] 数据库路径从 `data/signin.db` 改为 `data/plugin_data/astrbot_plugin_monningsignin/signin.db`
- [ ] 使用 `StarTools.get_data_dir()` 获取路径
- [ ] 保留旧数据库迁移逻辑（如果旧数据库存在则迁移）

**验收标准**: 插件数据存储在规范目录，旧数据自动迁移

---

### Step 2.3: 命令系统重构

#### 2.3.1 使用指令组组织命令

**当前问题**: 所有命令平铺，无组织结构

**重构方案**:

```python
@filter.command_group("银行")
def bank_group(self):
    pass

@bank_group.command("存款", alias={"存"})
async def cmd_deposit(self, event: AstrMessageEvent, amount: int):
    '''存款 <金额>'''
    # ...

@bank_group.command("取款", alias={"取", "提取"})
async def cmd_withdraw(self, event: AstrMessageEvent, amount: int):
    '''取款 <金额>'''
    # ...

@filter.command_group("股票")
def stock_group(self):
    pass

@stock_group.command("买入", alias={"买"})
async def cmd_buy_stock(self, event: AstrMessageEvent, stock_name: str, quantity: int):
    '''买入 <股票名> <数量>'''
    # ...
```

#### 2.3.2 使用AstrBot参数解析

**当前问题**:
```python
# 当前：手动解析
parts = message_str.split()
amount = int(parts[-1])  # 容易出错
```

**重构为**:
```python
# 重构后：AstrBot自动解析
@filter.command("转账")
async def cmd_transfer(self, event: AstrMessageEvent, target_id: str, amount: int):
    '''转账 <目标用户ID> <金额>'''
    # AstrBot自动将参数传入
```

**需要重构的命令**:
- [ ] `/存款 <金额>` → `cmd_deposit(self, event, amount: int)`
- [ ] `/取款 <金额>` → `cmd_withdraw(self, event, amount: int)`
- [ ] `/转账 <目标> <金额>` → `cmd_transfer(self, event, target: str, amount: int)`
- [ ] `/买入 <股票> <数量>` → `cmd_buy_stock(self, event, stock: str, quantity: int)`
- [ ] `/卖出 <股票> <数量>` → `cmd_sell_stock(self, event, stock: str, quantity: int)`
- [ ] `/应聘 <工作名>` → `cmd_apply_work(self, event, work_name: str)`
- [ ] `/加入结社 <结社名>` → `cmd_join_society(self, event, society: str)`
- [ ] `/赠送 <物品> <数量>` → `cmd_gift(self, event, item: str, quantity: int)`

**保留手动解析的命令**（参数复杂，不适合自动解析）:
- `/admin shop add/remove/edit`（子命令模式）
- `/使用`（需要根据物品类型不同处理）

#### 2.3.3 使用权限装饰器

**当前问题**:
```python
if user_id not in CONFIG.ADMIN_IDS:
    yield event.plain_result("❌ 权限不足！")
    return
```

**重构为**:
```python
@filter.permission_type(filter.PermissionType.ADMIN)
@filter.command("授予成就")
async def cmd_grant_achievement(self, event: AstrMessageEvent, target_id: str, achievement_id: str):
    '''授予成就 <用户ID> <成就ID>'''
    # ...
```

**需要替换的权限检查点**:
- [ ] `/授予成就` → `@filter.permission_type(filter.PermissionType.ADMIN)`
- [ ] `/重置签到` → `@filter.permission_type(filter.PermissionType.ADMIN)`
- [ ] `/新赛季` → `@filter.permission_type(filter.PermissionType.ADMIN)`
- [ ] `/admin` 系列 → `@filter.permission_type(filter.PermissionType.ADMIN)`

**验收标准**: `/help` 显示指令组树形结构，管理员命令自动拦截非管理员

---

### Step 2.4: 服务层重构

#### 2.4.1 提取公共方法到 `db_manager.py`

**当前问题**: `_get_user`, `_get_user_asset`, `today_str`, `format_num` 在多个service中重复定义

**重构方案**:
- [ ] 在 `db_manager.py` 中实现统一的 `_get_user(db, user_id)`
- [ ] 在 `db_manager.py` 中实现统一的 `_get_user_asset(db, user_id)`
- [ ] 所有service导入使用，删除本地重复定义

#### 2.4.2 主文件瘦身

**目标**: 将 `main.py` 从 2896 行压缩到 500 行以内

**策略**:
- [ ] 所有命令处理器只保留路由逻辑，业务逻辑委托给service
- [ ] 数据库初始化逻辑移到 `db_manager.py`
- [ ] 消息格式化辅助函数移到 `utils.py`
- [ ] 帮助文本完全由 `help_commands.py` 提供

**重构后主文件结构**:
```python
class EconomyPlugin(Star):
    def __init__(self, context, config): ...
    async def initialize(self): ...
    async def terminate(self): ...
    
    # 事件钩子
    @filter.on_llm_request()
    async def on_llm_request(self, event, req): ...
    
    @filter.on_llm_response()
    async def on_llm_response(self, event, resp): ...
    
    # 指令组：签到
    @filter.command_group("签到")
    def signin_group(self): pass
    
    @signin_group.command("签到")
    async def cmd_signin(self, event): ...
    
    # 指令组：银行
    @filter.command_group("银行")
    def bank_group(self): pass
    
    @bank_group.command("存款")
    async def cmd_deposit(self, event, amount: int): ...
    
    # ... 其他指令组
```

**验收标准**: `main.py` 行数 < 500，所有命令都委托给service

---

### Step 2.5: 事件钩子规范修复

#### 2.5.1 修复 `on_llm_response`

**当前问题**:
```python
# 当前：使用 yield（不正确）
yield event.send(f"已扣除 {actual_penalty} 星声")
```

**修复为**:
```python
# 修复后：使用 event.send()
await event.send(f"已扣除 {actual_penalty} 星声")
```

**原因**: 事件钩子不是命令处理器，不能使用 `yield`

#### 2.5.2 增加 `on_decorating_result` 钩子（可选增强）

```python
@filter.on_decorating_result()
async def on_decorating_result(self, event: AstrMessageEvent):
    """在消息发送前添加经济系统水印"""
    result = event.get_result()
    chain = result.chain
    # 可选：在消息末尾添加当前赛季信息
```

---

## Phase 3: 游戏性增强（预计 7-10 天）

### 原则
- 所有现有功能保留
- 新增功能独立为模块，不影响现有代码
- 使用AstrBot规范实现新功能

### Step 3.1: 签到系统增强

#### 3.1.1 补签卡
- [ ] 新增商品 "补签卡" 到商店
- [ ] 断签时检测背包中是否有补签卡
- [ ] 有则提示 `/补签` 恢复连签
- [ ] 新表 `user_rescue_cards` 或直接用 `inventory`

#### 3.1.2 连签保护
- [ ] 连续签到≥7天，断签保留50%连签数
- [ ] 连续签到≥30天，断签保留70%连签数

#### 3.1.3 签到暴击
- [ ] 5%概率暴击，奖励2-5倍

#### 3.1.4 塔罗牌保底
- [ ] 新表 `user_tarot_streak` 记录连续负面牌
- [ ] 连续7天负面牌，第8天强制正面

### Step 3.2: 银行系统增强

#### 3.2.1 定期存款
- [ ] 新命令 `/定期存款 <金额> <天数>`
- [ ] 新表 `user_time_deposits`
- [ ] 到期 `/领取定期`

#### 3.2.2 银行贷款
- [ ] 新命令 `/贷款 <金额>`, `/还款 <金额>`
- [ ] 新表 `user_loans`
- [ ] 逾期惩罚机制

#### 3.2.3 银行等级
- [ ] 新增商品 "莫塔里黑卡"
- [ ] `/银行` 显示等级和利率加成

### Step 3.3: 股票系统增强

#### 3.3.1 股市事件
- [ ] 每30分钟随机触发事件
- [ ] 新表 `stock_events`
- [ ] `/今日事件` 查看

#### 3.3.2 做空机制
- [ ] 新命令 `/做空`, `/平仓`
- [ ] 新表 `user_short_positions`

#### 3.3.3 股票分红
- [ ] 每周日自动分红
- [ ] 除权机制

#### 3.3.4 涨停跌停
- [ ] 单日涨跌幅限制 ±20%

### Step 3.4: 新系统引入

#### 3.4.1 日常任务系统
- [ ] 新增 `quest_service.py`
- [ ] 每日3个随机任务
- [ ] 新表 `user_daily_quests`

#### 3.4.2 全局事件系统
- [ ] 新增 `event_service.py`
- [ ] 每日随机全局事件（牛市/危机/通胀等）
- [ ] 影响全服经济参数

#### 3.4.3 PvP轻量系统
- [ ] 新增 `pvp_service.py`
- [ ] `/猜大小`, `/抽奖`
- [ ] 新表 `pvp_bets`

---

## Phase 4: 测试与优化（预计 3-5 天）

### Step 4.1: 单元测试

**新增目录**: `tests/`

| 测试文件 | 测试内容 |
|---------|---------|
| `test_signin.py` | 签到、连签、暴击、补签、竞态 |
| `test_bank.py` | 存款、取款、定期、贷款、利息 |
| `test_stock.py` | 买入、卖出、分红、做空、涨停 |
| `test_tax.py` | 收税、分红领取、竞态 |
| `test_concurrent.py` | 并发签到/转账/购买 |

### Step 4.2: 性能优化

- [ ] 所有 N+1 查询改为批量聚合SQL
- [ ] 添加缺失的数据库索引
- [ ] 实现简单的连接池（最多5个连接）

### Step 4.3: 文档

- [ ] `README.md` - 完整使用文档
- [ ] `CHANGELOG.md` - 版本变更记录
- [ ] 命令帮助文本完善

---

## 执行时间表

| 阶段 | 任务 | 预计时间 | 依赖 |
|------|------|---------|------|
| **Phase 1** | Git初始化 | 0.5天 | 无 |
| | 修复新赛季崩溃 | 0.5天 | Git |
| | 修复竞态条件 | 2天 | Git |
| | 停止运行时改config | 1天 | Git |
| | 修复公告表 | 0.5天 | Git |
| | 修复help死代码 | 0.5天 | Git |
| | LLM安全加固 | 0.5天 | Git |
| | 代码质量修复 | 1天 | Git |
| **Phase 2** | 配置系统重构 | 1.5天 | Phase 1 |
| | 生命周期管理 | 1天 | Phase 1 |
| | 命令系统重构 | 2天 | Phase 1 |
| | 服务层重构 | 2天 | Phase 1 |
| | 事件钩子规范 | 0.5天 | Phase 1 |
| **Phase 3** | 签到增强 | 1.5天 | Phase 2 |
| | 银行增强 | 1.5天 | Phase 2 |
| | 股票增强 | 2天 | Phase 2 |
| | 任务系统 | 1.5天 | Phase 2 |
| | 事件系统 | 1.5天 | Phase 2 |
| | PvP系统 | 1天 | Phase 2 |
| **Phase 4** | 单元测试 | 2天 | Phase 3 |
| | 性能优化 | 1天 | Phase 3 |
| | 文档 | 1天 | Phase 3 |

**总计预计**: 约 20-25 天（全职投入）

---

## 风险与应对

| 风险 | 可能性 | 影响 | 应对 |
|------|--------|------|------|
| 数据库迁移失败 | 中 | 高 | 任何修改前自动备份 `signin.db` |
| 竞态修复遗漏 | 中 | 高 | 编写并发测试验证 |
| 命令参数解析兼容性问题 | 低 | 中 | 保留旧解析方式作为fallback |
| 配置迁移导致旧配置丢失 | 低 | 中 | 从 `config.py` 自动导入旧配置 |
| 功能回归 | 中 | 中 | 每完成一个模块就测试该模块全部功能 |

---

## 验收标准汇总

### Phase 1 验收
- [ ] `git log` 有提交历史
- [ ] `/新赛季 密码` 完整执行不报错
- [ ] 并发 `/签到` ×10 不重复发奖
- [ ] 并发 `/存款 100` ×10 余额正确
- [ ] `/admin shop add` 修改 `settings.json` 不碰 `config.py`
- [ ] `/发布公告` 首次使用不报错
- [ ] 修改 `help_commands.py` 后重启生效
- [ ] LLM解释命令格式时不误触发
- [ ] `grep -r "except:" --include="*.py" .` 无裸except
- [ ] `grep -r "SELECT \*" --include="*.py" .` 无SELECT *

### Phase 2 验收
- [ ] WebUI能看到插件配置面板
- [ ] `main.py` 行数 < 500
- [ ] `/help` 显示指令组树形结构
- [ ] 管理员命令自动拦截非管理员
- [ ] 插件卸载后后台任务停止
- [ ] 数据存储在规范目录

### Phase 3 验收
- [ ] 补签卡可正常使用
- [ ] 定期存款到期自动计算本息
- [ ] 股票做空盈亏正确
- [ ] 日常任务自动刷新和完成检测
- [ ] 全局事件影响全服参数

### Phase 4 验收
- [ ] 所有单元测试通过
- [ ] 并发测试无负余额
- [ ] 排行榜查询时间 < 1秒（1000用户）
- [ ] README.md完整

---

## 下一步行动

等待用户审核此计划后，按Phase逐步执行。建议执行顺序：

1. **立即执行**: Phase 1 Step 1.1（Git初始化）+ Step 1.2（修复崩溃）
2. **优先执行**: Phase 1 Step 1.3（修复竞态）- 这是安全核心
3. **随后执行**: Phase 2（规范重构）- 建立长期可维护基础
4. **最后执行**: Phase 3（功能增强）- 在稳固基础上扩展

每个Step完成后提交一次Git，确保可追溯。
