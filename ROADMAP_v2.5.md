# 莫宁宁的币 v2.0 修改完善计划

> **目标**：在不简化任何现有逻辑的前提下，修复致命缺陷，建立版本控制，系统性增强游戏性。
> **原则**：现有所有功能（签到/银行/商店/股票/税收/好感度/工作/结社/成就/赛季/慈善/公告/LLM集成）全部保留并增强。

---

## Phase 0：版本控制与工程化（Day 1-2）

### Step 0.1 初始化Git仓库
**文件影响**：根目录新增 `.git/`, `.gitignore`
```bash
cd /root/ai/astrbot/data/plugins/astrbot_plugin_monningsignin
git init
cat > .gitignore << 'EOF'
# Database
data/*.db
data/*.db-journal
data/*.db-wal
data/*.db-shm

# Python
__pycache__/
*.py[cod]
*$py.class
*.so

# Backups
archive/
*.backup
*.bak*

# IDE
.vscode/
.idea/
*.swp
*.swo
EOF

# 归档旧备份
mkdir -p archive
mv main.py.backup main.py.bak2 restore_main.py archive/ 2>/dev/null || true

git add .
git commit -m "init: 莫宁宁的币 v2.0.0 初始提交

- 初始化git仓库
- 添加.gitignore
- 归档旧备份文件"
```

### Step 0.2 建立分支模型
```bash
# 主干分支用于稳定版本
git checkout -b main

# 开发分支
git checkout -b dev

# 后续所有修改在dev分支进行，测试稳定后合并到main并打tag
```

### Step 0.3 代码结构微调（不动业务逻辑，只移动文件）
**文件影响**：新增目录 `archive/`
- 将 `fix_emojis.py` 移入 `archive/`（一次性危险脚本，不应在生产目录）
- `restore_main.py` 已在archive中
- 提交：`git commit -m "chore: 归档一次性脚本"`

---

## Phase 1：致命Bug修复（Day 2-5）

> **原则**：只修复bug和安全问题，**不改变任何游戏逻辑和数值**。

### Step 1.1 修复 `/新赛季` 命令崩溃
**文件**：`main.py:888`, `achievement_service.py`
**问题**：调用 `self.achievement_service._grant_achievement(db, uid, ...)` 但方法不存在。
**修复方案**：
- 在 `achievement_service.py` 中新增公共方法：
```python
async def grant_achievement_with_db(self, db, user_id: str, achievement_id: str) -> bool:
    """在已有数据库连接上授予成就（用于赛季重置等批量操作）"""
    # ... 实现逻辑，使用传入的db而非新建连接
```
- 修改 `main.py:888` 调用此方法。

**验收标准**：`/新赛季 密码` 命令能完整执行，不抛 `AttributeError`。

### Step 1.2 建立数据库事务层（解决所有竞态条件）
**文件**：新增 `db_manager.py`（重构现有），影响 `main.py` 及所有 `*_service.py`
**问题**：当前每个操作都新建连接，无事务保护。
**修复方案**：
- `DatabaseManager` 增加 `transaction()` 上下文管理器：
```python
@asynccontextmanager
async def transaction(self):
    async with aiosqlite.connect(self.db_path) as db:
        await db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            await db.commit()
        except:
            await db.rollback()
            raise
```
- 所有"先查后改"的经济操作（签到、银行、转账、商店、股票、税收）统一使用 `transaction()`。

**逐项修复清单**：
- [ ] `signin_service.py:30-103` (`signin`) - 使用 `INSERT OR IGNORE` 到 `user_sign` 表做原子签到
- [ ] `bank_service.py:36-91` (`update_bank_interest`) - 利息计算与更新放入同一事务
- [ ] `bank_service.py:116-157` (`deposit`) - 余额检查与扣款原子化
- [ ] `bank_service.py:159-210` (`withdraw`) - 同上
- [ ] `main.py:1139-1149` (`cmd_transfer`) - 转账双方操作放入同一事务，收款方存在性校验
- [ ] `shop_service.py:35-89` (`buy_item`) - 限额检查与扣款原子化
- [ ] `main.py:2261-2303` (`cmd_gift`) - 同上
- [ ] `stock_service.py:162-233` (`buy_stock`) - 股价查询、扣款、持仓更新放入同一事务
- [ ] `stock_service.py:235-316` (`sell_stock`) - 同上
- [ ] `tax_service.py:109-139` (`claim_tax_bonus`) - 使用事务内 `UPDATE tax_pool SET claimed = claimed + ? WHERE claimed + ? <= bonus_pool`
- [ ] `society_service.py:53-89` (`join_society`) - 冷却检查与更新原子化
- [ ] `work_service.py:27-75` (`apply_work`) - 余额检查与扣款原子化
- [ ] `work_service.py:116-179` (`claim_salary`) - 时间检查与更新原子化

**验收标准**：并发执行 `/签到` ×10、`/存款 100` ×10 不会重复发奖或余额变负。

### Step 1.3 停止运行时修改 `config.py`
**文件**：`main.py:893-902,960-979,994-1005,1035-1046`, 新增 `settings.json`
**问题**：用正则修改Python源文件，无原子性、易损坏。
**修复方案**：
- 新建 `settings.json` 存储动态配置：
```json
{
    "current_season": 1,
    "shop_items": { ... },
    "season_password": "moningningning"
}
```
- `config.py` 改为只读基准配置，`SettingsManager` 类负责读写 `settings.json`。
- `/admin shop add/remove/edit` 命令改为修改 `settings.json`，重启后自动加载。
- 商品名做JSON转义处理（避免注入）。

