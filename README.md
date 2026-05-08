# BiliGuard

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-blue.svg" alt="Python">
  <img src="https://img.shields.io/badge/Vue-3.4-brightgreen.svg" alt="Vue">
  <img src="https://img.shields.io/badge/FastAPI-0.115+-teal.svg" alt="FastAPI">
  <img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License">
</p>

<p align="center">
  <b>B站内容监控与管理系统</b><br>
  <sub>实时追踪UP主动态、智能匹配违规内容、一键举报</sub>
</p>

---

## 功能一览

| 模块 | 功能 |
|------|------|
| **监控中心** | 实时追踪目标UP主的视频评论、动态评论、直播弹幕 |
| **消息中心** | 查看所有捕获的违规消息，支持搜索、过滤、重新扫描 |
| **关键词管理** | 普通文本 / 正则表达式 / 大小写敏感，灵活配置匹配规则 |
| **黑名单** | 按UID屏蔽用户，命中自动记录，支持批量导入 |
| **举报管理** | 举报队列化管理，手动审核后提交，多账号轮换安全执行 |
| **AI分析** | 可选接入 LLM（OpenAI / 通义千问）进行智能语义分析 |
| **账号管理** | B站扫码登录，多账号池，Cookie加密存储，自动健康检测 |
| **系统设置** | 监控间隔、举报频率、dry-run模式、AI配置等 |

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python 3.13 + FastAPI + SQLAlchemy 2.0 + asyncio |
| 数据库 | SQLite（开发）/ PostgreSQL（生产） |
| HTTP | httpx（异步HTTP客户端） |
| 前端 | Vue 3.4 + TypeScript + Element Plus + Pinia + ECharts |
| 构建 | Vite 5 |
| B站SDK | WBI签名、Cookie管理、限流、风控处理、QR码登录 |

## 项目结构

```
BiliGuard/
├── backend/
│   ├── src/biliguard/
│   │   ├── api/routes/       # 9个RESTful路由模块
│   │   ├── core/             # 配置、异常、日志
│   │   ├── database/         # 异步数据库连接 + SQLite自动迁移
│   │   ├── models/           # 6个SQLAlchemy数据模型
│   │   ├── sdk/              # B站API SDK（WBI签名、评论、动态、直播弹幕等）
│   │   ├── services/         # 监控引擎、举报队列、账号池、LLM分析
│   │   └── main.py           # FastAPI入口
│   ├── venv/                 # Python虚拟环境
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── api/              # HTTP客户端 + 各模块API封装
│       ├── stores/           # Pinia状态管理
│       ├── views/            # 10个页面视图组件
│       ├── router/           # Vue Router
│       └── components/       # 公共组件
├── 启动.ps1                   # Windows一键启动脚本
├── _start_backend.ps1         # 后端启动子脚本
├── _start_frontend.ps1        # 前端启动子脚本
├── ARCHITECTURE.md            # 架构设计文档
└── LICENSE                    # MIT协议
```

## 环境要求

- Python >= 3.13
- Node.js >= 18
- npm
- Windows（启动脚本基于PowerShell）

## 快速开始

### 1. 克隆仓库

```bash
git clone https://github.com/yourusername/BiliGuard.git
cd BiliGuard
```

### 2. 安装后端依赖

```bash
cd backend
python -m venv venv
venv\Scripts\pip install -r requirements.txt
cd ..
```

### 3. 安装前端依赖

```bash
cd frontend
npm install
cd ..
```

### 4. 启动

**方式一：一键启动（推荐）**

```powershell
.\启动.ps1
```

自动检查环境、清理端口、先后启动后端和前端，并自动打开浏览器。

**方式二：手动启动**

```powershell
# 终端1 - 后端
cd backend
$env:PYTHONPATH = "$PWD\src"
.\venv\Scripts\python -m uvicorn biliguard.main:app --host 0.0.0.0 --port 8001

# 终端2 - 前端
cd frontend
npm run dev
```

### 5. 访问

| 地址 | 说明 |
|------|------|
| http://localhost:5173 | 前端界面 |
| http://localhost:8001 | 后端API |
| http://localhost:8001/docs | Swagger文档 |

> 默认登录：admin / admin

## 使用流程

1. **添加账号** → 账号管理 → 扫码登录B站账号
2. **设置监控目标** → 监控目标 → 添加UP主UID
3. **配置规则** → 关键词管理 / 黑名单 → 设置违规词和屏蔽用户
4. **开启监控** → 系统设置 → 启动监控
5. **处理消息** → 消息中心 → 查看命中消息、拉黑、批量举报
6. **管理举报** → 举报管理 → 审核并提交举报队列

## 开发

### 后端

```bash
cd backend
$env:PYTHONPATH = "$PWD\src"
.\venv\Scripts\python -m uvicorn biliguard.main:app --reload --host 0.0.0.0 --port 8001
```

### 前端

```bash
cd frontend
npm run dev
```

### 代码风格

- 后端：PEP 8 + Black
- 前端：ESLint + Prettier
- 提交：[Conventional Commits](https://www.conventionalcommits.org/)

## 免责声明

**本软件仅供学习研究使用，使用本软件时请严格遵守以下规范：**

1. **合规使用** — 使用者须遵守《中华人民共和国网络安全法》、《互联网信息服务管理办法》等相关法律法规，以及Bilibili平台的用户协议与社区规范。
2. **禁止滥用** — 严禁将本软件用于任何违法违规目的，包括但不限于：恶意举报、网络暴力、侵犯他人隐私、传播违法信息等。
3. **责任自负** — 作者不对使用者的使用行为承担任何责任。因使用本软件产生的任何法律纠纷、账号封禁、经济损失等后果，由使用者自行承担。
4. **风险告知** — 使用自动化工具访问Bilibili平台可能存在账号风险，包括但不限于：限流、封禁、风控等。使用者应充分了解并自行承担相关风险。
5. **知识产权** — Bilibili及相关标识的知识产权归上海宽娱数码科技有限公司所有，本软件与Bilibili官方无任何关联。

**下载、安装或使用本软件即表示您已阅读并同意上述条款。**

## 开源协议

[MIT License](LICENSE) © 2024 BiliGuard Contributors
