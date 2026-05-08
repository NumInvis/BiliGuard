# BiliGuard 技术审查报告

> **审查时间：** 2026-03-27  
> **审查工程师：** 资深后端/全栈工程师  
> **项目版本：** v2.0.0  
> **技术栈：** Python 3.13 / FastAPI + Vue 3 / TypeScript / SQLite  

---

## 执行摘要

本次对 BiliGuard（B站守护系统）进行了全面深度审查，发现并修复了 **12 处 Bug / 代码缺陷**，涵盖安全漏洞、内存泄漏、数据类型错误、并发问题和代码架构问题。项目整体架构设计合理，前后端分离清晰，修复后已成功通过启动验证。

---

## 一、已修复问题清单

### 🔴 高危问题（Critical）

#### 1. Cookie 加密密钥每次重启后重新生成
- **文件：** `backend/src/biliguard/core/config.py`
- **影响：** 每次服务重启后所有已保存的加密 Cookie 均无法解密，导致所有账号登录失效
- **根因：** `cookie_encryption_key` 字段用 `Fernet.generate_key()` 生成临时密钥，未持久化
- **修复：** 密钥首次生成后写入 `.secret_key` 文件，重启时从文件读取

```python
# 修复后：密钥持久化
key_file = Path(__file__).parent.parent.parent.parent / ".secret_key"
if key_file.exists():
    stored = key_file.read_text().strip()
    if len(stored) >= 32:
        return stored
# 首次生成后写入文件
key_file.write_text(new_key)
```

#### 2. 数据库连接 hardcode 环境变量
- **文件：** `backend/src/biliguard/database/connection.py`
- **影响：** 硬编码 `USE_SQLITE` 环境变量，与配置系统脱节，在生产部署时切换 PostgreSQL 会静默失败
- **修复：** 统一读取 `settings.database.url`，根据 URL 前缀自动选择数据库类型

---

### 🟠 中危问题（High）

#### 3. 监控器内存泄漏 - 无界集合
- **文件：** `backend/src/biliguard/services/monitor.py`
- **影响：** `processed_ids`、`processed_comments` 等集合随运行时间无限增长，长时间运行后会耗尽内存
- **修复：** 实现 `BoundedSet` 类（基于 `OrderedDict`），超过上限时自动淘汰最老条目

```python
class BoundedSet:
    """有界集合，防止内存无限增长"""
    def __init__(self, maxsize: int = 100_000):
        self._data: OrderedDict = OrderedDict()
        self._maxsize = maxsize
    
    def __contains__(self, item) -> bool:
        return item in self._data
    
    def add(self, item) -> None:
        self._data[item] = None
        if len(self._data) > self._maxsize:
            self._data.popitem(last=False)  # LRU 淘汰
```

#### 4. 账号状态机逻辑错误
- **文件：** `backend/src/biliguard/services/monitor.py`  
- **影响：** `_check_target()` 中无论请求成功与否，账号总是以"成功"状态归还到账号池，导致失败账号不会正确进入 COOLDOWN 状态
- **修复：** 使用 `_success` 标志跟踪实际执行结果，在 `finally` 块中传递真实状态

```python
_success = False
try:
    await self._process_target(target, account)
    _success = True
finally:
    await self.account_pool.release(account, success=_success)
```

#### 5. MonitorService 重复实例化
- **文件：** `backend/src/biliguard/api/routes/monitor.py`
- **影响：** 路由层创建了新的 `MonitorService()` 实例，与实际运行的监控服务是两个不同对象，导致控制指令（启动/停止）无效
- **修复：** 直接导入服务层导出的单例 `monitor_service`

#### 6. 消息举报检查使用关系属性（未等待异步）
- **文件：** `backend/src/biliguard/api/routes/messages.py`
- **影响：** 通过 ORM 关系属性访问 `ReportRecord` 时未使用 `await`，在异步环境中会引发运行时错误，导致重复举报检查失效
- **修复：** 改用显式的数据库查询语句

---

### 🟡 低危问题（Medium）

#### 7. `blacklist.py` 字段类型错误
- **文件：** `backend/src/biliguard/models/blacklist.py`
- **影响：** `hit_count` 字段定义为 `String(20)` 但语义是整数计数器，会导致排序失效和聚合查询出错
- **修复：** 改为 `Integer` 类型

#### 8. `reports.py` 变量命名冲突
- **文件：** `backend/src/biliguard/api/routes/reports.py`
- **影响：** 统计查询中 `success` 变量名与 Python 内置名称冲突，导致查询结果被覆盖，统计数据不准确
- **修复：** 重命名为 `success_count` / `failed_count`