**验收标准**：`/admin shop add 测试商品 100 1 描述` 后，`settings.json` 正确更新，重启后生效，config.py 不被修改。

### Step 1.4 修复 `announcements` 表未创建
**文件**：`main.py:61-291` (`DBManager.init`), `announcement_service.py`
**修复方案**：
- 在 `DBManager.init()` 中添加 `announcements` 表创建SQL（复制 `announcement_service.py:16-30` 的定义）。
- 保持 `AnnouncementService` 不变，确保兼容。

**验收标准**：首次使用 `/发布公告` 命令时不报 "no such table" 错误。

### Step 1.5 修复 `help_commands.py` 死代码
**文件**：`main.py:801-837`, `help_commands.py`
**修复方案**：
- 删除 `main.py` 中 `cmd_signin_help` 和 `cmd_advanced_signin_help` 的完整实现。
- 在 `main.py` 中导入 `HelpCommands` 并实例化：
```python
from help_commands import HelpCommands
# 在 __init__ 中
self.help_commands = HelpCommands()
```
- 在 `main.py` 的命令处理器中委托给 `self.help_commands`。

**验收标准**：修改 `help_commands.py` 中的文本后，重启生效，无需修改 `main.py`。

### Step 1.6 安全加固
**文件**：`main.py:1849-1939`, `favor_system.py:125-135`
**问题**：LLM正则解析可能误触发经济操作。
**修复方案**：
- 在 `favor_info` prompt 中增加严格指令："**注意：只有当你明确决定奖励或惩罚用户时，才使用以下格式。不要在解释规则时输出这些格式。**"
- 增加操作上限：单次LLM触发的扣除/奖励不超过用户总资产的1%（避免巨额误操作）。
- 增加 `relationship_desc` 长度校验（不超过4个汉字）。

**验收标准**：LLM解释 `[扣除星声:100]` 的用法时，不会实际触发扣除。

### Step 1.7 代码质量修复
**文件**：全项目
**清单**：
- [ ] 所有 `SELECT *` 改为显式列名（`main.py`, `signin_service.py`, `tax_service.py` 等）
- [ ] 所有裸 `except:` 改为 `except (ValueError, TypeError, aiosqlite.Error):`
- [ ] 统一从 `utils.py` 导入 `today_str()`, `now_str()`, `format_num()`, `mask_id()`，删除各service中的重复定义
- [ ] 提取公共的 `_get_user_asset` 到 `db_manager.py`，各service统一调用
- [ ] 新增 `@admin_only` 装饰器，替换 `main.py` 中6处重复的管理员检查
- [ ] 时区统一：所有 `datetime.now()` 改为 `datetime.now(timezone.utc)`，数据库存UTC时间，展示时转换

**验收标准**：`flake8` / `pylint` 无致命错误，裸except清零。

---

## Phase 2：核心系统游戏性增强（Week 2-3）

> **原则**：所有现有功能保留，只增加新机制和深度。

### Step 2.1 签到系统增强
**文件**：`signin_service.py`, `config.py`, `shop_service.py`

#### 2.1.1 新增商品：补签卡
```python
"补签卡": {"price": 200, "daily_limit": 1, "desc": "断签时使用，可恢复连续签到天数"}
```
- 背包中有补签卡时，断签后首次签到提示："检测到您昨日未签到，是否消耗1张补签卡恢复连签？发送 /补签 确认"
- 使用后 `consecutive_days` 按昨日连签数+1计算（而非从1重新开始）。

#### 2.1.2 连签保护机制
- 连续签到≥7天后，若断签：
  - 无补签卡：`consecutive_days = max(1, int(old_consecutive * 0.5))`（保留50%，而非归零）
  - 有补签卡：可选择补签保持连签
- 连续签到≥30天后，断签保留70%。

#### 2.1.3 签到暴击
- 每次签到有 5% 概率触发"暴击"，奖励变为 2~5 倍（随机）。
- 暴击时消息显示："🎉 暴击！今日签到获得 X 倍奖励！"

#### 2.1.4 塔罗牌保底机制
- 新增表 `user_tarot_streak` 记录连续负面牌次数。
- 连续 7 天抽到负面牌（balance_penalty/favor_value_penalty/stock_price_down/lose_job）后，第8天强制从正面牌池抽取。

**验收标准**：上述功能均可通过对应命令触发，数值计算正确。

### Step 2.2 银行系统增强
**文件**：`bank_service.py`, `config.py`, `shop_service.py`

#### 2.2.1 定期存款
```python
"定期存款期限": {
    "3天": {"rate": 0.02, "early_rate": 0.005},
    "7天": {"rate": 0.035, "early_rate": 0.005},
    "30天": {"rate": 0.05, "early_rate": 0.005}
}
```
- 新命令：`/定期存款 <金额> <天数>`
- 新表 `user_time_deposits`：
  ```sql
  CREATE TABLE user_time_deposits (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id TEXT,
      amount INTEGER,
      days INTEGER,
      start_date TEXT,
      end_date TEXT,
      status TEXT DEFAULT 'active'  -- active/claimed/early_withdrawn
  )
  ```
