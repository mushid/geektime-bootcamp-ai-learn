# 极客时间 AI 全栈训练营：W3 & W5 作业设计与思考

本文档详细复盘了 Week 3 (W3) 数据导出功能和 Week 5 (W5) PostgreSQL MCP Server 的设计思路、技术决策及实现过程。

## Week 3: 数据导出与自然语言查询 (W3 Export)

> **核心目标**：在 Week 2 "智能数据库查询工具"的基础上，增强数据的便携性（Export）和交互的自然性（NLQuery）。这是一个典型的前端主导、体验优先的功能迭代。

### 1. 需求分析与痛点拆解
在实际业务场景中，查询数据库往往只是第一步，用户真正的需求通常是**获取数据进行后续分析**（Excel/BI 工具）或**快速验证想法**（无需写 SQL）。

-   **痛点 1：数据“拿不走”**。Web 端查出来的表格是“死”的，无法复制到 Excel 分析。
-   **痛点 2：SQL 门槛高**。非技术人员（PM/运营）想看数据，必须依赖研发写 SQL，效率低。
-   **痛点 3：大数据量性能**。浏览器直接处理成千上万行数据容易卡死。

### 2. 解决方案设计

#### 2.1 纯前端导出策略 (Export Strategy)
考虑到 Week 2 主要是前端项目，且数据量通常受限于分页或 `LIMIT`，我选择了**纯前端导出**方案。
-   **为什么不走后端？**：后端导出需要文件存储服务（S3/OSS）或流式传输，增加了架构复杂度。对于 MVP 阶段（< 10k 行），前端处理足够快且零成本。
-   **CSV 实现**：严格遵循 RFC 4180 标准，处理了逗号、引号、换行符等特殊字符的转义，防止导出的 CSV 在 Excel 中乱码或错行。
-   **JSON 实现**：直接利用 `JSON.stringify`，保留原始数据类型，方便开发者二次处理。
-   **性能保护**：设计了**大容量预警机制**。当导出超过 10,000 行时，弹出 Modal 警告用户可能导致浏览器卡顿，这是一个提升用户体验的细节设计。

#### 2.2 自然语言交互设计 (UI/UX)
为了无缝融入原有的 SQL 编辑器，我没有另起炉灶做一个“聊天窗口”，而是采用了 **Tab 页切换** 的设计：
-   **Tab 1: MANUAL SQL**（保留原有专业模式）
-   **Tab 2: NATURAL LANGUAGE**（新增小白模式）

**交互流程**：用户输入自然语言 -> 调用 LLM -> 生成 SQL -> **(关键点)** 自动填回 Manual SQL 编辑器 -> 用户确认/微调 -> 执行。
> **思考**：为什么不直接执行？因为 LLM 生成的 SQL 可能有幻觉或性能问题（如全表扫描）。让用户（研发/DBA）review 一眼再执行，是符合“人机协作”且负责任的设计。

### 3. 实现亮点
-   **复用性**：封装了 `NaturalLanguageInput` 组件，支持中英文，未来可以复用到其他查询场景。
-   **一致性**：UI 严格遵循 MotherDuck 设计规范（黄/黑/白配色，大写标签），保证了功能的“原生感”。
-   **健壮性**：处理了 CSV 注入风险和 JSON 格式化异常。

---

## Week 5: PostgreSQL MCP Server 实战 (W5 PG MCP)

> **核心目标**：构建一个生产级的 Model Context Protocol (MCP) 服务器，打通 LLM 与本地私有数据库的“最后一公里”。这是一个后端主导、架构优先的系统工程。

### 1. 为什么选择 MCP？
在传统的 AI 应用开发中，连接数据库通常有两种方式：
1.  **Hardcode Tool**：在 LangChain 里写死 SQL 执行工具。缺点是通用性差，每个项目都要重写。
2.  **RAG**：把 Schema 灌给 LLM。缺点是对实时数据无能为力。

**MCP 的价值**：它定义了一套标准协议。**PG MCP Server** 就像一个“万能插座”，一旦开发完成，无论是 Claude Desktop、Cursor 还是自研 Agent，只要支持 MCP，都能即插即用，直接“聊”数据库。

### 2. 架构设计 (Architecture)

我采用了**分层架构**来保证系统的可维护性和扩展性：

```mermaid
graph TD
    Client["MCP Client (Claude/Cursor)"] --> Server["FastMCP Server"]
    Server --> Orchest["Orchestrator (编排层)"]
    Orchest --> Generator["SQL Generator (LLM)"]
    Orchest --> Validator["SQL Validator (Security)"]
    Orchest --> Executor["SQL Executor (DB)"]
    Orchest --> ResultVal["Result Validator (LLM)"]
    
    Executor --> Cache["Schema Cache"]
    Executor --> DB[("PostgreSQL")]
```

-   **Orchestrator (编排层)**：核心大脑。负责协调整个“提问 -> 生成 -> 验证 -> 执行 -> 修正”的复杂流程。如果 SQL 执行报错，它会把错误信息喂回给 LLM 进行**自我修复（Self-Correction）**。
-   **Schema Cache (缓存层)**：LLM 生成 SQL 需要依赖数据库 Schema。为了避免每次都查询 `information_schema` 拖慢速度（且浪费 Token），我设计了一个基于 TTL 的内存缓存。
-   **Resilience (韧性)**：引入了**熔断器 (Circuit Breaker)** 和 **重试机制**。当 LLM API 不稳定或数据库高负载时，系统能优雅降级，而不是直接崩溃。

### 3. 安全性设计 (Security First)
这是 Database Agent 最敏感的部分。我实施了多层防御：
1.  **只读强制 (Read-Only Enforcement)**：在数据库连接层（Session 级）设置为只读事务，物理上杜绝 `DELETE/DROP` 风险。
2.  **SQL 结构分析**：引入 `sqlglot` 库解析 SQL 语法树 (AST)，白名单检查操作类型。比简单的正则匹配更精准，防绕过。
3.  **函数黑名单**：禁止 `pg_sleep` (防 DoS 攻击)、`pg_read_file` (防文件泄露) 等危险函数。
4.  **资源配额**：严格限制 `MAX_ROWS` (默认 10k) 和 `TIMEOUT` (默认 30s)，防止慢查询拖垮数据库。

### 4. 关键挑战与解决
-   **问题**：LLM 有时生成的 SQL 字段不存在（幻觉）。
-   **解决**：在 Prompt 中强制注入当前 Schema，并在 Orchestrator 中捕获 `UndefinedColumn` 错误，触发自动重试，让 LLM 重新读取 Schema 生成。

-   **问题**：Docker 部署连接本地 DB 困难。
-   **解决**：编写了详细的 `docker-compose.yml`，利用 `host.docker.internal` 解决容器内外网络通信问题，提供了开箱即用的部署体验。

### 5. 总结
W5 不仅仅是写一个 Python 脚本，而是涵盖了**协议实现、安全防护、性能优化、容器化部署**的全链路工程实践。它让我深刻理解了如何构建一个**可靠 (Reliable)** 的 AI 基础设施。