#### 9. 异步任务取消处理缺失
- **文件：** `backend/src/biliguard/services/monitor.py`
- **影响：** `stop()` 方法取消 asyncio 任务时未捕获 `CancelledError`，会导致停止时抛出未处理异常
- **修复：** 在 `stop()` 中添加 `asyncio.CancelledError` 捕获

#### 10. SDK 请求无重试机制
- **文件：** `backend/src/biliguard/sdk/client.py`
- **影响：** B站 API 偶发网络超时或连接重置时直接失败，影响监控稳定性
- **修复：** 实现指数退避重试（3次，最大等待30秒）

```python
for attempt in range(1, settings.biliapi.retry_attempts + 1):
    try:
        resp = await self.client.get(url, ...)
        return self._parse_response(resp)
    except (httpx.TimeoutException, httpx.NetworkError) as e:
        if attempt < settings.biliapi.retry_attempts:
            wait = min(base_delay * (2 ** (attempt - 1)), max_delay)
            await asyncio.sleep(wait)
raise BiliAPIError(f"请求失败(已重试{max_attempts}次)")
```

---

### 🔵 代码质量问题（Code Quality）

#### 11. 前端 HTTP 请求分散，缺少统一封装
- **文件：** 所有 `.vue` 视图文件
- **影响：** 每个组件各自创建 `axios` 实例，认证 Token 注入、错误处理、401跳转等逻辑散落各处
- **修复：** 创建 `src/api/http.ts` 统一封装，所有视图改用此实例
  - ✅ 自动注入 Bearer Token
  - ✅ 统一 401 处理（清除 token，跳转登录）
  - ✅ 统一 5xx 服务器错误提示
  - ✅ 409 冲突由调用方自行处理

#### 12. Dashboard.vue 窗口事件监听器泄漏
- **文件：** `frontend/src/views/Dashboard.vue`
- **影响：** `window.resize` 事件监听在组件卸载时未移除，每次路由切换都会累积一个监听器，最终导致内存溢出和 ECharts 异常
- **修复：** 使用具名函数存储监听器引用，在 `onUnmounted` 钩子中移除

---

## 二、架构优点（保留）

| 模块 | 优点 |
|------|------|
| 账号池 | 状态机设计（AVAILABLE/IN_USE/COOLDOWN/INVALID）合理，支持并发 |
| 配置管理 | 分层配置 + 环境变量覆盖，适合多环境部署 |
| ORM 层 | SQLAlchemy 2.0 异步模式使用正确 |
| 路由组织 | FastAPI Router 按功能拆分，职责清晰 |
| Pinia Store | 响应式状态管理符合 Vue 3 最佳实践 |
| 启动脚本 | 一键启动脚本完善，体验良好 |

---

## 三、待优化项（Next Steps）

> 以下为建议项，不影响当前功能运行。

### 短期（1-2周）
- [ ] **登录接口真实化：** `Login.vue` 目前硬编码 `admin/admin`，建议接入后端 `/api/auth/login`
- [ ] **API 分页：** `Messages.vue` 目前无分页控件，数据量大时性能下降
- [ ] **日志分级：** 生产环境建议将 SQLAlchemy echo 关闭（`settings.debug=False`）

### 中期（1个月）
- [ ] **Redis 缓存层：** 高频读取的 `keywords`、`blacklist` 可加 Redis 缓存，减少数据库压力
- [ ] **API 限流：** 账号池保护不够，建议在 FastAPI 层加速率限制（`slowapi`）
- [ ] **健康告警：** 监控服务异常退出时，建议通过 WebSocket 推送前端告警

### 长期
- [ ] **数据库迁移工具：** 当前用 `create_all` 直接建表，建议引入 Alembic 做版本化迁移
- [ ] **测试覆盖：** 核心业务逻辑（账号池、关键词匹配）缺少单元测试

---

## 四、服务状态

| 服务 | 地址 | 状态 |
|------|------|------|
| 后端 API | http://localhost:8001 | ✅ 运行中 |
| API 文档 | http://localhost:8001/docs | ✅ 可访问 |
| 前端界面 | http://localhost:5173 | ✅ 运行中 |
| 数据库 | SQLite (biliguard.db) | ✅ 已初始化 |

**登录信息：** 用户名 `admin`，密码 `admin`

---

*报告由资深工程师代码审查工具生成 · 2026-03-27*