- 到期后 `/领取定期` 获得本息。提前取出按活期0.5%计息。
- 定期存款不计入日常银行利息计算（避免重复计息）。

#### 2.2.2 银行贷款
```python
"贷款配置": {
    "max_ratio": 0.3,  # 最高可贷总资产的30%
    "daily_rate": 0.001,  # 日利率0.1%
    "grace_period": 3,  # 宽限期3天
    "overdue_penalty": {"favor_per_day": 1, "asset_seizure": True}
}
```
- 新命令：`/贷款 <金额>`、`/还款 <金额>`、`/贷款状态`
- 新表 `user_loans`：
  ```sql
  CREATE TABLE user_loans (
      user_id TEXT PRIMARY KEY,
      principal INTEGER,
      interest_accrued INTEGER DEFAULT 0,
      start_date TEXT,
      due_date TEXT,
      status TEXT DEFAULT 'active'
  )
  ```
- 逾期每日扣1好感度，逾期7天后从银行余额/现金中强制扣除。

#### 2.2.3 银行等级体系
```python
"银行等级": {
    "普通": {"emoji": "🪙", "rate_bonus": 0},
    "VIP": {"emoji": "💎", "rate_bonus": 0.005, "requirement": "莫塔里贵宾卡"},
    "黑卡": {"emoji": "🖤", "rate_bonus": 0.01, "requirement": "莫塔里黑卡", "extra": "定期利率+0.5%"}
}
```
- 新增商品 "莫塔里黑卡"（价格 88888，永久有效）。
- `/银行` 命令显示当前等级和利率加成。
- 等级按背包中最高级银行卡决定。

#### 2.2.4 存款排行榜加成
- 每日结算时，银行存款 Top10 用户当日利率额外 +0.1%。
- `/银行排行` 显示当前存款Top10。

**验收标准**：定期存款到期计算正确，贷款逾期惩罚正常触发，银行等级自动识别。

### Step 2.3 商店系统增强
**文件**：`shop_service.py`, `config.py`

#### 2.3.1 新增商品
```python
"神秘礼盒": {"price": 100, "daily_limit": 3, "desc": "随机获得1-50星声、1-5好感值、1张占卜券或1张补签卡"},
"股票预测券": {"price": 500, "daily_limit": 1, "desc": "使用后显示某股票未来1小时涨跌概率"},
"幸运符": {"price": 50, "daily_limit": 5, "desc": "下次占卜保底3倍奖励"},
"转让契约": {"price": 1000, "daily_limit": 2, "desc": "可将一件背包物品转送给其他玩家"},
"时间胶囊": {"price": 500, "daily_limit": 1, "desc": "存储当前10%资产，7天后返还15%"},
"复活币": {"price": 2000, "daily_limit": 1, "desc": "被禁言时自动消耗解除（配合索拉里斯之心效果）"},
"莫塔里黑卡": {"price": 88888, "daily_limit": 1, "desc": "银行等级提升至黑卡"},
"季度通行证": {"price": 888, "daily_limit": 1, "desc": "本赛季每日签到额外+2星声"}
```

#### 2.3.2 商品使用逻辑
- **神秘礼盒**：`random.choice` 从奖池抽取，使用 `/使用 神秘礼盒`
- **股票预测券**：使用后生成随机提示（如"【菲比教会】未来1小时 65%概率上涨"），`/使用 股票预测券`
- **幸运符**：使用后设置 `user_lucky_charm` 标志，下次占卜时倍率保底为3（若随机值<3则取3）
- **转让契约**：`/使用 转让契约 <物品名> <数量> @用户`，扣除契约+物品，对方获得物品
- **时间胶囊**：使用后扣除500星声+当前余额10%，7日后 `/领取时间胶囊` 获得15%（基于存储时的本金）
- **复活币**：被动道具，被禁言时（若群管系统是莫宁宁）自动消耗并解除
- **季度通行证**：持有期间每日签到额外+2星声，赛季结束时失效

#### 2.3.3 好感度折扣
- 好感度等级影响商店价格（见2.6.1）。

**验收标准**：所有新商品可正常购买、使用、效果正确。

### Step 2.4 股票系统增强
**文件**：`stock_service.py`, `config.py`, 新增 `event_service.py`

#### 2.4.1 股市新闻/事件系统
- 每30分钟随机触发一个事件，影响特定股票或全行业：
```python
"股市事件": {
    "行业利好": {"effect": "up", "range": [0.05, 0.15], "target": "industry", "weight": 20},
    "公司丑闻": {"effect": "down", "range": [0.10, 0.30], "target": "single", "weight": 15},
    "黑天鹅": {"effect": "down", "range": [0.20, 0.40], "target": "all", "weight": 2},
    "政策利好": {"effect": "up", "range": [0.08, 0.20], "target": "all", "weight": 10},
    "收购传闻": {"effect": "up", "range": [0.15, 0.30], "target": "single", "weight": 5},
    "高管减持": {"effect": "down", "range": [0.05, 0.12], "target": "single", "weight": 8}
}
```
- 新表 `stock_events`：
  ```sql
  CREATE TABLE stock_events (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      event_type TEXT,
      target_stock TEXT,
      effect REAL,
      trigger_time TEXT,
      expire_time TEXT
  )
  ```
- `/股市` 命令显示当前活跃事件。
- 事件触发时向群聊发送公告（通过 `announcement_service`）。

