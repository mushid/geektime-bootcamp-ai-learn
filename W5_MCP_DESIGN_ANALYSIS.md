# Week 5 深度设计复盘：构建生产级 PostgreSQL MCP Server

## 1. 项目背景与技术选型

### 1.1 什么是 MCP？为何重要？
Week 5 的任务是构建一个符合 **Model Context Protocol (MCP)** 标准的服务器。
传统的 LLM 应用连接数据源通常依赖 LangChain 的 Tool/Toolkit，但这导致了严重的**碎片化**：每个 AI 应用（ChatGPT, Claude, Cursor）都需要单独为数据库写适配器。

MCP 的出现解决了这个问题。它定义了 AI 时代的“USB 标准”。我们开发的 `pg-mcp` Server 一旦遵循该协议，就能被任何支持 MCP 的客户端（如 Claude Desktop）直接挂载使用，实现**“一次开发，处处运行”**。

### 1.2 技术栈选择
-   **协议框架**: `FastMCP` (Python)。相比官方 SDK，FastMCP 提供了类似 FastAPI 的装饰器体验，极大简化了 Resource 和 Tool 的定义。
-   **SQL 解析**: `sqlglot`。用于构建强大的 SQL 安全防火墙，进行 AST 级别的分析。
-   **数据库驱动**: `asyncpg`。高性能异步驱动，支持连接池，适合高并发场景。

## 2. 核心架构设计 (Architecture)

系统采用**分层流水线 (Layered Pipeline)** 架构，确保每一层职责单一且清晰。

```mermaid
graph TD
    Client["MCP Client"] --> Server["FastMCP Entrypoint"]
    Server --> Orchest["Orchestrator (编排中心)"]
    
    subgraph Pipeline [处理流水线]
        Orchest --> Generator["SQL Generator (LLM)"]
        Orchest --> Validator["SQL Validator (Security)"]
        Orchest --> Executor["SQL Executor (DB)"]
        Orchest --> Reviewer["Result Validator (LLM)"]
    end
    
    Executor --> Cache["Schema Cache (TTL)"]
    Executor --> DB[("PostgreSQL")]
```

### 2.1 编排中心 (Orchestrator)
这是系统的大脑。它不仅仅是顺序调用，还实现了**自愈循环 (Self-Correction Loop)**：
-   当 `Executor` 抛出 `DatabaseError` (如语法错误、列不存在) 时，Orchestrator 不会直接报错给用户。
-   它会将**错误信息 (Error Trace)** + **原始 SQL** + **原始意图** 重新打包，再次发给 LLM。
-   Prompt: *"你上次写的 SQL 报错了，错误是 X，请根据 Schema 修正它。"*
-   这种机制将 SQL 生成的成功率从 70% 提升到了 95% 以上。

### 2.2 双重验证机制
为了保证输出的准确性和安全性，我设计了两道“安检门”：
1.  **输入侧：SQL Validator** (基于规则)
    -   负责**安全**。使用 `sqlglot` 解析 AST。
    -   检查是否包含 `DELETE`, `DROP`, `TRUNCATE` 等写操作。
    -   检查是否调用 `pg_sleep` 等黑名单函数。
2.  **输出侧：Result Validator** (基于 AI)
    -   负责**语义**。将查询结果采样（Top 5 行）喂回给 LLM。
    -   提问：*"用户的问题是 X，查询结果是 Y，请判断这个结果是否回答了用户的问题？并给出置信度。"*
    -   如果置信度过低，系统会提示用户可能存在歧义。

## 3. 安全架构详解 (Security Architecture)

作为一个 Database Agent，安全性是生死线。我实施了**纵深防御 (Defense in Depth)** 策略。

### 3.1 物理隔离 (Session Level)
在 `asyncpg` 连接池初始化时，强制配置 `setup` 参数，在每个 Session 启动时执行：
```sql
SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY;
```
这意味着即使代码逻辑有漏洞，SQL 注入攻击者也无法在数据库层面执行任何写操作（会直接抛出 `read-only transaction` 错误）。

### 3.2 语法树分析 (Application Level)
传统的正则表达式（Regex）检测 SQL 注入不仅容易误杀（比如用户查询的内容里包含 "select" 单词），也容易被绕过（大小写组合、注释混淆）。
我使用 `sqlglot` 将 SQL 解析为 AST（抽象语法树），然后遍历树节点：
-   **白名单验证**：根节点必须是 `SELECT` 或 `WITH`。
-   **函数审计**：遍历所有 `Func` 节点，比对黑名单。

### 3.3 资源配额 (Resource Quota)
防止慢查询拖垮生产库：
-   **硬限制**：所有查询自动追加 `LIMIT 1000`（如果用户没写）。
-   **超时熔断**：数据库执行层设置 30s 超时时间。

## 4. 性能优化与韧性设计

### 4.1 Schema 缓存
LLM 生成 SQL 高度依赖 Schema。如果每次请求都去查 `information_schema`：
1.  增加数据库负载。
2.  浪费大量 Input Tokens（钱）。
3.  增加 500ms+ 的延迟。

**解决方案**：设计了一个带有 **TTL (Time-To-Live)** 的内存缓存。默认缓存 1 小时。只有在缓存失效或显式刷新时才读取数据库元数据。

### 4.2 容器与网络
为了让部署更简单，我编写了生产级的 `docker-compose.yml`。
-   **网络桥接**：解决了容器内 `localhost` 无法访问宿主机数据库的问题。
-   **非特权用户**：Dockerfile 中创建 `appuser`，避免以 root 身份运行 Python 进程，降低容器逃逸风险。

## 5. 总结

Week 5 的作业本质上是在构建一个**面向 AI 的基础设施**。
它不仅要求理解 Prompt Engineering，更考验对**分布式系统模式**（重试、熔断、缓存）和**数据库安全**的理解。
最终交付的不仅仅是一个脚本，而是一个可以安全地部署在生产环境侧畔的智能代理服务。
