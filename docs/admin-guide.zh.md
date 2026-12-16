# ecoSignal 管理员指南

[English](admin-guide.md) · [文档首页](../README_ZH.md)

**适用对象：** 系统管理员、项目管理者和集合管理者。  
**开始前：** 请使用目标项目或集合所需的管理权限登录。部分设置仅系统管理员可见。

## 目录

- [选择正确的管理范围](#选择正确的管理范围)
- [管理项目和集合](#管理项目和集合)
- [管理用户和权限](#管理用户和权限)
- [配置公开访问](#配置公开访问)
- [维护设置和数据](#维护设置和数据)
- [配置联邦网络](#配置联邦网络)
- [使用批量数据导入](#使用批量数据导入)
- [使用 Queue 和监控](#使用-queue-和监控)

## 选择正确的管理范围

权限按项目和集合路径判断。应授予成员完成工作所需的最小范围。

| 角色或权限 | 管理能力 |
| --- | --- |
| 系统管理员 | 绕过访问检查，管理系统级设置和用户 |
| `project:write` | 管理项目、其集合以及全部集合范围资源 |
| `collection:write` | 管理一条集合路径及其集合范围资源 |
| 资源权限，例如 `audio:write` | 仅管理已授予范围内的该资源类型 |
| 读权限 | 查看已授予资源；写权限同时满足读权限 |

项目层资源权限会覆盖该项目下所有集合。`project:write` 覆盖项目中的集合和资源访问，`collection:write` 覆盖其子资源访问。父级写权限已覆盖的低层权限不应重复保存。

只有系统管理员可以授予 `project:write`。项目或集合管理者只能在自己管理的范围内委派权限。

## 管理项目和集合

在对应的 Data 视图中创建项目和集合。只有具有项目管理权限的用户可将集合关联到项目。媒体、站点、标注、审核和任务应位于其实际所属的集合范围内。

分配用户时，需要区分显式授予和继承访问：

- 项目读权限会使项目可见，但不会将每个集合都选为集合读者。
- 集合读权限还需要父项目读权限。
- 项目管理权限已覆盖所有集合，不应再添加重复的集合管理权限。

请在授予访问前，使用项目和集合视图检查关联关系和范围。

## 管理用户和权限

通过 Users 和权限控制，在项目或“项目-集合”路径上分配角色。全局 **Administrator**、**User** 是系统身份；Viewer、Annotator、Reviewer、Manager、Custom 只对当前路径生效。同一个 Collection 挂在另一个 Project 下时是独立路径。

| 路径角色 | 权限 |
| --- | --- |
| Viewer | 读取该路径内全部 Media、Site、Annotation、Review |
| Annotator | 读取 Media 和 Site；创建、维护本人 Annotation |
| Reviewer | 读取全部 Annotation、Review；创建、维护本人 Review |
| Manager | 管理该项目或集合路径内全部资源 |
| Custom | 由管理员配置显式权限 |

只有先选择 **Custom** 才能编辑单项权限。Annotation 和 Review 的 **Own** 仅表示本人创建的对象，**All** 表示路径内所有对象。项目权限会继承到已关联集合；集合只能追加，不能降低继承权限。`public_access`、`public_tags` 始终只读，public tags 不会公开 Review。

运行时授权基于当前“项目-集合”路径的有效权限，并按单一业务动作判断。对象接口返回的资源专属 capabilities 与写接口使用同一授权策略，因此按钮禁用和服务端拒绝遵循同一规则；缺失的 capability 默认视为无权限。

日常工作应只授予所需资源的读或写权限。成员需要管理集合中全部资源时使用集合管理权限；只有需要管理整个项目时才使用项目管理权限。项目与集合关联变化后应重新检查访问，因为集合授权受项目路径限制。

## 配置公开访问

公开访问仅提供读权限，且两个层级都必须正确配置：

- 项目公开本身不会公开其集合或媒体。
- 公共项目内集合的 `public_access` 会允许匿名读取该集合、其音频和站点。
- 公共项目内集合的 `public_tags` 会允许匿名读取标注。
- 两个公开选项都不会授予写权限。

共享公开项目链接前请复核这些设置，尤其是标注可能包含敏感观测信息时。

## 维护设置和数据

Settings 区域包含个人资料和偏好、传感器记录、记录器、麦克风、相机、镜头、分类单元、声音、服务器设置和系统日志。系统专用标签仅系统管理员可见。

请在项目工作需要前维护共享参考数据。优先更新既有记录，避免创建近似重复项；使用筛选和导出检查数据集。网络设置属于运行控制，仅授权管理员可修改。

### 设备关联（录音机–麦克风与相机–镜头）

- **存储位置**：兼容设备组合存储在 PostgreSQL 多对多关联表 `recorder_microphone`（`recorder_id`、`microphone_id`、`notes`）和 `camera_lens`（`camera_id`、`lens_id`、`notes`）中。
- **用途**：创建或编辑音频/照片传感器时，系统根据这两张关联表筛选可选的麦克风或镜头；保存传感器时也会自动确保对应的录音机–麦克风或相机–镜头组合已写入关联表。
- **编辑关联**：在 **Settings > Recorders** 或 **Settings > Cameras** 中勾选一台或多台设备并点击 **Link**（或在设备详情抽屉中点击 **Link**），即可查看全部麦克风/镜头及当前已勾选的关联项。勾选可新增关联、取消勾选可解除关联；单选设备时，每个已勾选项下方可直接编辑可选备注。多选设备时，部分已关联项显示为 `(✓)`，未点击时保持原有关联不变。
- **CSV 导出**：`recorders.csv`（`microphone_names`）与 `cameras.csv`（`lens_names`）均包含已关联设备名称（及备注）作为展示列；重新导入导出的 CSV 时会自动忽略这些仅用于展示的列。

## 配置联邦网络

联邦网络将多个 ecoSignal 实例连接到一个中心 **HUB**（`HOST`），在首页网络地图上展示各实例的位置和汇总统计。相关配置位于 **Settings > Server**（仅系统管理员可访问）。

### 配置项说明（`App URL`、`Host URL`、`Public`）

| 配置项 | 含义与作用 |
| --- | --- |
| `App URL` | **本实例**对外访问的基础地址，不含尾部路径或 `/api`（例如 `https://node-a.example.org`）。它是本节点在联邦中的唯一标识，也是网络地图跳转的链接地址。 |
| `Host URL` | **中心 HUB 实例**的基础地址，不含 `/api`（例如 `https://hub.example.org`）。若本实例**本身就是 HUB**，请留空（或与 `App URL` 相同）；填写其他实例的地址则表示本实例作为**子节点**向该 HUB 上报。 |
| `Public`（后端字段 `shared`） | 控制本节点是否出现在网络地图和 `GET /api/v1/network-nodes` 公开列表中。开启时必须填写 `Latitude` 和 `Longitude`。仅共享服务器名称、`App URL`、经纬度和汇总数量（用户、项目、集合、音频、照片、视频、标注、站点），不会共享媒体文件、标注或用户账号。关闭后，本节点会在本机与 HUB 上标记为隐藏（`shared = false`，HUB 保留记录但不再公开），而子节点自身的地图仍会显示其他公开联邦节点。 |

### 流量方向、端口与防火墙要求

- 通信流量严格为**子节点 → HUB 单向出站**：子节点主动访问 `<Host URL>/api/v1/network-nodes`（`POST` 用于注册与更新可见性，`GET` 用于拉取公开节点列表）。
- **HUB 永远不会主动连接子节点。** 子节点无需向 HUB 开放入站连接权限（用户浏览器点击地图标记时仍会直接访问各节点的 `App URL`）。
- 所需端口：放行子节点 `backend` 和 `worker` 容器到 HUB 公网 Web 入口的出站 TCP **443**（HTTPS）或 **80**（HTTP）端口（或 `Host URL` 中指定的自定义端口）。无需暴露后端 `28000` 端口，Nginx 或 Traefik 会反向代理 `/api/`。

### 节点注册、移除传播与同步时机

- **子节点保存设置**：会先在本地立即落库，随后向 `<Host URL>/api/v1/network-nodes` 发送 `POST` 注册请求。成功后，HUB 会写入/更新该节点并返回最新公开节点列表，子节点地图随之刷新。若注册失败（如端口被拦截、超时、TLS 异常或 HTTP 401 签名校验失败），本地配置仍会保存，但 **Settings > Server** 页面会直接弹出错误提示并显示持久警告横幅。
- **关闭 `Public` 移除节点**：保存后本机与 HUB 会立即隐藏该节点（HUB 将其 `shared` 置为 `false`，在 HUB 地图上立即消失，但保留数据库记录）。
- **其他子节点何时看到变化**：HUB **不会**向其他子节点主动推送变更。其他子节点通过 `GET <Host URL>/api/v1/network-nodes` 拉取最新列表时才会同步到新增、修改或移除：
  - **每天 02:00 UTC 定时同步**（由 interactive worker 执行）；
  - **worker 启动时**自动同步一次；
  - 管理员在 **Settings > Server** 点击 **Sync now**（调用 `POST /api/v1/network-node-sync-jobs`）**手动触发同步**；或
  - 该子节点管理员保存一次 **Settings > Server**。

  因此，下线或更新某个节点后，若未手动同步或重启 worker，其余子节点最长可能需要 **24 小时**才会看到变化。管理员也可通过 `DELETE /api/v1/network-nodes/{node_id}` 删除本机缓存中的陈旧远程节点记录（不可删除本地节点）。

### `Federation secret` 与轮换影响

- `Federation secret` 是 HUB 与各子节点共享的 256-bit 密钥，所有参与节点须配置完全一致的值。
- 子节点注册请求（`POST /api/v1/network-nodes`）会通过请求头 `X-Federation-Timestamp` 和 `X-Federation-Signature` 发送 `HMAC-SHA256(secret, "{timestamp}:{app_url}")` 签名，密钥本身不会在网络中传输。时间戳须在 HUB 服务器时间的 **±5 分钟（300 秒）**内，请保持各节点时钟已通过 NTP 同步。
- 若 HUB 未配置密钥，则会带警告地放行未签名注册请求（生产环境建议务必配置密钥）。公开的 `GET /api/v1/network-nodes` 拉取同步不校验密钥。
- 同一个联邦密钥还用于离线集合包的签名与验签。
- **轮换密钥的影响**：在 HUB 点击 **Generate new secret**（`POST /api/v1/network-secret-rotations`）后，旧密钥会立即失效。已注册节点仍留在 HUB 列表中，每日 `GET` 同步也不会中断；但子节点使用旧密钥发起的后续注册、资料更新或关闭 `Public` 等 `POST` 请求都会返回 **HTTP 401**，直到为该子节点同步更新新密钥并保存。使用旧密钥导出的离线集合包，在切换新密钥后也会验签失败，除非提供旧密钥或重新导出。

### 修改 `App URL` 的影响

- 本机与 HUB 均以 `app_url` 作为节点唯一标识。
- 在子节点本机修改 `App URL` 会直接更新本地节点记录。
- 但在 HUB 侧，由于注册接口按 `app_url` 执行 upsert，直接修改子节点的 `App URL` 会在 HUB 上**创建第二条新节点记录**，旧 `App URL` 记录会继续残留，导致地图和节点列表出现重复条目。
- 推荐的 `App URL` 变更步骤：
  1. 在仍保留旧 `App URL` 时，先关闭 **Public** 并保存，使旧记录在 HUB 上隐藏（或由 HUB 管理员调用 `DELETE /api/v1/network-nodes/{node_id}` 删除旧记录）；
  2. 将 `App URL` 修改为新地址，按需重新开启 **Public** 并保存；
  3. 其余子节点将在下次 02:00 UTC 定时同步或手动同步后清除旧条目。
- 若修改 **HUB 自身**的 `App URL`，需要同步更新所有子节点上的 `Host URL`。

## 使用批量数据导入

用户操作流程请参阅[用户指南](user-guide.zh.md)，本节说明排障和权限所需的运行约定。

支持的资源包括项目、集合、站点、媒体、标注、审核、索引日志、任务、用户、记录器、麦克风、相机、镜头、分类单元和声音分类记录；Queue 不支持导入。标准导入使用 `POST /api/v1/{resource}/imports` 的 `multipart/form-data`；集合包使用专门的导入流程。

| 字段 | 必填 | 含义 |
| --- | --- | --- |
| `file` | 是 | UTF-8 或 UTF-8-BOM `.csv`、`.txt`、`.json`；最大 20 MiB、50,000 条记录、256 列 |
| `dry_run` | 否，默认 `true` | `true` 只校验；`false` 仅在所有非跳过行有效时提交 |
| `project_id` | 依范围而定 | 用于访问检查的正项目 ID |
| `collection_id` | 依范围而定 | 正集合 ID；集合范围资源必填 |
| `media_type` | 仅媒体 | `audio` 或 `photo`，用于选择元数据 schema |

校验响应会提供来源格式、总数、成功数、跳过数、失败数、提交状态、逐行结果和全局错误。校验报告是临时结果，不会保存。项目导入需要系统管理员；集合导入需要 `project:write`；集合范围资源导入需要所选项目和集合路径上的对应资源写权限。公开读权限不能用于导入。

例如，分号分隔文件可以是：

```text
name;brand;version
Forest recorder;Example;2
```

TXT 文件也可以使用 JSON 对象数组：

```json
[
  {"name": "Forest recorder", "brand": "Example", "version": "2"}
]
```

成功校验会返回 HTTP 200 和临时报告，例如：

```json
{
  "code": 0,
  "message": "Import validation completed",
  "data": {
    "source_format": "delimited_text",
    "delimiter": ";",
    "dry_run": true,
    "total": 1,
    "succeeded": 1,
    "skipped": 0,
    "failed": 0,
    "committed": false,
    "rows": [{"row_number": 2, "status": "succeeded", "field": null, "reason": null}],
    "global_errors": []
  }
}
```

接口不会返回导入的密码值，也不会在逐行错误中包含密码。模板包含准确的表头和一行示例数据。Settings 主数据导入以及离线集合包导出/导入（`POST /api/v1/collection-bundle-exports`、`POST /api/v1/data-imports`）均仅限系统管理员。

## 使用 Queue 和监控

Queue 是后台上传、分析、导入、导出等工作的运行依据。请根据状态、数量、警告和错误判断是否需要处理，不要只根据上传抽屉判断任务是否完成。

服务健康、错误报告、指标和仪表盘请参阅[可观测性操作文档](observability.zh.md)。生产环境应通过内部网络或网关保护指标。部署、迁移和恢复流程请参阅[运维指南](operations-guide.zh.md)。

## 相关文档

- [用户指南](user-guide.zh.md)：日常应用工作流
- [运维指南](operations-guide.zh.md)：部署、迁移和恢复
- [可观测性操作文档](observability.zh.md)：监控设置
- [文档首页](../README_ZH.md)