#### 2.4.2 做空机制
- 新命令：`/做空 <股票名> <数量>`、`/平仓 <股票名> <数量>`
- 新表 `user_short_positions`：
  ```sql
  CREATE TABLE user_short_positions (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id TEXT,
      stock_name TEXT,
      quantity REAL,
      sell_price REAL,
      borrow_fee REAL DEFAULT 0.002,  # 日借券费0.2%
      start_time TEXT,
      status TEXT DEFAULT 'open'
  )
  ```
- 做空时：借入股票并立即卖出，获得现金。股价上涨则亏损，下跌则盈利。
- 每日扣除借券费（从现金余额）。
- 若股价上涨导致保证金不足（亏损>50%本金），强制平仓。

#### 2.4.3 股票分红
- 每周日 00:00 自动执行 `pay_dividend`：
  - 每家公司根据市值和波动率计算每股分红（0.1-2星声）
  - 股东按 `remaining * dividend_per_share` 获得分红
  - 分红后公司 `base_price` 下调相应比例（除权）
- `/分红记录` 查看历史分红。

#### 2.4.4 涨停跌停
- 单日涨跌幅限制 ±20%。
- 触发涨停时，买入订单排队；触发跌停时，卖出订单排队。
- 次交易日重新计算。

#### 2.4.5 IPO申购
- 管理员 `/ipo <公司名> <发行价> <总股本> <描述>` 发起IPO。
- 玩家 `/申购 <公司名> <金额>` 参与，冻结资金。
- 24小时后摇号分配（超额认购时按比例分配），未中签资金返还。
- 上市首日涨跌幅限制放宽至 ±50%。

#### 2.4.6 股东大会
- 持股 Top10 自动成为"董事会成员"。
- `/投票 <公司名> <选项>`：董事会可对修改公司描述、更换emoji进行投票。
- 持股>30%的玩家有一票否决权。

**验收标准**：事件正常触发并影响股价，做空盈亏计算正确，分红自动发放，IPO流程完整。

### Step 2.5 税收与慈善增强
**文件**：`tax_service.py`, `charity_service.py`, `config.py`

#### 2.5.1 税收可视化
- `/税收详情` 命令显示：
  ```
  📊 今日税收详情
  累计收税：XXXX 星声
  奖池余额：XXXX 星声
  已领取：XX 人 / XXXX 星声
  
  缴税榜：
  1. 用户A - 1000星声 (税率10%)
  2. 用户B - 900星声 (税率9%)
  ...
  ```

#### 2.5.2 慈善排行榜与抽奖
- `/慈善榜` 显示本周捐赠Top10。
- 每日 22:00 从当日捐赠者中抽取1人，返还双倍捐赠额（从奖池出）。

#### 2.5.3 负资产救助
- 新命令：`/申请救助`
- 条件：余额<0 且 从未申请过。
- 效果：获得500星声"重启资金"，终身限1次。
- 记录到 `user_rescue_log` 表。

**验收标准**：税收详情准确，慈善抽奖正常，救助只能申请一次。

### Step 2.6 好感度系统增强
**文件**：`favor_system.py`, `config.py`

#### 2.6.1 好感度等级体系
```python
"好感度等级": {
    (0, 50): {"name": "陌生人", "emoji": "😐", "shop_discount": 1.0, "bonus": None},
    (51, 150): {"name": "熟人", "emoji": "🙂", "shop_discount": 0.98, "bonus": "每日签到+1星声"},
    (151, 300): {"name": "朋友", "emoji": "😊", "shop_discount": 0.95, "bonus": "银行利率+0.1%"},
    (301, 450): {"name": "挚友", "emoji": "🥰", "shop_discount": 0.92, "bonus": "股票交易费减半"},
    (451, 520): {"name": "灵魂伴侣", "emoji": "💕", "shop_discount": 0.90, "bonus": "每日签到+3星声, 占卜次数+1"}
}
```
- `/好感度` 命令显示当前等级、进度条、等级特权。
- 等级特权自动生效（如商店价格自动打折，无需额外操作）。

#### 2.6.2 好感度礼物连击
- 连续7天赠送任意好感度礼物，第7天赠送时好感度获取×2。
- 记录到 `user_favor_streak` 表。

#### 2.6.3 专属称呼
- 好感度>300时，AI可在对话中使用玩家自定义称呼。
- 新命令：`/设置称呼 <称呼>`（2-6字）。
- 存储到 `user_nickname_custom` 表，LLM prompt 中注入。

**验收标准**：等级自动计算，特权自动生效，连击正确计数。

### Step 2.7 工作系统增强
**文件**：`work_service.py`, `config.py`

#### 2.7.1 工作晋升
- 同一工作连续领工资7次后，该工作的工资范围提升10%。
- 记录 `work_promotion_level`（每7次+1级，最高5级，工资+50%）。

#### 2.7.2 兼职系统
- 可同时拥有1份主职 + 1份兼职。
- 兼职工资 = 主职工资的30%（但入职门槛为主职的50%）。
- 新表 `user_part_time`。

#### 2.7.3 工作技能点
- 每工作满30天获得1个技能点。
- `/技能点` 查看，`/升级技能 <工作名>` 消耗1点提升该工作工资上限5%。
- 记录到 `user_work_skill_points`。

#### 2.7.4 工作事件
- 领工资时 10% 概率触发事件：
  - "表现优异"：工资×1.5
  - "迟到扣款"：工资×0.8
  - "晋升机会"：直接晋升1级
  - "被辞退"：失去当前工作（需重新应聘）

#### 2.7.5 高级工作解锁条件
- "夜归军将领" 新增要求：持有"长离水军"成就或好感度>100
- "七丘总督" 新增要求：连续签到30天或银行存款>10万
- "黑海岸执花" 新增要求：拥有3个以上紫色成就
- "救世主" 新增要求：拥有1个以上彩色成就

**验收标准**：晋升、兼职、技能点、事件均正常触发和计算。

### Step 2.8 结社系统增强
**文件**：`society_service.py`, `config.py`

#### 2.8.1 结社技能树
每个结社有3个技能：
```python
"结社技能": {
    "拜月结社": [
        {"name": "月之祝福", "cost": 1000, "effect": "签到奖励+10%"},
        {"name": "银月庇护", "cost": 5000, "effect": "塔罗负面效果-20%"},
        {"name": "月神降临", "cost": 20000, "effect": "每日额外1次占卜"}
    ],
    "负资产结社": [
        {"name": "债务重组", "cost": 1000, "effect": "贷款利率-20%"},
        {"name": "绝地反击", "cost": 5000, "effect": "资产<1000时签到奖励×2"},
        {"name": "涅槃重生", "cost": 20000, "effect": "可申请第二次救助"}
    ],
    "千衢结社": [
        {"name": "商路畅通", "cost": 1000, "effect": "商店折扣5%"},
        {"name": "资本运作", "cost": 5000, "effect": "股票交易费-30%"},
        {"name": "金融帝国", "cost": 20000, "effect": "可创立第二家公司"}
    ],
    "弗糯结社": [
        {"name": "丰收祈愿", "cost": 1000, "effect": "工作工资+10%"},
        {"name": "勤劳致富", "cost": 5000, "effect": "兼职工资提升至50%"},
        {"name": "五谷丰登", "cost": 20000, "effect": "每周额外领一次工资"}
    ]
}
```
- `/结社技能` 查看，`/捐赠结社 <金额>` 增加贡献度，`/学习技能 <技能名>` 消耗贡献度解锁。
- 新表 `society_skills`：
  ```sql
  CREATE TABLE society_skills (
      society_name TEXT,
      skill_name TEXT,
      skill_level INTEGER DEFAULT 0,
      total_contribution INTEGER DEFAULT 0,
      PRIMARY KEY (society_name, skill_name)
  )
  ```

#### 2.8.2 结社战（每周六）
- 每周六 20:00 自动结算。
- 比较各结社本周总资产增长率。
- Top1 结社全体成员获得：100星声 + 1张占卜券 + 10好感度。
- 记录到 `society_battle_history`。

#### 2.8.3 结社仓库
- `/捐赠仓库 <物品名> <数量>`：捐赠物品到结社仓库。
- `/仓库`：查看仓库库存。
- `/申请 <物品名>`：申请领取仓库物品（需结社管理员审批，或自动分配）。
- 新表 `society_warehouse`。

#### 2.8.4 结社等级
- 根据成员数和总资产升级（1-5级）。
- 等级越高，技能效果越强（每级+10%效果）。

**验收标准**：技能解锁生效，结社战正常结算，仓库物品可正常流转。

### Step 2.9 成就系统增强
**文件**：`achievement_service.py`, `achievements.py`, `config.py`

#### 2.9.1 成就进度条
- `/成就` 命令对未获得的成就显示进度：
  - "持之以恒：连续签到30天（当前15/30）"
  - "富可敌国：总资产达到1亿（当前3,245万/1亿）"
- 在 `achievements.py` 中为每个成就增加 `progress_check` 回调函数。

#### 2.9.2 成就连锁奖励
- 连续获得3个同稀有度成就时触发连锁：
  - 蓝×3：每日签到额外+5星声（持续30天）
  - 紫×3：银行存款利率+0.2%（永久）
  - 金×3：创立公司额外+2000股
  - 彩×3：每日签到+3好感度（永久）
- 记录连锁状态到 `user_achievement_chains`。

#### 2.9.3 隐藏成就
```python
"隐藏成就": {
    "夜猫子": {"desc": "凌晨3点签到", "rarity": "blue", "bonus": "..."},
    "韭零后": {"desc": "单日亏损超过50%总资产", "rarity": "purple", "bonus": "..."},
    "欧皇": {"desc": "连续3次占卜获得>10倍奖励", "rarity": "gold", "bonus": "..."},
    "非酋": {"desc": "连续10次占卜亏损", "rarity": "blue", "bonus": "..."},
    "一掷千金": {"desc": "单次股票交易超过1000万股", "rarity": "purple", "bonus": "..."}
}
```
- 隐藏成就不在 `/成就` 列表中显示，达成时突然弹出惊喜消息。

#### 2.9.4 成就展示柜
- `/展示成就 <成就ID> <位置1-3>`：选择3个成就展示在个人资料中。
- `/资料` 命令显示：
  ```
  👤 玩家资料
  总资产：XXXX
  展示成就：[🏆] [🥇] [💎]
  当前工作：XXX
  所属结社：XXX
  ```

**验收标准**：进度计算正确，连锁自动触发，隐藏成就达成时弹出。

### Step 2.10 赛季系统增强
**文件**：`admin_service.py`, `main.py`, `config.py`

#### 2.10.1 赛季排行榜
- 新表 `season_rankings`：
  ```sql
  CREATE TABLE season_rankings (
      season INTEGER,
      category TEXT,  -- total_asset / signin_days / favor_value / stock_profit
      rank INTEGER,
      user_id TEXT,
      value REAL,
      reward_claimed INTEGER DEFAULT 0
  )
  ```
- 赛季结束时自动计算各榜单Top10。

#### 2.10.2 赛季奖励
- 赛季结束日（管理员手动触发或定时器）发放奖励：
  - 总资产Top3：下赛季初始资金+5000/+3000/+1000
  - 签到天数Top3：下赛季每日签到额外+3/+2/+1星声
  - 好感度Top3：下赛季初始好感度+50/+30/+10
  - 股票收益Top3：下赛季股票交易费-50%/-30%/-10%

#### 2.10.3 赛季限定成就
- 每个赛季有3个专属限定成就（如"第1赛季先驱者"），错过不再获得。

#### 2.10.4 赛季回顾
- `/赛季回顾`：显示上赛季个人数据总结（最高资产、总签到天数、总盈亏、获得成就数等）。

**验收标准**：排行榜正确计算，奖励下赛季自动生效，回顾数据准确。

---

## Phase 3：新系统引入（Week 4-5）

### Step 3.1 全局事件系统（Event System）
**新增文件**：`event_service.py`

#### 3.1.1 每日全局事件
每日 0 点随机触发 1-3 个事件，持续24小时：
```python
"全局事件池": {
    "牛市来临": {"type": "stock", "effect": "all_up", "value": 0.10, "duration": 24, "weight": 5},
    "经济危机": {"type": "economy", "effect": "all_down", "value": 0.05, "duration": 24, "weight": 3},
    "天降横财": {"type": "lottery", "effect": "random_reward", "value": 100, "count": 10, "weight": 8},
    "通货膨胀": {"type": "shop", "effect": "price_up", "value": 0.20, "duration": 24, "weight": 6},
    "慈善双倍": {"type": "charity", "effect": "double", "duration": 24, "weight": 7},
    "银行加息": {"type": "bank", "effect": "rate_up", "value": 0.01, "duration": 24, "weight": 5},
    "工作热潮": {"type": "work", "effect": "salary_up", "value": 0.20, "duration": 24, "weight": 6},
    "塔罗暴走": {"type": "tarot", "effect": "extra_draw", "value": 1, "duration": 24, "weight": 4}
}
```
- `/今日事件` 查看当前生效事件。
- 事件触发时发送群公告。

#### 3.1.2 个人随机事件
玩家进行任何经济操作时 3% 概率触发个人事件：
```python
"个人事件": {
    "捡到钱包": {"effect": "balance", "value": [10, 50]},
    "被雷劈": {"effect": "balance", "value": [-0.05, -0.10]},  # 按总资产比例
    "遇到贵人": {"effect": "favor", "value": [3, 8]},
    "内幕消息": {"effect": "stock_tip", "value": 1},  # 告知某股票即将大涨
    "双倍经验": {"effect": "signin_bonus", "value": 2, "duration": 1},  # 下次签到双倍
    "幸运星": {"effect": "lottery_guarantee", "value": 10}  # 下次占卜保底10倍
}
```
- 触发时立即发送私聊/群聊消息。

**验收标准**：事件正常触发、生效、过期，个人事件随机触发。

### Step 3.2 日常任务系统（Daily Quests）
**新增文件**：`quest_service.py`

#### 3.2.1 每日任务
每日 0 点刷新3个随机任务：
```python
"任务池": {
    "存款达人": {"desc": "存款1000星声到银行", "reward": {"balance": 50}},
    "占卜爱好者": {"desc": "购买并使用1张占卜券", "reward": {"balance": 20, "favor": 1}},
    "慈善家": {"desc": "向慈善捐赠至少10星声", "reward": {"balance": 30}},
    "股民新手": {"desc": "持有3只不同股票各至少100股", "reward": {"balance": 100}},
    "工作狂": {"desc": "领取3次工资", "reward": {"balance": 50}},
    "结社活跃分子": {"desc": "向结社捐赠500星声", "reward": {"balance": 40, "favor": 2}},
    "购物达人": {"desc": "在商店消费累计500星声", "reward": {"balance": 30}},
    "社交达人": {"desc": "连续与AI对话10句", "reward": {"favor": 10}}
}
```
- `/任务` 查看今日任务，`/任务刷新` 花费50星声刷新1个任务（每日限2次）。
- 任务自动检测完成状态，完成后 `/领取任务奖励`。
- 新表 `user_daily_quests`：
  ```sql
  CREATE TABLE user_daily_quests (
      user_id TEXT,
      date TEXT,
      quest_id TEXT,
      quest_data TEXT,  -- JSON
      completed INTEGER DEFAULT 0,
      claimed INTEGER DEFAULT 0,
      PRIMARY KEY (user_id, date, quest_id)
  )
  ```

#### 3.2.2 周常任务
每周一刷新1个高难度任务：
- "资产翻倍"：本周内总资产增长100% → 奖励 1000星声 + 1张股票预测券
- "全勤签到"：本周签到7天 → 奖励 500星声 + 1张补签卡
- "股市大亨"：本周股票收益Top10 → 奖励 888星声

**验收标准**：任务正常刷新、检测完成、发放奖励。

### Step 3.3 轻量级PvP系统
**新增文件**：`pvp_service.py`

#### 3.3.1 猜大小
- `/猜大小 <金额> <大/小>`
- 系统随机 1-6，4-6为大，1-3为小。
- 猜对获得 1.8× 本金（系统抽成10%进入奖池）。
- 新表 `pvp_bets`。

#### 3.3.2 股市竞猜
- 每日开盘前 `/竞猜 <股票名> <涨/跌> <金额>`
- 收盘后统计，猜对者平分当日奖池。
- 奖池 = 所有参与者下注 + 系统补贴500星声。

#### 3.3.3 幸运抽奖
- `/抽奖` 花费10星声参与。
- 奖池 = 所有参与者贡献 + 系统补贴200星声。
- 每晚 20:00 开奖，抽取3名幸运儿平分奖池。

**验收标准**：下注、结算、开奖逻辑正确，资金流转无误。

### Step 3.4 社交系统增强
**文件**：`main.py`, `favor_system.py`

#### 3.4.1 好友系统
- `/加好友 @用户`：发送好友申请。
- `/好友列表`：查看好友。
- `/好友资料 @用户`：查看好友公开信息（资产、股票、好感度等级等，可设置隐私）。
- 新表 `user_friends`。

#### 3.4.2 红包系统
- `/发红包 <总金额> <份数> [口令]`：发拼手气红包到群聊。
- 群成员点击领取，随机分配金额。
- 可设置口令红包（需回复特定文字才能领）。

#### 3.4.3 交易行
- `/交易行`：查看玩家挂单。
- `/上架 <物品名> <数量> <单价>`：上架物品。
- `/购买 <订单ID> <数量>`：购买玩家商品。
- 系统抽成1%。
- 新表 `market_orders`。

**验收标准**：好友申请、红包领取、交易行买卖正常。

---

## Phase 4：系统优化与测试（Week 6）

### Step 4.1 数据库优化
**文件**：`db_manager.py`
- [ ] 实现连接池（最多5个连接复用）
- [ ] 所有 N+1 查询改为批量聚合 SQL
- [ ] 添加缺失的索引：
  ```sql
  CREATE INDEX IF NOT EXISTS idx_stock_events_time ON stock_events(trigger_time, expire_time);
  CREATE INDEX IF NOT EXISTS idx_user_loans_status ON user_loans(status);
  CREATE INDEX IF NOT EXISTS idx_market_orders ON market_orders(item_name, price);
  ```
- [ ] 实现简单迁移框架：
  ```python
  # db_migrations.py
  MIGRATIONS = {
      1: ["CREATE TABLE ...", "CREATE INDEX ..."],
      2: ["ALTER TABLE ... ADD COLUMN ..."],
      # ...
  }
  ```
  启动时检查 `db_version` 表，自动执行缺失的迁移。

### Step 4.2 配置系统重构
**文件**：新增 `settings_manager.py`
- 所有动态配置移入 `settings.json`：
  - `shop_items`（商品列表）
  - `current_season`
  - `event_weights`（事件权重）
  - `season_password`
  - `admin_ids`
- `config.py` 作为只读默认值和常量定义。
- 管理员命令实时修改 `settings.json` 并立即生效。
- 配置变更记录到 `config_change_log` 表（审计用途）。

### Step 4.3 日志与监控
**新增文件**：`logger.py`
- 分级日志：
  - `INFO`：用户操作（签到、交易、转账等）
  - `WARNING`：异常操作（大额转账、频繁操作等）
  - `ERROR`：系统异常
- 日志文件按日轮转：`logs/plugin_YYYY-MM-DD.log`
- 每日数据报表（自动发送到管理员）：
  ```
  📊 每日报表 (2025-01-15)
  活跃用户数：XX
  总星声流通量：XX
  总银行存款：XX
  股市总市值：XX
  基尼系数：XX
  今日收税：XX
  异常事件：XX次
  ```

### Step 4.4 单元测试
**新增目录**：`tests/`
- `test_signin.py`：测试签到、连签、暴击、补签
- `test_bank.py`：测试存款、取款、定期、贷款、利息计算
- `test_stock.py`：测试买入、卖出、分红、做空、涨停
- `test_tax.py`：测试收税、分红、竞态
- `test_concurrent.py`：测试并发签到/转账（使用 `asyncio.gather` 模拟）

**验收标准**：所有测试通过，并发测试无负余额/重复发奖。

---

## Phase 5：上线与迭代（Week 7+）

### Step 5.1 灰度发布
- 在小群（10-20人）测试新功能1周。
- 收集bug报告和平衡性反馈。
- 重点监控：并发操作、股票做空、事件系统。

### Step 5.2 数据迁移脚本
**新增文件**：`migrate_v2_to_v2_5.py`
- 从现有数据结构迁移到新表结构：
  - `users` 表数据保持不变
  - 新建表自动初始化
  - 现有成就数据导入新成就系统
  - 设置默认配置到 `settings.json`
- 迁移前自动备份 `signin.db`。

### Step 5.3 文档与新手引导
- **使用文档**：`README.md`，包含所有命令列表、游戏机制说明、FAQ。
- **新手引导**：首次签到时AI主动发送：
  ```
  🌟 欢迎来到莫宁宁的币！
  你可以通过以下方式开始：
  1. /签到 - 每日领取奖励
  2. /商店 - 购买道具
  3. /找工作 - 获取稳定收入
  4. /股市 - 投资股票
  发送 /签到帮助 查看完整命令列表。
  ```

### Step 5.4 持续迭代
- **每周**：根据反馈调整数值平衡。
- **每月**：更新赛季内容，新增1-2个限定成就。
- **节假日**：特殊活动（春节红包雨、情人节好感度双倍等）。

---

## 文件变更总览

### 新增文件
| 文件 | 说明 |
|------|------|
| `.gitignore` | Git忽略规则 |
| `settings.json` | 动态配置存储 |
| `settings_manager.py` | 配置管理器 |
| `event_service.py` | 全局/个人事件系统 |
| `quest_service.py` | 日常/周常任务系统 |
| `pvp_service.py` | 轻量级PvP系统 |
| `db_migrations.py` | 数据库迁移脚本 |
| `logger.py` | 结构化日志 |
| `migrate_v2_to_v2_5.py` | 数据迁移脚本 |
| `tests/*.py` | 单元测试 |
| `archive/` | 归档旧文件 |

### 大幅修改文件
| 文件 | 主要变更 |
|------|---------|
| `main.py` | 命令路由、委托给service、集成新系统 |
| `db_manager.py` | 事务支持、连接池、批量查询 |
| `config.py` | 拆分动态/静态配置，增加新配置项 |
| `signin_service.py` | 补签卡、暴击、保底、连签保护 |
| `bank_service.py` | 定期存款、贷款、银行等级 |
| `shop_service.py` | 新商品使用逻辑 |
| `stock_service.py` | 事件、做空、分红、涨停、IPO |
| `tax_service.py` | 详情展示、慈善抽奖、救助 |
| `favor_system.py` | 等级体系、连击、称呼 |
| `work_service.py` | 晋升、兼职、技能点、事件 |
| `society_service.py` | 技能树、结社战、仓库、等级 |
| `achievement_service.py` | 进度、连锁、隐藏、展示柜 |
| `admin_service.py` | 赛季增强、IPO管理 |
| `help_commands.py` | 整合进主流程 |
| `announcement_service.py` | 事件公告集成 |
| `utils.py` | 新增工具函数 |

### 新增数据库表
| 表名 | 说明 |
|------|------|
| `user_time_deposits` | 定期存款 |
| `user_loans` | 银行贷款 |
| `user_short_positions` | 做空持仓 |
| `stock_events` | 股市事件 |
| `user_daily_quests` | 日常任务 |
| `pvp_bets` | PvP下注 |
| `user_friends` | 好友关系 |
| `market_orders` | 交易行订单 |
| `society_skills` | 结社技能 |
| `society_warehouse` | 结社仓库 |
| `society_battle_history` | 结社战历史 |
| `user_achievement_chains` | 成就连锁 |
| `user_rescue_log` | 救助记录 |
| `config_change_log` | 配置变更审计 |
| `db_version` | 数据库版本 |

---

## 执行检查清单

### Week 1
- [ ] Git初始化，提交初始版本
- [ ] 修复所有致命Bug（竞态、崩溃、配置修改）
- [ ] 代码质量修复（裸except、SELECT *、重复代码）
- [ ] **里程碑**：系统稳定，无崩溃，无数据损坏

### Week 2-3
- [ ] 签到/银行/商店增强
- [ ] 股票/税收/好感度增强
- [ ] 工作/结社/成就/赛季增强
- [ ] **里程碑**：所有核心系统深度增强，数值平衡

### Week 4-5
- [ ] 事件系统上线
- [ ] 任务系统上线
- [ ] PvP系统上线
- [ ] 社交系统增强
- [ ] **里程碑**：新系统运转正常，玩家有明确的目标循环

### Week 6
- [ ] 数据库优化完成
- [ ] 配置系统重构完成
- [ ] 日志监控上线
- [ ] 单元测试全部通过
- [ ] **里程碑**：性能达标，可维护性提升

### Week 7+
- [ ] 灰度测试
- [ ] 数据迁移
- [ ] 文档完成
- [ ] 正式上线
- [ ] **里程碑**：v2.5 正式发布

---

## 风险与应对

| 风险 | 影响 | 应对措施 |
|------|------|---------|
| 数据库迁移失败 | 高 | 迁移前自动备份，提供回滚脚本 |
| 并发Bug未完全修复 | 高 | 充分的压力测试，逐步放量 |
| 数值失衡导致通胀/通缩 | 中 | 每日监控基尼系数，设置自动调节机制 |
| 做空机制被滥用 | 中 | 设置保证金要求和强制平仓 |
| 事件系统过于频繁 | 低 | 通过权重和冷却时间控制 |
| LLM误触发经济操作 | 中 | 操作上限、确认机制、日志审计 |

---

> **总结**：本计划在不删除任何现有功能的前提下，通过5个Phase、约50个具体任务，将莫宁宁的币从v2.0升级到v2.5。核心思路是"先止血（修复bug），再强身（增强系统），后开疆（新系统）"。所有增强均围绕"给玩家更多目标、更多选择、更多惊喜"展开，确保游戏性的持续提升。
