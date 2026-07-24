"""Generated from protocol/v2.json. Do not edit."""

from typing import Any, Literal, TypeAlias

from typing_extensions import NotRequired, TypedDict

PROTOCOL_VERSION: Literal["2.0"] = "2.0"
PROTOCOL_TYPE_DEFINITIONS: dict[str, dict[str, Any]] = {'PermissionProfile': {'enum': ['read-only', 'workspace-write', 'danger-full-access']}, 'ThreadStatus': {'enum': ['idle', 'running', 'closed']}, 'ProtocolTurnStatus': {'enum': ['running', 'completed', 'interrupted', 'failed', 'limited']}, 'ApprovalDecision': {'enum': ['approve', 'reject']}, 'ApprovalScope': {'enum': ['once', 'turn', 'thread']}, 'CommandExecutionApprovalDecision': {'enum': ['accept', 'acceptForSession', 'decline', 'cancel']}, 'FileChangeApprovalDecision': {'enum': ['accept', 'acceptForSession', 'decline', 'cancel']}, 'TurnApprovalPolicy': {'enum': ['untrusted', 'on-request', 'never']}, 'ReasoningSummary': {'enum': ['auto', 'concise', 'detailed', 'none']}, 'Personality': {'enum': ['none', 'friendly', 'pragmatic']}, 'NetworkAccess': {'enum': ['restricted', 'enabled']}, 'ApprovalsReviewer': {'enum': ['user', 'auto_review', 'guardian_subagent']}, 'AdditionalContextKind': {'enum': ['untrusted', 'application']}, 'AdditionalContextEntry': {'fields': {'value': 'string', 'kind': 'AdditionalContextKind'}}, 'AdditionalContext': {'map': 'AdditionalContextEntry'}, 'CollaborationModeKind': {'enum': ['plan', 'default']}, 'CollaborationSettings': {'fields': {'model': 'string', 'reasoning_effort': 'string|null', 'developer_instructions': 'string|null'}}, 'CollaborationMode': {'fields': {'mode': 'CollaborationModeKind', 'settings': 'CollaborationSettings'}}, 'SandboxPolicy': {'variants': [{'type': 'dangerFullAccess'}, {'type': 'readOnly', 'fields': {'networkAccess?': 'boolean'}}, {'type': 'externalSandbox', 'fields': {'networkAccess?': 'NetworkAccess'}}, {'type': 'workspaceWrite', 'fields': {'writableRoots?': 'string[]', 'networkAccess?': 'boolean', 'excludeTmpdirEnvVar?': 'boolean', 'excludeSlashTmp?': 'boolean'}}]}, 'Thread': {'fields': {'id': 'string', 'cwd': 'string', 'status': 'ThreadStatus', 'name': 'string', 'goal': 'string', 'model': 'string', 'permission_profile': 'PermissionProfile', 'git_info': 'JsonObject', 'approval_policy': 'string', 'network_access': 'boolean', 'reasoning_effort': 'string', 'reasoning_summary': 'string', 'service_tier': 'string|null', 'personality': 'string', 'collaboration_mode': 'string', 'developer_instructions': 'string', 'additional_context': 'AdditionalContext', 'parent_thread_id': 'string|null', 'forked_from_id': 'string|null', 'archived': 'boolean', 'created_at': 'number', 'updated_at': 'number', 'last_seq': 'integer'}}, 'Turn': {'fields': {'id': 'string', 'thread_id': 'string', 'kind': 'string', 'context': 'JsonObject', 'status': 'ProtocolTurnStatus', 'started_at': 'number', 'ended_at': 'number|null', 'usage': 'JsonObject', 'error': 'string', 'final_output': 'string'}}, 'ImageDetail': {'enum': ['auto', 'low', 'high', 'original']}, 'ByteRange': {'fields': {'start': 'integer', 'end': 'integer'}}, 'TextElement': {'fields': {'byteRange': 'ByteRange', 'placeholder': 'string|null'}}, 'UserInput': {'variants': [{'type': 'text', 'fields': {'text': 'string', 'text_elements?': 'TextElement[]'}}, {'type': 'image', 'fields': {'url': 'string', 'detail?': 'ImageDetail'}}, {'type': 'localImage', 'fields': {'path': 'string', 'detail?': 'ImageDetail'}}, {'type': 'audio', 'fields': {'url': 'string'}}, {'type': 'localAudio', 'fields': {'path': 'string'}}, {'type': 'skill', 'fields': {'name': 'string', 'path': 'string'}}, {'type': 'mention', 'fields': {'name': 'string', 'path': 'string'}}]}, 'Item': {'fields': {'id': 'string', 'type': 'ItemType', 'status': 'string', 'content': 'string|UserInput[]', 'summary': 'string', 'output': 'string', 'callId': 'string', 'name': 'string', 'isError': 'boolean', 'metadata': 'JsonObject'}}, 'Event': {'fields': {'id': 'string', 'thread_id': 'string', 'turn_id': 'string|null', 'seq': 'integer', 'type': 'EventType', 'timestamp': 'number', 'data': 'JsonObject'}}, 'TerminalSession': {'fields': {'id': 'string', 'cwd': 'string', 'pid': 'integer', 'running': 'boolean', 'returncode': 'integer|null', 'output': 'string', 'offset': 'integer'}}, 'DiffFile': {'fields': {'status': 'string', 'path': 'string'}}, 'ClientInfo': {'fields': {'name': 'string', 'title': 'string|null', 'version': 'string'}}, 'InitializeCapabilities': {'fields': {'experimentalApi': 'boolean', 'requestAttestation': 'boolean', 'mcpServerOpenaiFormElicitation?': 'boolean', 'optOutNotificationMethods?': 'string[]|null'}}, 'CodexThreadStatus': {'variants': [{'type': 'notLoaded'}, {'type': 'idle'}, {'type': 'systemError'}, {'type': 'active', 'fields': {'activeFlags': 'string[]'}}]}, 'CodexTurnStatus': {'enum': ['inProgress', 'completed', 'interrupted', 'failed']}, 'CodexTurnItemsView': {'enum': ['notLoaded', 'summary', 'full']}, 'CommandExecutionSource': {'enum': ['agent', 'userShell', 'unifiedExecStartup', 'unifiedExecInteraction']}, 'CommandExecutionStatus': {'enum': ['inProgress', 'completed', 'failed', 'declined']}, 'PatchApplyStatus': {'enum': ['inProgress', 'completed', 'failed', 'declined']}, 'ReviewDelivery': {'enum': ['inline', 'detached']}, 'ReviewTarget': {'variants': [{'type': 'uncommittedChanges'}, {'type': 'baseBranch', 'fields': {'branch': 'string'}}, {'type': 'commit', 'fields': {'sha': 'string', 'title?': 'string|null'}}, {'type': 'custom', 'fields': {'instructions': 'string'}}]}, 'PatchChangeKind': {'variants': [{'type': 'add'}, {'type': 'delete'}, {'type': 'update', 'fields': {'move_path': 'string|null'}}]}, 'CodexTurnError': {'fields': {'message': 'string', 'codexErrorInfo': 'JsonObject|null', 'additionalDetails': 'string|null'}}, 'CodexGitInfo': {'fields': {'sha': 'string|null', 'branch': 'string|null', 'originUrl': 'string|null'}}, 'FileUpdateChange': {'fields': {'path': 'string', 'kind': 'PatchChangeKind', 'diff': 'string'}}, 'ThreadItem': {'variants': [{'type': 'userMessage', 'fields': {'id': 'string', 'clientId': 'string|null', 'content': 'UserInput[]'}}, {'type': 'agentMessage', 'fields': {'id': 'string', 'text': 'string', 'phase': 'string|null', 'memoryCitation': 'JsonObject|null'}}, {'type': 'reasoning', 'fields': {'id': 'string', 'summary': 'string[]', 'content': 'string[]'}}, {'type': 'reviewFinding', 'fields': {'id': 'string', 'title': 'string', 'body': 'string', 'file': 'string', 'start': 'integer|null', 'end': 'integer|null', 'priority': 'integer'}}, {'type': 'commandExecution', 'fields': {'id': 'string', 'command': 'string', 'cwd': 'string', 'processId': 'string|null', 'source': 'CommandExecutionSource', 'status': 'CommandExecutionStatus', 'commandActions': 'JsonObject[]', 'aggregatedOutput': 'string|null', 'exitCode': 'integer|null', 'durationMs': 'number|null'}}, {'type': 'fileChange', 'fields': {'id': 'string', 'changes': 'FileUpdateChange[]', 'status': 'PatchApplyStatus'}}, {'type': 'contextCompaction', 'fields': {'id': 'string'}}]}, 'CodexTurn': {'fields': {'id': 'string', 'items': 'ThreadItem[]', 'itemsView': 'CodexTurnItemsView', 'status': 'CodexTurnStatus', 'error': 'CodexTurnError|null', 'startedAt': 'number|null', 'completedAt': 'number|null', 'durationMs': 'number|null'}}, 'CodexThread': {'fields': {'id': 'string', 'sessionId': 'string', 'forkedFromId': 'string|null', 'parentThreadId': 'string|null', 'preview': 'string', 'ephemeral': 'boolean', 'modelProvider': 'string', 'createdAt': 'number', 'updatedAt': 'number', 'recencyAt': 'number|null', 'status': 'CodexThreadStatus', 'path': 'string|null', 'cwd': 'string', 'cliVersion': 'string', 'source': 'string', 'threadSource': 'string|null', 'agentNickname': 'string|null', 'agentRole': 'string|null', 'gitInfo': 'CodexGitInfo|null', 'name': 'string|null', 'turns': 'CodexTurn[]'}}, 'CodexThreadGoalStatus': {'enum': ['active', 'paused', 'blocked', 'usageLimited', 'budgetLimited', 'complete']}, 'CodexThreadGoal': {'fields': {'threadId': 'string', 'objective': 'string', 'status': 'CodexThreadGoalStatus', 'tokenBudget': 'integer|null', 'tokensUsed': 'integer', 'timeUsedSeconds': 'integer', 'createdAt': 'number', 'updatedAt': 'number'}}, 'JsonObject': {'map': 'unknown'}, 'WorkspaceEntry': {'fields': {'name': 'string', 'path': 'string', 'type': 'string', 'size': 'integer', 'mtime': 'number'}}, 'EventType': {'enum': ['thread/started', 'thread/name/updated', 'thread/goal/updated', 'thread/goal/cleared', 'thread/model/updated', 'thread/permissions/updated', 'thread/context/updated', 'thread/archived', 'thread/unarchived', 'thread/forked', 'turn/started', 'turn/completed', 'turn/failed', 'turn/interrupted', 'turn/limited', 'item/created', 'item/started', 'item/delta', 'item/completed', 'item/tool_started', 'item/tool_completed', 'item/tool_interrupted', 'item/model_response', 'approval/required', 'approval/resolved', 'model/call_started', 'model/call_completed', 'model/call_failed', 'agent/checkpoint', 'agent/spawned', 'client/command', 'git/action']}, 'ItemType': {'enum': ['user_message', 'assistant_message', 'reasoning', 'tool', 'approval', 'review_finding', 'compaction', 'error', 'model_attempt', 'checkpoint', 'model_response', 'client_command', 'user_shell']}, 'InitializeResponse': {'fields': {'userAgent': 'string', 'codexHome': 'string', 'platformFamily': 'string', 'platformOs': 'string', 'protocolVersion': 'string', 'serverInfo': 'JsonObject', 'capabilities': 'JsonObject'}}, 'ThreadStartResponse': {'fields': {'thread': 'CodexThread'}}, 'ThreadResumeResponse': {'fields': {'thread': 'CodexThread', 'model': 'string', 'permissionProfile': 'PermissionProfile', 'usage': 'JsonObject', 'turns': 'CodexTurn[]', 'items': 'ThreadItem[]', 'events': 'Event[]', 'cursor': 'integer', 'pendingApprovals': 'JsonObject[]'}}, 'ThreadReadResponse': {'fields': {'thread': 'CodexThread', 'model': 'string', 'permissionProfile': 'PermissionProfile', 'usage': 'JsonObject', 'turns?': 'CodexTurn[]', 'items?': 'ThreadItem[]'}}, 'ThreadListResponse': {'fields': {'data': 'CodexThread[]'}}, 'ThreadStatusResponse': {'fields': {'thread': 'CodexThread', 'permissionProfile': 'PermissionProfile', 'usage': 'JsonObject', 'mode': 'string', 'maturity': 'string', 'model': 'JsonObject', 'calls': 'JsonObject', 'activity': 'JsonObject', 'sandbox': 'JsonObject', 'git': 'JsonObject'}}, 'ThreadForkResponse': {'fields': {'thread': 'CodexThread'}}, 'ThreadNameSetResponse': {'fields': {'thread': 'CodexThread'}}, 'ThreadGoalSetResponse': {'fields': {'thread': 'CodexThread'}}, 'ThreadGoalGetResponse': {'fields': {'goal': 'string'}}, 'ThreadGoalClearResponse': {'fields': {'thread': 'CodexThread'}}, 'ThreadPermissionsSetResponse': {'fields': {'thread': 'CodexThread'}}, 'ThreadModelSetResponse': {'fields': {'thread': 'CodexThread'}}, 'ThreadArchiveResponse': {'fields': {'thread': 'CodexThread'}}, 'ThreadUnarchiveResponse': {'fields': {'thread': 'CodexThread'}}, 'ThreadDeleteResponse': {'fields': {}}, 'ThreadCompactStartResponse': {'fields': {}}, 'ThreadEventsListResponse': {'fields': {'data': 'Event[]'}}, 'TurnStartResponse': {'fields': {'turn': 'CodexTurn'}}, 'TurnReadResponse': {'fields': {'turn': 'CodexTurn'}}, 'TurnListResponse': {'fields': {'data': 'CodexTurn[]'}}, 'TurnSteerResponse': {'fields': {'turnId': 'string'}}, 'TurnInterruptResponse': {'fields': {}}, 'ApprovalListResponse': {'fields': {'data': 'JsonObject[]'}}, 'GitDiffResponse': {'fields': {'available': 'boolean', 'patch': 'string', 'files': 'DiffFile[]', 'dirty': 'boolean', 'truncated': 'boolean', 'source?': 'string'}}, 'GitActionResponse': {'fields': {'output': 'string', 'returncode': 'integer'}}, 'WorkspaceListResponse': {'fields': {'root': 'string', 'path': 'string', 'entries': 'WorkspaceEntry[]'}}, 'WorkspaceReadResponse': {'fields': {'path': 'string', 'binary': 'boolean', 'truncated': 'boolean', 'content': 'string', 'size': 'integer', 'mtime': 'number'}}, 'WorkspaceWriteResponse': {'fields': {'path': 'string', 'size': 'integer', 'mtime': 'number'}}, 'WorkspacePickDirectoryResponse': {'fields': {'path': 'string'}}, 'WorkspacePickFilesResponse': {'fields': {'paths': 'string[]'}}, 'WorkspaceImportResponse': {'fields': {'root': 'string', 'written': 'JsonObject[]'}}, 'WorkspaceImportFromDialogResponse': {'fields': {'root': 'string', 'written': 'JsonObject[]', 'cancelled': 'boolean'}}, 'ReviewStartResponse': {'fields': {'turn': 'CodexTurn', 'reviewThreadId': 'string'}}, 'AgentSpawnResponse': {'fields': {'thread': 'CodexThread'}}, 'AgentListResponse': {'fields': {'data': 'JsonObject[]'}}, 'AgentSteerResponse': {'fields': {'turnId': 'string'}}, 'AgentInterruptResponse': {'fields': {'thread': 'CodexThread'}}, 'AgentCloseResponse': {'fields': {'thread': 'CodexThread'}}, 'SkillsListResponse': {'fields': {'data': 'JsonObject[]'}}, 'SkillsReadResponse': {'fields': {'skill': 'JsonObject'}}, 'HooksListResponse': {'fields': {'data': 'JsonObject[]'}}, 'PluginListResponse': {'fields': {'data': 'JsonObject[]'}}, 'PluginInstallResponse': {'fields': {'plugin': 'JsonObject'}}, 'PluginUninstallResponse': {'fields': {}}, 'McpServerConfigureResponse': {'fields': {}}, 'McpServerRemoveResponse': {'fields': {}}, 'McpServerStatusListResponse': {'fields': {'data': 'JsonObject[]'}}, 'McpServerToolsListResponse': {'fields': {'data': 'JsonObject[]'}}, 'McpServerToolCallResponse': {'fields': {'result': 'unknown'}}, 'McpServerResourcesListResponse': {'fields': {'data': 'JsonObject[]'}}, 'McpServerResourceReadResponse': {'fields': {'resource': 'JsonObject'}}, 'McpServerPromptsListResponse': {'fields': {'data': 'JsonObject[]'}}, 'McpServerPromptGetResponse': {'fields': {'prompt': 'JsonObject'}}, 'ClientCommandResponse': {'fields': {'accepted': 'boolean', 'handled': 'boolean', 'command': 'string', 'event': 'Event'}}, 'ClientCommandListResponse': {'fields': {'data': 'JsonObject[]'}}, 'CommandExecResponse': {'fields': {'session': 'TerminalSession'}}, 'CommandReadResponse': {'fields': {'session': 'TerminalSession'}}, 'CommandWriteResponse': {'fields': {'session': 'TerminalSession'}}, 'CommandResizeResponse': {'fields': {'session': 'TerminalSession'}}, 'CommandTerminateResponse': {'fields': {'session': 'TerminalSession'}}, 'CommandListResponse': {'fields': {'data': 'TerminalSession[]'}}, 'AutomationCreateResponse': {'fields': {'automation': 'JsonObject'}}, 'AutomationListResponse': {'fields': {'data': 'JsonObject[]'}}, 'AutomationDeleteResponse': {'fields': {}}, 'BrowserActionResponse': {'fields': {'result': 'JsonObject'}}, 'MemoryReadResponse': {'fields': {'data': 'JsonObject'}}, 'MemoryWriteResponse': {'fields': {'data': 'JsonObject'}}, 'MemoryDeleteResponse': {'fields': {'data': 'JsonObject'}}, 'ConfigReadResponse': {'fields': {'config': 'JsonObject', 'cwd': 'string', 'sources': 'string[]', 'projectTrusted': 'boolean'}}, 'ConfigValueWriteResponse': {'fields': {'path': 'string'}}, 'ConfigBatchWriteResponse': {'fields': {'path': 'string'}}, 'ItemCommandExecutionRequestApprovalResponse': {'fields': {'decision': 'CommandExecutionApprovalDecision'}}, 'ItemFileChangeRequestApprovalResponse': {'fields': {'decision': 'FileChangeApprovalDecision'}}}
RequestId: TypeAlias = int | str
RpcMethod = Literal[
    "initialize",
    "thread/start",
    "thread/resume",
    "thread/read",
    "thread/list",
    "thread/status",
    "thread/fork",
    "thread/name/set",
    "thread/goal/set",
    "thread/goal/get",
    "thread/goal/clear",
    "thread/permissions/set",
    "thread/model/set",
    "thread/archive",
    "thread/unarchive",
    "thread/delete",
    "thread/compact/start",
    "thread/events/list",
    "turn/start",
    "turn/read",
    "turn/list",
    "turn/steer",
    "turn/interrupt",
    "approval/list",
    "approval/resolve",
    "git/diff",
    "git/action",
    "workspace/list",
    "workspace/read",
    "workspace/write",
    "workspace/pickDirectory",
    "workspace/pickFiles",
    "workspace/import",
    "workspace/importFromDialog",
    "review/start",
    "agent/spawn",
    "agent/list",
    "agent/wait",
    "agent/steer",
    "agent/interrupt",
    "agent/close",
    "skills/list",
    "skills/read",
    "hooks/list",
    "plugin/list",
    "plugin/install",
    "plugin/uninstall",
    "mcpServer/configure",
    "mcpServer/remove",
    "mcpServerStatus/list",
    "mcpServer/tools/list",
    "mcpServer/tool/call",
    "mcpServer/resources/list",
    "mcpServer/resource/read",
    "mcpServer/prompts/list",
    "mcpServer/prompt/get",
    "client/command",
    "client/command/list",
    "command/exec",
    "command/read",
    "command/write",
    "command/resize",
    "command/terminate",
    "command/list",
    "automation/create",
    "automation/list",
    "automation/delete",
    "browser/action",
    "memory/read",
    "memory/write",
    "memory/delete",
    "config/read",
    "config/value/write",
    "config/batchWrite",
    "doctor",
]
ClientNotificationMethod = Literal[
    "initialized",
]
ServerNotificationMethod = Literal[
    "error",
    "thread/started",
    "thread/name/updated",
    "thread/goal/updated",
    "thread/goal/cleared",
    "thread/model/updated",
    "thread/permissions/updated",
    "thread/archived",
    "thread/unarchived",
    "turn/started",
    "turn/completed",
    "item/started",
    "item/completed",
    "item/agentMessage/delta",
    "item/reasoning/textDelta",
    "item/reasoning/summaryTextDelta",
    "item/commandExecution/outputDelta",
    "thread/compacted",
    "agent/spawned",
]
ServerRequestMethod = Literal[
    "item/commandExecution/requestApproval",
    "item/fileChange/requestApproval",
]
EventType = Literal[
    "thread/started",
    "thread/name/updated",
    "thread/goal/updated",
    "thread/goal/cleared",
    "thread/model/updated",
    "thread/permissions/updated",
    "thread/context/updated",
    "thread/archived",
    "thread/unarchived",
    "thread/forked",
    "turn/started",
    "turn/completed",
    "turn/failed",
    "turn/interrupted",
    "turn/limited",
    "item/created",
    "item/started",
    "item/delta",
    "item/completed",
    "item/tool_started",
    "item/tool_completed",
    "item/tool_interrupted",
    "item/model_response",
    "approval/required",
    "approval/resolved",
    "model/call_started",
    "model/call_completed",
    "model/call_failed",
    "agent/checkpoint",
    "agent/spawned",
    "client/command",
    "git/action",
]
ItemType = Literal[
    "user_message",
    "assistant_message",
    "reasoning",
    "tool",
    "approval",
    "review_finding",
    "compaction",
    "error",
    "model_attempt",
    "checkpoint",
    "model_response",
    "client_command",
    "user_shell",
]

PermissionProfile: TypeAlias = Literal[
    "read-only",
    "workspace-write",
    "danger-full-access",
]

ThreadStatus: TypeAlias = Literal[
    "idle",
    "running",
    "closed",
]

ProtocolTurnStatus: TypeAlias = Literal[
    "running",
    "completed",
    "interrupted",
    "failed",
    "limited",
]

ApprovalDecision: TypeAlias = Literal[
    "approve",
    "reject",
]

ApprovalScope: TypeAlias = Literal[
    "once",
    "turn",
    "thread",
]

CommandExecutionApprovalDecision: TypeAlias = Literal[
    "accept",
    "acceptForSession",
    "decline",
    "cancel",
]

FileChangeApprovalDecision: TypeAlias = Literal[
    "accept",
    "acceptForSession",
    "decline",
    "cancel",
]

TurnApprovalPolicy: TypeAlias = Literal[
    "untrusted",
    "on-request",
    "never",
]

ReasoningSummary: TypeAlias = Literal[
    "auto",
    "concise",
    "detailed",
    "none",
]

Personality: TypeAlias = Literal[
    "none",
    "friendly",
    "pragmatic",
]

NetworkAccess: TypeAlias = Literal[
    "restricted",
    "enabled",
]

ApprovalsReviewer: TypeAlias = Literal[
    "user",
    "auto_review",
    "guardian_subagent",
]

AdditionalContextKind: TypeAlias = Literal[
    "untrusted",
    "application",
]

AdditionalContext: TypeAlias = dict[str, "AdditionalContextEntry"]

CollaborationModeKind: TypeAlias = Literal[
    "plan",
    "default",
]

ImageDetail: TypeAlias = Literal[
    "auto",
    "low",
    "high",
    "original",
]

CodexTurnStatus: TypeAlias = Literal[
    "inProgress",
    "completed",
    "interrupted",
    "failed",
]

CodexTurnItemsView: TypeAlias = Literal[
    "notLoaded",
    "summary",
    "full",
]

CommandExecutionSource: TypeAlias = Literal[
    "agent",
    "userShell",
    "unifiedExecStartup",
    "unifiedExecInteraction",
]

CommandExecutionStatus: TypeAlias = Literal[
    "inProgress",
    "completed",
    "failed",
    "declined",
]

PatchApplyStatus: TypeAlias = Literal[
    "inProgress",
    "completed",
    "failed",
    "declined",
]

ReviewDelivery: TypeAlias = Literal[
    "inline",
    "detached",
]

CodexThreadGoalStatus: TypeAlias = Literal[
    "active",
    "paused",
    "blocked",
    "usageLimited",
    "budgetLimited",
    "complete",
]

JsonObject: TypeAlias = dict[str, Any]

class AdditionalContextEntry(TypedDict):
    value: str
    kind: AdditionalContextKind

class CollaborationSettings(TypedDict):
    model: str
    reasoning_effort: str | None
    developer_instructions: str | None

class CollaborationMode(TypedDict):
    mode: CollaborationModeKind
    settings: CollaborationSettings

class SandboxPolicyDangerFullAccess(TypedDict):
    type: Literal['dangerFullAccess']

class SandboxPolicyReadOnly(TypedDict):
    type: Literal['readOnly']
    networkAccess: NotRequired[bool]

class SandboxPolicyExternalSandbox(TypedDict):
    type: Literal['externalSandbox']
    networkAccess: NotRequired[NetworkAccess]

class SandboxPolicyWorkspaceWrite(TypedDict):
    type: Literal['workspaceWrite']
    writableRoots: NotRequired[list[str]]
    networkAccess: NotRequired[bool]
    excludeTmpdirEnvVar: NotRequired[bool]
    excludeSlashTmp: NotRequired[bool]

SandboxPolicy: TypeAlias = SandboxPolicyDangerFullAccess | SandboxPolicyReadOnly | SandboxPolicyExternalSandbox | SandboxPolicyWorkspaceWrite

class Thread(TypedDict):
    id: str
    cwd: str
    status: ThreadStatus
    name: str
    goal: str
    model: str
    permission_profile: PermissionProfile
    git_info: JsonObject
    approval_policy: str
    network_access: bool
    reasoning_effort: str
    reasoning_summary: str
    service_tier: str | None
    personality: str
    collaboration_mode: str
    developer_instructions: str
    additional_context: AdditionalContext
    parent_thread_id: str | None
    forked_from_id: str | None
    archived: bool
    created_at: float
    updated_at: float
    last_seq: int

class Turn(TypedDict):
    id: str
    thread_id: str
    kind: str
    context: JsonObject
    status: ProtocolTurnStatus
    started_at: float
    ended_at: float | None
    usage: JsonObject
    error: str
    final_output: str

class ByteRange(TypedDict):
    start: int
    end: int

class TextElement(TypedDict):
    byteRange: ByteRange
    placeholder: str | None

class UserInputText(TypedDict):
    type: Literal['text']
    text: str
    text_elements: NotRequired[list[TextElement]]

class UserInputImage(TypedDict):
    type: Literal['image']
    url: str
    detail: NotRequired[ImageDetail]

class UserInputLocalImage(TypedDict):
    type: Literal['localImage']
    path: str
    detail: NotRequired[ImageDetail]

class UserInputAudio(TypedDict):
    type: Literal['audio']
    url: str

class UserInputLocalAudio(TypedDict):
    type: Literal['localAudio']
    path: str

class UserInputSkill(TypedDict):
    type: Literal['skill']
    name: str
    path: str

class UserInputMention(TypedDict):
    type: Literal['mention']
    name: str
    path: str

UserInput: TypeAlias = UserInputText | UserInputImage | UserInputLocalImage | UserInputAudio | UserInputLocalAudio | UserInputSkill | UserInputMention

class Item(TypedDict):
    id: str
    type: ItemType
    status: str
    content: str | list[UserInput]
    summary: str
    output: str
    callId: str
    name: str
    isError: bool
    metadata: JsonObject

class Event(TypedDict):
    id: str
    thread_id: str
    turn_id: str | None
    seq: int
    type: EventType
    timestamp: float
    data: JsonObject

class TerminalSession(TypedDict):
    id: str
    cwd: str
    pid: int
    running: bool
    returncode: int | None
    output: str
    offset: int

class DiffFile(TypedDict):
    status: str
    path: str

class ClientInfo(TypedDict):
    name: str
    title: str | None
    version: str

class InitializeCapabilities(TypedDict):
    experimentalApi: bool
    requestAttestation: bool
    mcpServerOpenaiFormElicitation: NotRequired[bool]
    optOutNotificationMethods: NotRequired[list[str] | None]

class CodexThreadStatusNotLoaded(TypedDict):
    type: Literal['notLoaded']

class CodexThreadStatusIdle(TypedDict):
    type: Literal['idle']

class CodexThreadStatusSystemError(TypedDict):
    type: Literal['systemError']

class CodexThreadStatusActive(TypedDict):
    type: Literal['active']
    activeFlags: list[str]

CodexThreadStatus: TypeAlias = CodexThreadStatusNotLoaded | CodexThreadStatusIdle | CodexThreadStatusSystemError | CodexThreadStatusActive

class ReviewTargetUncommittedChanges(TypedDict):
    type: Literal['uncommittedChanges']

class ReviewTargetBaseBranch(TypedDict):
    type: Literal['baseBranch']
    branch: str

class ReviewTargetCommit(TypedDict):
    type: Literal['commit']
    sha: str
    title: NotRequired[str | None]

class ReviewTargetCustom(TypedDict):
    type: Literal['custom']
    instructions: str

ReviewTarget: TypeAlias = ReviewTargetUncommittedChanges | ReviewTargetBaseBranch | ReviewTargetCommit | ReviewTargetCustom

class PatchChangeKindAdd(TypedDict):
    type: Literal['add']

class PatchChangeKindDelete(TypedDict):
    type: Literal['delete']

class PatchChangeKindUpdate(TypedDict):
    type: Literal['update']
    move_path: str | None

PatchChangeKind: TypeAlias = PatchChangeKindAdd | PatchChangeKindDelete | PatchChangeKindUpdate

class CodexTurnError(TypedDict):
    message: str
    codexErrorInfo: JsonObject | None
    additionalDetails: str | None

class CodexGitInfo(TypedDict):
    sha: str | None
    branch: str | None
    originUrl: str | None

class FileUpdateChange(TypedDict):
    path: str
    kind: PatchChangeKind
    diff: str

class ThreadItemUserMessage(TypedDict):
    type: Literal['userMessage']
    id: str
    clientId: str | None
    content: list[UserInput]

class ThreadItemAgentMessage(TypedDict):
    type: Literal['agentMessage']
    id: str
    text: str
    phase: str | None
    memoryCitation: JsonObject | None

class ThreadItemReasoning(TypedDict):
    type: Literal['reasoning']
    id: str
    summary: list[str]
    content: list[str]

class ThreadItemReviewFinding(TypedDict):
    type: Literal['reviewFinding']
    id: str
    title: str
    body: str
    file: str
    start: int | None
    end: int | None
    priority: int

class ThreadItemCommandExecution(TypedDict):
    type: Literal['commandExecution']
    id: str
    command: str
    cwd: str
    processId: str | None
    source: CommandExecutionSource
    status: CommandExecutionStatus
    commandActions: list[JsonObject]
    aggregatedOutput: str | None
    exitCode: int | None
    durationMs: float | None

class ThreadItemFileChange(TypedDict):
    type: Literal['fileChange']
    id: str
    changes: list[FileUpdateChange]
    status: PatchApplyStatus

class ThreadItemContextCompaction(TypedDict):
    type: Literal['contextCompaction']
    id: str

ThreadItem: TypeAlias = ThreadItemUserMessage | ThreadItemAgentMessage | ThreadItemReasoning | ThreadItemReviewFinding | ThreadItemCommandExecution | ThreadItemFileChange | ThreadItemContextCompaction

class CodexTurn(TypedDict):
    id: str
    items: list[ThreadItem]
    itemsView: CodexTurnItemsView
    status: CodexTurnStatus
    error: CodexTurnError | None
    startedAt: float | None
    completedAt: float | None
    durationMs: float | None

class CodexThread(TypedDict):
    id: str
    sessionId: str
    forkedFromId: str | None
    parentThreadId: str | None
    preview: str
    ephemeral: bool
    modelProvider: str
    createdAt: float
    updatedAt: float
    recencyAt: float | None
    status: CodexThreadStatus
    path: str | None
    cwd: str
    cliVersion: str
    source: str
    threadSource: str | None
    agentNickname: str | None
    agentRole: str | None
    gitInfo: CodexGitInfo | None
    name: str | None
    turns: list[CodexTurn]

class CodexThreadGoal(TypedDict):
    threadId: str
    objective: str
    status: CodexThreadGoalStatus
    tokenBudget: int | None
    tokensUsed: int
    timeUsedSeconds: int
    createdAt: float
    updatedAt: float

class WorkspaceEntry(TypedDict):
    name: str
    path: str
    type: str
    size: int
    mtime: float

class InitializeParams(TypedDict):
    clientInfo: ClientInfo
    capabilities: InitializeCapabilities | None

class InitializeResponse(TypedDict):
    userAgent: str
    codexHome: str
    platformFamily: str
    platformOs: str
    protocolVersion: str
    serverInfo: JsonObject
    capabilities: JsonObject

class InitializeRequest(TypedDict):
    method: Literal["initialize"]
    id: RequestId
    params: InitializeParams

class ThreadStartParams(TypedDict):
    cwd: NotRequired[str]
    name: NotRequired[str]
    model: NotRequired[str]
    permissionProfile: NotRequired[PermissionProfile]
    confirmed: NotRequired[bool]

class ThreadStartResponse(TypedDict):
    thread: CodexThread

class ThreadStartRequest(TypedDict):
    method: Literal["thread/start"]
    id: RequestId
    params: ThreadStartParams

class ThreadResumeParams(TypedDict):
    threadId: str

class ThreadResumeResponse(TypedDict):
    thread: CodexThread
    model: str
    permissionProfile: PermissionProfile
    usage: JsonObject
    turns: list[CodexTurn]
    items: list[ThreadItem]
    events: list[Event]
    cursor: int
    pendingApprovals: list[JsonObject]

class ThreadResumeRequest(TypedDict):
    method: Literal["thread/resume"]
    id: RequestId
    params: ThreadResumeParams

class ThreadReadParams(TypedDict):
    threadId: str
    includeTurns: NotRequired[bool]
    includeItems: NotRequired[bool]

class ThreadReadResponse(TypedDict):
    thread: CodexThread
    model: str
    permissionProfile: PermissionProfile
    usage: JsonObject
    turns: NotRequired[list[CodexTurn]]
    items: NotRequired[list[ThreadItem]]

class ThreadReadRequest(TypedDict):
    method: Literal["thread/read"]
    id: RequestId
    params: ThreadReadParams

class ThreadListParams(TypedDict):
    archived: NotRequired[bool | None]
    searchTerm: NotRequired[str]

class ThreadListResponse(TypedDict):
    data: list[CodexThread]

class ThreadListRequest(TypedDict):
    method: Literal["thread/list"]
    id: RequestId
    params: ThreadListParams

class ThreadStatusParams(TypedDict):
    threadId: str

class ThreadStatusResponse(TypedDict):
    thread: CodexThread
    permissionProfile: PermissionProfile
    usage: JsonObject
    mode: str
    maturity: str
    model: JsonObject
    calls: JsonObject
    activity: JsonObject
    sandbox: JsonObject
    git: JsonObject

class ThreadStatusRequest(TypedDict):
    method: Literal["thread/status"]
    id: RequestId
    params: ThreadStatusParams

class ThreadForkParams(TypedDict):
    threadId: str
    lastTurnId: NotRequired[str | None]
    beforeTurnId: NotRequired[str | None]

class ThreadForkResponse(TypedDict):
    thread: CodexThread

class ThreadForkRequest(TypedDict):
    method: Literal["thread/fork"]
    id: RequestId
    params: ThreadForkParams

class ThreadNameSetParams(TypedDict):
    threadId: str
    name: str

class ThreadNameSetResponse(TypedDict):
    thread: CodexThread

class ThreadNameSetRequest(TypedDict):
    method: Literal["thread/name/set"]
    id: RequestId
    params: ThreadNameSetParams

class ThreadGoalSetParams(TypedDict):
    threadId: str
    goal: str

class ThreadGoalSetResponse(TypedDict):
    thread: CodexThread

class ThreadGoalSetRequest(TypedDict):
    method: Literal["thread/goal/set"]
    id: RequestId
    params: ThreadGoalSetParams

class ThreadGoalGetParams(TypedDict):
    threadId: str

class ThreadGoalGetResponse(TypedDict):
    goal: str

class ThreadGoalGetRequest(TypedDict):
    method: Literal["thread/goal/get"]
    id: RequestId
    params: ThreadGoalGetParams

class ThreadGoalClearParams(TypedDict):
    threadId: str

class ThreadGoalClearResponse(TypedDict):
    thread: CodexThread

class ThreadGoalClearRequest(TypedDict):
    method: Literal["thread/goal/clear"]
    id: RequestId
    params: ThreadGoalClearParams

class ThreadPermissionsSetParams(TypedDict):
    threadId: str
    permissionProfile: PermissionProfile
    confirmed: NotRequired[bool]

class ThreadPermissionsSetResponse(TypedDict):
    thread: CodexThread

class ThreadPermissionsSetRequest(TypedDict):
    method: Literal["thread/permissions/set"]
    id: RequestId
    params: ThreadPermissionsSetParams

class ThreadModelSetParams(TypedDict):
    threadId: str
    model: str

class ThreadModelSetResponse(TypedDict):
    thread: CodexThread

class ThreadModelSetRequest(TypedDict):
    method: Literal["thread/model/set"]
    id: RequestId
    params: ThreadModelSetParams

class ThreadArchiveParams(TypedDict):
    threadId: str

class ThreadArchiveResponse(TypedDict):
    thread: CodexThread

class ThreadArchiveRequest(TypedDict):
    method: Literal["thread/archive"]
    id: RequestId
    params: ThreadArchiveParams

class ThreadUnarchiveParams(TypedDict):
    threadId: str

class ThreadUnarchiveResponse(TypedDict):
    thread: CodexThread

class ThreadUnarchiveRequest(TypedDict):
    method: Literal["thread/unarchive"]
    id: RequestId
    params: ThreadUnarchiveParams

class ThreadDeleteParams(TypedDict):
    threadId: str

class ThreadDeleteResponse(TypedDict):
    pass

class ThreadDeleteRequest(TypedDict):
    method: Literal["thread/delete"]
    id: RequestId
    params: ThreadDeleteParams

class ThreadCompactStartParams(TypedDict):
    threadId: str

class ThreadCompactStartResponse(TypedDict):
    pass

class ThreadCompactStartRequest(TypedDict):
    method: Literal["thread/compact/start"]
    id: RequestId
    params: ThreadCompactStartParams

class ThreadEventsListParams(TypedDict):
    threadId: str
    after: NotRequired[int]

class ThreadEventsListResponse(TypedDict):
    data: list[Event]

class ThreadEventsListRequest(TypedDict):
    method: Literal["thread/events/list"]
    id: RequestId
    params: ThreadEventsListParams

class TurnStartParams(TypedDict):
    threadId: str
    input: list[UserInput]
    cwd: NotRequired[str | None]
    model: NotRequired[str | None]
    permissions: NotRequired[str | None]
    approvalPolicy: NotRequired[TurnApprovalPolicy | None]
    sandboxPolicy: NotRequired[SandboxPolicy | None]
    effort: NotRequired[str | None]
    summary: NotRequired[ReasoningSummary | None]
    serviceTier: NotRequired[str | None]
    personality: NotRequired[Personality | None]
    clientUserMessageId: NotRequired[str | None]
    responsesapiClientMetadata: NotRequired[JsonObject | None]
    additionalContext: NotRequired[AdditionalContext | None]
    environments: NotRequired[list[JsonObject] | None]
    runtimeWorkspaceRoots: NotRequired[list[str] | None]
    approvalsReviewer: NotRequired[ApprovalsReviewer | None]
    outputSchema: NotRequired[Any | None]
    collaborationMode: NotRequired[CollaborationMode | None]
    multiAgentMode: NotRequired[Any | None]

class TurnStartResponse(TypedDict):
    turn: CodexTurn

class TurnStartRequest(TypedDict):
    method: Literal["turn/start"]
    id: RequestId
    params: TurnStartParams

class TurnReadParams(TypedDict):
    turnId: str

class TurnReadResponse(TypedDict):
    turn: CodexTurn

class TurnReadRequest(TypedDict):
    method: Literal["turn/read"]
    id: RequestId
    params: TurnReadParams

class TurnListParams(TypedDict):
    threadId: str

class TurnListResponse(TypedDict):
    data: list[CodexTurn]

class TurnListRequest(TypedDict):
    method: Literal["turn/list"]
    id: RequestId
    params: TurnListParams

class TurnSteerParams(TypedDict):
    threadId: str
    expectedTurnId: str
    input: list[UserInput]
    clientUserMessageId: NotRequired[str | None]
    responsesapiClientMetadata: NotRequired[JsonObject | None]
    additionalContext: NotRequired[AdditionalContext | None]

class TurnSteerResponse(TypedDict):
    turnId: str

class TurnSteerRequest(TypedDict):
    method: Literal["turn/steer"]
    id: RequestId
    params: TurnSteerParams

class TurnInterruptParams(TypedDict):
    threadId: str
    turnId: str

class TurnInterruptResponse(TypedDict):
    pass

class TurnInterruptRequest(TypedDict):
    method: Literal["turn/interrupt"]
    id: RequestId
    params: TurnInterruptParams

class ApprovalListParams(TypedDict):
    threadId: NotRequired[str]

class ApprovalListResponse(TypedDict):
    data: list[JsonObject]

class ApprovalListRequest(TypedDict):
    method: Literal["approval/list"]
    id: RequestId
    params: ApprovalListParams

class ApprovalResolveParams(TypedDict):
    threadId: str
    requestId: str
    decision: ApprovalDecision
    comment: NotRequired[str]
    scope: NotRequired[ApprovalScope]

ApprovalResolveResponse: TypeAlias = JsonObject

class ApprovalResolveRequest(TypedDict):
    method: Literal["approval/resolve"]
    id: RequestId
    params: ApprovalResolveParams

class GitDiffParams(TypedDict):
    threadId: str
    maxBytes: NotRequired[int]

class GitDiffResponse(TypedDict):
    available: bool
    patch: str
    files: list[DiffFile]
    dirty: bool
    truncated: bool
    source: NotRequired[str]

class GitDiffRequest(TypedDict):
    method: Literal["git/diff"]
    id: RequestId
    params: GitDiffParams

class GitActionParams(TypedDict):
    threadId: str
    action: str
    paths: NotRequired[list[str]]
    confirmed: NotRequired[bool]

class GitActionResponse(TypedDict):
    output: str
    returncode: int

class GitActionRequest(TypedDict):
    method: Literal["git/action"]
    id: RequestId
    params: GitActionParams

class WorkspaceListParams(TypedDict):
    threadId: NotRequired[str]
    cwd: NotRequired[str]
    path: NotRequired[str]

class WorkspaceListResponse(TypedDict):
    root: str
    path: str
    entries: list[WorkspaceEntry]

class WorkspaceListRequest(TypedDict):
    method: Literal["workspace/list"]
    id: RequestId
    params: WorkspaceListParams

class WorkspaceReadParams(TypedDict):
    threadId: NotRequired[str]
    cwd: NotRequired[str]
    path: str
    offset: NotRequired[int]
    limit: NotRequired[int]

class WorkspaceReadResponse(TypedDict):
    path: str
    binary: bool
    truncated: bool
    content: str
    size: int
    mtime: float

class WorkspaceReadRequest(TypedDict):
    method: Literal["workspace/read"]
    id: RequestId
    params: WorkspaceReadParams

class WorkspaceWriteParams(TypedDict):
    threadId: NotRequired[str]
    cwd: NotRequired[str]
    path: str
    content: str
    expectedMtime: NotRequired[float]

class WorkspaceWriteResponse(TypedDict):
    path: str
    size: int
    mtime: float

class WorkspaceWriteRequest(TypedDict):
    method: Literal["workspace/write"]
    id: RequestId
    params: WorkspaceWriteParams

class WorkspacePickDirectoryParams(TypedDict):
    initial: NotRequired[str]

class WorkspacePickDirectoryResponse(TypedDict):
    path: str

class WorkspacePickDirectoryRequest(TypedDict):
    method: Literal["workspace/pickDirectory"]
    id: RequestId
    params: WorkspacePickDirectoryParams

class WorkspacePickFilesParams(TypedDict):
    initial: NotRequired[str]
    multiple: NotRequired[bool]

class WorkspacePickFilesResponse(TypedDict):
    paths: list[str]

class WorkspacePickFilesRequest(TypedDict):
    method: Literal["workspace/pickFiles"]
    id: RequestId
    params: WorkspacePickFilesParams

class WorkspaceImportParams(TypedDict):
    threadId: NotRequired[str]
    cwd: NotRequired[str]
    dest: NotRequired[str]
    files: list[JsonObject]

class WorkspaceImportResponse(TypedDict):
    root: str
    written: list[JsonObject]

class WorkspaceImportRequest(TypedDict):
    method: Literal["workspace/import"]
    id: RequestId
    params: WorkspaceImportParams

class WorkspaceImportFromDialogParams(TypedDict):
    threadId: NotRequired[str]
    cwd: NotRequired[str]
    dest: NotRequired[str]
    initial: NotRequired[str]

class WorkspaceImportFromDialogResponse(TypedDict):
    root: str
    written: list[JsonObject]
    cancelled: bool

class WorkspaceImportFromDialogRequest(TypedDict):
    method: Literal["workspace/importFromDialog"]
    id: RequestId
    params: WorkspaceImportFromDialogParams

class ReviewStartParams(TypedDict):
    threadId: str
    target: ReviewTarget
    delivery: NotRequired[ReviewDelivery | None]

class ReviewStartResponse(TypedDict):
    turn: CodexTurn
    reviewThreadId: str

class ReviewStartRequest(TypedDict):
    method: Literal["review/start"]
    id: RequestId
    params: ReviewStartParams

class AgentSpawnParams(TypedDict):
    threadId: str
    task: str
    role: NotRequired[str]
    worktree: NotRequired[bool | None]

class AgentSpawnResponse(TypedDict):
    thread: CodexThread

class AgentSpawnRequest(TypedDict):
    method: Literal["agent/spawn"]
    id: RequestId
    params: AgentSpawnParams

class AgentListParams(TypedDict):
    threadId: str

class AgentListResponse(TypedDict):
    data: list[JsonObject]

class AgentListRequest(TypedDict):
    method: Literal["agent/list"]
    id: RequestId
    params: AgentListParams

class AgentWaitParams(TypedDict):
    childThreadId: str
    timeout: NotRequired[float | None]

AgentWaitResponse: TypeAlias = JsonObject

class AgentWaitRequest(TypedDict):
    method: Literal["agent/wait"]
    id: RequestId
    params: AgentWaitParams

class AgentSteerParams(TypedDict):
    childThreadId: str
    input: str

class AgentSteerResponse(TypedDict):
    turnId: str

class AgentSteerRequest(TypedDict):
    method: Literal["agent/steer"]
    id: RequestId
    params: AgentSteerParams

class AgentInterruptParams(TypedDict):
    childThreadId: str

class AgentInterruptResponse(TypedDict):
    thread: CodexThread

class AgentInterruptRequest(TypedDict):
    method: Literal["agent/interrupt"]
    id: RequestId
    params: AgentInterruptParams

class AgentCloseParams(TypedDict):
    childThreadId: str

class AgentCloseResponse(TypedDict):
    thread: CodexThread

class AgentCloseRequest(TypedDict):
    method: Literal["agent/close"]
    id: RequestId
    params: AgentCloseParams

class SkillsListParams(TypedDict):
    cwd: NotRequired[str]

class SkillsListResponse(TypedDict):
    data: list[JsonObject]

class SkillsListRequest(TypedDict):
    method: Literal["skills/list"]
    id: RequestId
    params: SkillsListParams

class SkillsReadParams(TypedDict):
    name: str
    cwd: NotRequired[str]

class SkillsReadResponse(TypedDict):
    skill: JsonObject

class SkillsReadRequest(TypedDict):
    method: Literal["skills/read"]
    id: RequestId
    params: SkillsReadParams

class HooksListParams(TypedDict):
    cwd: NotRequired[str]

class HooksListResponse(TypedDict):
    data: list[JsonObject]

class HooksListRequest(TypedDict):
    method: Literal["hooks/list"]
    id: RequestId
    params: HooksListParams

class PluginListParams(TypedDict):
    pass

class PluginListResponse(TypedDict):
    data: list[JsonObject]

class PluginListRequest(TypedDict):
    method: Literal["plugin/list"]
    id: RequestId
    params: PluginListParams

class PluginInstallParams(TypedDict):
    source: NotRequired[str]
    path: NotRequired[str]

class PluginInstallResponse(TypedDict):
    plugin: JsonObject

class PluginInstallRequest(TypedDict):
    method: Literal["plugin/install"]
    id: RequestId
    params: PluginInstallParams

class PluginUninstallParams(TypedDict):
    name: str

class PluginUninstallResponse(TypedDict):
    pass

class PluginUninstallRequest(TypedDict):
    method: Literal["plugin/uninstall"]
    id: RequestId
    params: PluginUninstallParams

class McpServerConfigureParams(TypedDict):
    name: str
    config: JsonObject

class McpServerConfigureResponse(TypedDict):
    pass

class McpServerConfigureRequest(TypedDict):
    method: Literal["mcpServer/configure"]
    id: RequestId
    params: McpServerConfigureParams

class McpServerRemoveParams(TypedDict):
    name: str

class McpServerRemoveResponse(TypedDict):
    pass

class McpServerRemoveRequest(TypedDict):
    method: Literal["mcpServer/remove"]
    id: RequestId
    params: McpServerRemoveParams

class McpServerStatusListParams(TypedDict):
    pass

class McpServerStatusListResponse(TypedDict):
    data: list[JsonObject]

class McpServerStatusListRequest(TypedDict):
    method: Literal["mcpServerStatus/list"]
    id: RequestId
    params: McpServerStatusListParams

class McpServerToolsListParams(TypedDict):
    name: str

class McpServerToolsListResponse(TypedDict):
    data: list[JsonObject]

class McpServerToolsListRequest(TypedDict):
    method: Literal["mcpServer/tools/list"]
    id: RequestId
    params: McpServerToolsListParams

class McpServerToolCallParams(TypedDict):
    name: str
    tool: str
    arguments: NotRequired[JsonObject]

class McpServerToolCallResponse(TypedDict):
    result: Any

class McpServerToolCallRequest(TypedDict):
    method: Literal["mcpServer/tool/call"]
    id: RequestId
    params: McpServerToolCallParams

class McpServerResourcesListParams(TypedDict):
    name: str

class McpServerResourcesListResponse(TypedDict):
    data: list[JsonObject]

class McpServerResourcesListRequest(TypedDict):
    method: Literal["mcpServer/resources/list"]
    id: RequestId
    params: McpServerResourcesListParams

class McpServerResourceReadParams(TypedDict):
    name: str
    uri: str

class McpServerResourceReadResponse(TypedDict):
    resource: JsonObject

class McpServerResourceReadRequest(TypedDict):
    method: Literal["mcpServer/resource/read"]
    id: RequestId
    params: McpServerResourceReadParams

class McpServerPromptsListParams(TypedDict):
    name: str

class McpServerPromptsListResponse(TypedDict):
    data: list[JsonObject]

class McpServerPromptsListRequest(TypedDict):
    method: Literal["mcpServer/prompts/list"]
    id: RequestId
    params: McpServerPromptsListParams

class McpServerPromptGetParams(TypedDict):
    name: str
    prompt: str
    arguments: NotRequired[JsonObject]

class McpServerPromptGetResponse(TypedDict):
    prompt: JsonObject

class McpServerPromptGetRequest(TypedDict):
    method: Literal["mcpServer/prompt/get"]
    id: RequestId
    params: McpServerPromptGetParams

class ClientCommandParams(TypedDict):
    threadId: str
    command: str
    argument: NotRequired[str]

class ClientCommandResponse(TypedDict):
    accepted: bool
    handled: bool
    command: str
    event: Event

class ClientCommandRequest(TypedDict):
    method: Literal["client/command"]
    id: RequestId
    params: ClientCommandParams

class ClientCommandListParams(TypedDict):
    pass

class ClientCommandListResponse(TypedDict):
    data: list[JsonObject]

class ClientCommandListRequest(TypedDict):
    method: Literal["client/command/list"]
    id: RequestId
    params: ClientCommandListParams

class CommandExecParams(TypedDict):
    threadId: str
    command: str
    cwd: NotRequired[str]
    pty: NotRequired[bool]
    networkAccess: NotRequired[bool]

class CommandExecResponse(TypedDict):
    session: TerminalSession

class CommandExecRequest(TypedDict):
    method: Literal["command/exec"]
    id: RequestId
    params: CommandExecParams

class CommandReadParams(TypedDict):
    sessionId: str
    offset: NotRequired[int]

class CommandReadResponse(TypedDict):
    session: TerminalSession

class CommandReadRequest(TypedDict):
    method: Literal["command/read"]
    id: RequestId
    params: CommandReadParams

class CommandWriteParams(TypedDict):
    sessionId: str
    data: str

class CommandWriteResponse(TypedDict):
    session: TerminalSession

class CommandWriteRequest(TypedDict):
    method: Literal["command/write"]
    id: RequestId
    params: CommandWriteParams

class CommandResizeParams(TypedDict):
    sessionId: str
    rows: int
    columns: int

class CommandResizeResponse(TypedDict):
    session: TerminalSession

class CommandResizeRequest(TypedDict):
    method: Literal["command/resize"]
    id: RequestId
    params: CommandResizeParams

class CommandTerminateParams(TypedDict):
    sessionId: str

class CommandTerminateResponse(TypedDict):
    session: TerminalSession

class CommandTerminateRequest(TypedDict):
    method: Literal["command/terminate"]
    id: RequestId
    params: CommandTerminateParams

class CommandListParams(TypedDict):
    pass

class CommandListResponse(TypedDict):
    data: list[TerminalSession]

class CommandListRequest(TypedDict):
    method: Literal["command/list"]
    id: RequestId
    params: CommandListParams

class AutomationCreateParams(TypedDict):
    prompt: str
    cwd: NotRequired[str]
    runAt: NotRequired[float | None]
    intervalSeconds: NotRequired[float]
    permissionProfile: NotRequired[PermissionProfile]
    threadId: NotRequired[str]

class AutomationCreateResponse(TypedDict):
    automation: JsonObject

class AutomationCreateRequest(TypedDict):
    method: Literal["automation/create"]
    id: RequestId
    params: AutomationCreateParams

class AutomationListParams(TypedDict):
    pass

class AutomationListResponse(TypedDict):
    data: list[JsonObject]

class AutomationListRequest(TypedDict):
    method: Literal["automation/list"]
    id: RequestId
    params: AutomationListParams

class AutomationDeleteParams(TypedDict):
    automationId: str

class AutomationDeleteResponse(TypedDict):
    pass

class AutomationDeleteRequest(TypedDict):
    method: Literal["automation/delete"]
    id: RequestId
    params: AutomationDeleteParams

class BrowserActionParams(TypedDict):
    action: str
    experimentalEnabled: NotRequired[bool]
    confirmed: NotRequired[bool]

class BrowserActionResponse(TypedDict):
    result: JsonObject

class BrowserActionRequest(TypedDict):
    method: Literal["browser/action"]
    id: RequestId
    params: BrowserActionParams

class MemoryReadParams(TypedDict):
    pass

class MemoryReadResponse(TypedDict):
    data: JsonObject

class MemoryReadRequest(TypedDict):
    method: Literal["memory/read"]
    id: RequestId
    params: MemoryReadParams

class MemoryWriteParams(TypedDict):
    key: str
    value: Any
    consent: NotRequired[bool]

class MemoryWriteResponse(TypedDict):
    data: JsonObject

class MemoryWriteRequest(TypedDict):
    method: Literal["memory/write"]
    id: RequestId
    params: MemoryWriteParams

class MemoryDeleteParams(TypedDict):
    key: str

class MemoryDeleteResponse(TypedDict):
    data: JsonObject

class MemoryDeleteRequest(TypedDict):
    method: Literal["memory/delete"]
    id: RequestId
    params: MemoryDeleteParams

class ConfigReadParams(TypedDict):
    cwd: NotRequired[str]
    profile: NotRequired[str]

class ConfigReadResponse(TypedDict):
    config: JsonObject
    cwd: str
    sources: list[str]
    projectTrusted: bool

class ConfigReadRequest(TypedDict):
    method: Literal["config/read"]
    id: RequestId
    params: ConfigReadParams

class ConfigValueWriteParams(TypedDict):
    cwd: NotRequired[str]
    scope: NotRequired[str]
    key: str
    value: Any

class ConfigValueWriteResponse(TypedDict):
    path: str

class ConfigValueWriteRequest(TypedDict):
    method: Literal["config/value/write"]
    id: RequestId
    params: ConfigValueWriteParams

class ConfigBatchWriteParams(TypedDict):
    cwd: NotRequired[str]
    scope: NotRequired[str]
    values: JsonObject

class ConfigBatchWriteResponse(TypedDict):
    path: str

class ConfigBatchWriteRequest(TypedDict):
    method: Literal["config/batchWrite"]
    id: RequestId
    params: ConfigBatchWriteParams

class DoctorParams(TypedDict):
    cwd: NotRequired[str]

DoctorResponse: TypeAlias = JsonObject

class DoctorRequest(TypedDict):
    method: Literal["doctor"]
    id: RequestId
    params: DoctorParams

class ItemCommandExecutionRequestApprovalParams(TypedDict):
    threadId: str
    turnId: str
    itemId: str
    startedAtMs: int
    approvalId: NotRequired[str | None]
    environmentId: str | None
    reason: NotRequired[str | None]
    networkApprovalContext: NotRequired[JsonObject | None]
    command: NotRequired[str | None]
    cwd: NotRequired[str | None]
    commandActions: NotRequired[list[JsonObject] | None]
    additionalPermissions: NotRequired[JsonObject | None]
    proposedExecpolicyAmendment: NotRequired[JsonObject | None]
    proposedNetworkPolicyAmendments: NotRequired[list[JsonObject] | None]
    availableDecisions: NotRequired[list[CommandExecutionApprovalDecision] | None]

class ItemCommandExecutionRequestApprovalResponse(TypedDict):
    decision: CommandExecutionApprovalDecision

class ItemCommandExecutionRequestApprovalServerRequest(TypedDict):
    method: Literal["item/commandExecution/requestApproval"]
    id: RequestId
    params: ItemCommandExecutionRequestApprovalParams

class ItemFileChangeRequestApprovalParams(TypedDict):
    threadId: str
    turnId: str
    itemId: str
    startedAtMs: int
    reason: NotRequired[str | None]
    grantRoot: NotRequired[str | None]

class ItemFileChangeRequestApprovalResponse(TypedDict):
    decision: FileChangeApprovalDecision

class ItemFileChangeRequestApprovalServerRequest(TypedDict):
    method: Literal["item/fileChange/requestApproval"]
    id: RequestId
    params: ItemFileChangeRequestApprovalParams

class InitializedParams(TypedDict):
    pass

class InitializedNotification(TypedDict):
    method: Literal["initialized"]
    params: InitializedParams

class ErrorNotificationParams(TypedDict):
    error: CodexTurnError
    willRetry: bool
    threadId: str
    turnId: str

class ErrorServerNotification(TypedDict):
    method: Literal["error"]
    params: ErrorNotificationParams

class ThreadStartedNotificationParams(TypedDict):
    thread: CodexThread

class ThreadStartedServerNotification(TypedDict):
    method: Literal["thread/started"]
    params: ThreadStartedNotificationParams

class ThreadNameUpdatedNotificationParams(TypedDict):
    threadId: str
    threadName: NotRequired[str]

class ThreadNameUpdatedServerNotification(TypedDict):
    method: Literal["thread/name/updated"]
    params: ThreadNameUpdatedNotificationParams

class ThreadGoalUpdatedNotificationParams(TypedDict):
    threadId: str
    turnId: str | None
    goal: CodexThreadGoal

class ThreadGoalUpdatedServerNotification(TypedDict):
    method: Literal["thread/goal/updated"]
    params: ThreadGoalUpdatedNotificationParams

class ThreadGoalClearedNotificationParams(TypedDict):
    threadId: str

class ThreadGoalClearedServerNotification(TypedDict):
    method: Literal["thread/goal/cleared"]
    params: ThreadGoalClearedNotificationParams

class ThreadModelUpdatedNotificationParams(TypedDict):
    threadId: str
    model: str

class ThreadModelUpdatedServerNotification(TypedDict):
    method: Literal["thread/model/updated"]
    params: ThreadModelUpdatedNotificationParams

class ThreadPermissionsUpdatedNotificationParams(TypedDict):
    threadId: str
    permissionProfile: PermissionProfile

class ThreadPermissionsUpdatedServerNotification(TypedDict):
    method: Literal["thread/permissions/updated"]
    params: ThreadPermissionsUpdatedNotificationParams

class ThreadArchivedNotificationParams(TypedDict):
    threadId: str

class ThreadArchivedServerNotification(TypedDict):
    method: Literal["thread/archived"]
    params: ThreadArchivedNotificationParams

class ThreadUnarchivedNotificationParams(TypedDict):
    threadId: str

class ThreadUnarchivedServerNotification(TypedDict):
    method: Literal["thread/unarchived"]
    params: ThreadUnarchivedNotificationParams

class TurnStartedNotificationParams(TypedDict):
    threadId: str
    turn: CodexTurn

class TurnStartedServerNotification(TypedDict):
    method: Literal["turn/started"]
    params: TurnStartedNotificationParams

class TurnCompletedNotificationParams(TypedDict):
    threadId: str
    turn: CodexTurn

class TurnCompletedServerNotification(TypedDict):
    method: Literal["turn/completed"]
    params: TurnCompletedNotificationParams

class ItemStartedNotificationParams(TypedDict):
    item: ThreadItem
    threadId: str
    turnId: str
    startedAtMs: int

class ItemStartedServerNotification(TypedDict):
    method: Literal["item/started"]
    params: ItemStartedNotificationParams

class ItemCompletedNotificationParams(TypedDict):
    item: ThreadItem
    threadId: str
    turnId: str
    completedAtMs: int

class ItemCompletedServerNotification(TypedDict):
    method: Literal["item/completed"]
    params: ItemCompletedNotificationParams

class ItemAgentMessageDeltaNotificationParams(TypedDict):
    threadId: str
    turnId: str
    itemId: str
    delta: str

class ItemAgentMessageDeltaServerNotification(TypedDict):
    method: Literal["item/agentMessage/delta"]
    params: ItemAgentMessageDeltaNotificationParams

class ItemReasoningTextDeltaNotificationParams(TypedDict):
    threadId: str
    turnId: str
    itemId: str
    delta: str
    contentIndex: int

class ItemReasoningTextDeltaServerNotification(TypedDict):
    method: Literal["item/reasoning/textDelta"]
    params: ItemReasoningTextDeltaNotificationParams

class ItemReasoningSummaryTextDeltaNotificationParams(TypedDict):
    threadId: str
    turnId: str
    itemId: str
    delta: str
    summaryIndex: int

class ItemReasoningSummaryTextDeltaServerNotification(TypedDict):
    method: Literal["item/reasoning/summaryTextDelta"]
    params: ItemReasoningSummaryTextDeltaNotificationParams

class ItemCommandExecutionOutputDeltaNotificationParams(TypedDict):
    threadId: str
    turnId: str
    itemId: str
    delta: str

class ItemCommandExecutionOutputDeltaServerNotification(TypedDict):
    method: Literal["item/commandExecution/outputDelta"]
    params: ItemCommandExecutionOutputDeltaNotificationParams

class ThreadCompactedNotificationParams(TypedDict):
    threadId: str
    turnId: str

class ThreadCompactedServerNotification(TypedDict):
    method: Literal["thread/compacted"]
    params: ThreadCompactedNotificationParams

class AgentSpawnedNotificationParams(TypedDict):
    threadId: str
    childThreadId: str
    role: str
    worktree: str

class AgentSpawnedServerNotification(TypedDict):
    method: Literal["agent/spawned"]
    params: AgentSpawnedNotificationParams

RpcRequest: TypeAlias = (
    InitializeRequest |
    ThreadStartRequest |
    ThreadResumeRequest |
    ThreadReadRequest |
    ThreadListRequest |
    ThreadStatusRequest |
    ThreadForkRequest |
    ThreadNameSetRequest |
    ThreadGoalSetRequest |
    ThreadGoalGetRequest |
    ThreadGoalClearRequest |
    ThreadPermissionsSetRequest |
    ThreadModelSetRequest |
    ThreadArchiveRequest |
    ThreadUnarchiveRequest |
    ThreadDeleteRequest |
    ThreadCompactStartRequest |
    ThreadEventsListRequest |
    TurnStartRequest |
    TurnReadRequest |
    TurnListRequest |
    TurnSteerRequest |
    TurnInterruptRequest |
    ApprovalListRequest |
    ApprovalResolveRequest |
    GitDiffRequest |
    GitActionRequest |
    WorkspaceListRequest |
    WorkspaceReadRequest |
    WorkspaceWriteRequest |
    WorkspacePickDirectoryRequest |
    WorkspacePickFilesRequest |
    WorkspaceImportRequest |
    WorkspaceImportFromDialogRequest |
    ReviewStartRequest |
    AgentSpawnRequest |
    AgentListRequest |
    AgentWaitRequest |
    AgentSteerRequest |
    AgentInterruptRequest |
    AgentCloseRequest |
    SkillsListRequest |
    SkillsReadRequest |
    HooksListRequest |
    PluginListRequest |
    PluginInstallRequest |
    PluginUninstallRequest |
    McpServerConfigureRequest |
    McpServerRemoveRequest |
    McpServerStatusListRequest |
    McpServerToolsListRequest |
    McpServerToolCallRequest |
    McpServerResourcesListRequest |
    McpServerResourceReadRequest |
    McpServerPromptsListRequest |
    McpServerPromptGetRequest |
    ClientCommandRequest |
    ClientCommandListRequest |
    CommandExecRequest |
    CommandReadRequest |
    CommandWriteRequest |
    CommandResizeRequest |
    CommandTerminateRequest |
    CommandListRequest |
    AutomationCreateRequest |
    AutomationListRequest |
    AutomationDeleteRequest |
    BrowserActionRequest |
    MemoryReadRequest |
    MemoryWriteRequest |
    MemoryDeleteRequest |
    ConfigReadRequest |
    ConfigValueWriteRequest |
    ConfigBatchWriteRequest |
    DoctorRequest
)
ClientNotification: TypeAlias = (
    InitializedNotification
)
ServerNotification: TypeAlias = (
    ErrorServerNotification |
    ThreadStartedServerNotification |
    ThreadNameUpdatedServerNotification |
    ThreadGoalUpdatedServerNotification |
    ThreadGoalClearedServerNotification |
    ThreadModelUpdatedServerNotification |
    ThreadPermissionsUpdatedServerNotification |
    ThreadArchivedServerNotification |
    ThreadUnarchivedServerNotification |
    TurnStartedServerNotification |
    TurnCompletedServerNotification |
    ItemStartedServerNotification |
    ItemCompletedServerNotification |
    ItemAgentMessageDeltaServerNotification |
    ItemReasoningTextDeltaServerNotification |
    ItemReasoningSummaryTextDeltaServerNotification |
    ItemCommandExecutionOutputDeltaServerNotification |
    ThreadCompactedServerNotification |
    AgentSpawnedServerNotification
)
ServerRequest: TypeAlias = (
    ItemCommandExecutionRequestApprovalServerRequest |
    ItemFileChangeRequestApprovalServerRequest
)
ProtocolEvent: TypeAlias = Event
RPC_METHODS: tuple[RpcMethod, ...] = (
    "initialize",
    "thread/start",
    "thread/resume",
    "thread/read",
    "thread/list",
    "thread/status",
    "thread/fork",
    "thread/name/set",
    "thread/goal/set",
    "thread/goal/get",
    "thread/goal/clear",
    "thread/permissions/set",
    "thread/model/set",
    "thread/archive",
    "thread/unarchive",
    "thread/delete",
    "thread/compact/start",
    "thread/events/list",
    "turn/start",
    "turn/read",
    "turn/list",
    "turn/steer",
    "turn/interrupt",
    "approval/list",
    "approval/resolve",
    "git/diff",
    "git/action",
    "workspace/list",
    "workspace/read",
    "workspace/write",
    "workspace/pickDirectory",
    "workspace/pickFiles",
    "workspace/import",
    "workspace/importFromDialog",
    "review/start",
    "agent/spawn",
    "agent/list",
    "agent/wait",
    "agent/steer",
    "agent/interrupt",
    "agent/close",
    "skills/list",
    "skills/read",
    "hooks/list",
    "plugin/list",
    "plugin/install",
    "plugin/uninstall",
    "mcpServer/configure",
    "mcpServer/remove",
    "mcpServerStatus/list",
    "mcpServer/tools/list",
    "mcpServer/tool/call",
    "mcpServer/resources/list",
    "mcpServer/resource/read",
    "mcpServer/prompts/list",
    "mcpServer/prompt/get",
    "client/command",
    "client/command/list",
    "command/exec",
    "command/read",
    "command/write",
    "command/resize",
    "command/terminate",
    "command/list",
    "automation/create",
    "automation/list",
    "automation/delete",
    "browser/action",
    "memory/read",
    "memory/write",
    "memory/delete",
    "config/read",
    "config/value/write",
    "config/batchWrite",
    "doctor",
)
RPC_PARAM_REQUIRED: dict[str, frozenset[str]] = {
    "initialize": frozenset(['capabilities', 'clientInfo']),
    "thread/start": frozenset([]),
    "thread/resume": frozenset(['threadId']),
    "thread/read": frozenset(['threadId']),
    "thread/list": frozenset([]),
    "thread/status": frozenset(['threadId']),
    "thread/fork": frozenset(['threadId']),
    "thread/name/set": frozenset(['name', 'threadId']),
    "thread/goal/set": frozenset(['goal', 'threadId']),
    "thread/goal/get": frozenset(['threadId']),
    "thread/goal/clear": frozenset(['threadId']),
    "thread/permissions/set": frozenset(['permissionProfile', 'threadId']),
    "thread/model/set": frozenset(['model', 'threadId']),
    "thread/archive": frozenset(['threadId']),
    "thread/unarchive": frozenset(['threadId']),
    "thread/delete": frozenset(['threadId']),
    "thread/compact/start": frozenset(['threadId']),
    "thread/events/list": frozenset(['threadId']),
    "turn/start": frozenset(['input', 'threadId']),
    "turn/read": frozenset(['turnId']),
    "turn/list": frozenset(['threadId']),
    "turn/steer": frozenset(['expectedTurnId', 'input', 'threadId']),
    "turn/interrupt": frozenset(['threadId', 'turnId']),
    "approval/list": frozenset([]),
    "approval/resolve": frozenset(['decision', 'requestId', 'threadId']),
    "git/diff": frozenset(['threadId']),
    "git/action": frozenset(['action', 'threadId']),
    "workspace/list": frozenset([]),
    "workspace/read": frozenset(['path']),
    "workspace/write": frozenset(['content', 'path']),
    "workspace/pickDirectory": frozenset([]),
    "workspace/pickFiles": frozenset([]),
    "workspace/import": frozenset(['files']),
    "workspace/importFromDialog": frozenset([]),
    "review/start": frozenset(['target', 'threadId']),
    "agent/spawn": frozenset(['task', 'threadId']),
    "agent/list": frozenset(['threadId']),
    "agent/wait": frozenset(['childThreadId']),
    "agent/steer": frozenset(['childThreadId', 'input']),
    "agent/interrupt": frozenset(['childThreadId']),
    "agent/close": frozenset(['childThreadId']),
    "skills/list": frozenset([]),
    "skills/read": frozenset(['name']),
    "hooks/list": frozenset([]),
    "plugin/list": frozenset([]),
    "plugin/install": frozenset([]),
    "plugin/uninstall": frozenset(['name']),
    "mcpServer/configure": frozenset(['config', 'name']),
    "mcpServer/remove": frozenset(['name']),
    "mcpServerStatus/list": frozenset([]),
    "mcpServer/tools/list": frozenset(['name']),
    "mcpServer/tool/call": frozenset(['name', 'tool']),
    "mcpServer/resources/list": frozenset(['name']),
    "mcpServer/resource/read": frozenset(['name', 'uri']),
    "mcpServer/prompts/list": frozenset(['name']),
    "mcpServer/prompt/get": frozenset(['name', 'prompt']),
    "client/command": frozenset(['command', 'threadId']),
    "client/command/list": frozenset([]),
    "command/exec": frozenset(['command', 'threadId']),
    "command/read": frozenset(['sessionId']),
    "command/write": frozenset(['data', 'sessionId']),
    "command/resize": frozenset(['columns', 'rows', 'sessionId']),
    "command/terminate": frozenset(['sessionId']),
    "command/list": frozenset([]),
    "automation/create": frozenset(['prompt']),
    "automation/list": frozenset([]),
    "automation/delete": frozenset(['automationId']),
    "browser/action": frozenset(['action']),
    "memory/read": frozenset([]),
    "memory/write": frozenset(['key', 'value']),
    "memory/delete": frozenset(['key']),
    "config/read": frozenset([]),
    "config/value/write": frozenset(['key', 'value']),
    "config/batchWrite": frozenset(['values']),
    "doctor": frozenset([]),
}
RPC_PARAM_ALLOWED: dict[str, frozenset[str]] = {
    "initialize": frozenset(['capabilities', 'clientInfo']),
    "thread/start": frozenset(['confirmed', 'cwd', 'model', 'name', 'permissionProfile']),
    "thread/resume": frozenset(['threadId']),
    "thread/read": frozenset(['includeItems', 'includeTurns', 'threadId']),
    "thread/list": frozenset(['archived', 'searchTerm']),
    "thread/status": frozenset(['threadId']),
    "thread/fork": frozenset(['beforeTurnId', 'lastTurnId', 'threadId']),
    "thread/name/set": frozenset(['name', 'threadId']),
    "thread/goal/set": frozenset(['goal', 'threadId']),
    "thread/goal/get": frozenset(['threadId']),
    "thread/goal/clear": frozenset(['threadId']),
    "thread/permissions/set": frozenset(['confirmed', 'permissionProfile', 'threadId']),
    "thread/model/set": frozenset(['model', 'threadId']),
    "thread/archive": frozenset(['threadId']),
    "thread/unarchive": frozenset(['threadId']),
    "thread/delete": frozenset(['threadId']),
    "thread/compact/start": frozenset(['threadId']),
    "thread/events/list": frozenset(['after', 'threadId']),
    "turn/start": frozenset(['additionalContext', 'approvalPolicy', 'approvalsReviewer', 'clientUserMessageId', 'collaborationMode', 'cwd', 'effort', 'environments', 'input', 'model', 'multiAgentMode', 'outputSchema', 'permissions', 'personality', 'responsesapiClientMetadata', 'runtimeWorkspaceRoots', 'sandboxPolicy', 'serviceTier', 'summary', 'threadId']),
    "turn/read": frozenset(['turnId']),
    "turn/list": frozenset(['threadId']),
    "turn/steer": frozenset(['additionalContext', 'clientUserMessageId', 'expectedTurnId', 'input', 'responsesapiClientMetadata', 'threadId']),
    "turn/interrupt": frozenset(['threadId', 'turnId']),
    "approval/list": frozenset(['threadId']),
    "approval/resolve": frozenset(['comment', 'decision', 'requestId', 'scope', 'threadId']),
    "git/diff": frozenset(['maxBytes', 'threadId']),
    "git/action": frozenset(['action', 'confirmed', 'paths', 'threadId']),
    "workspace/list": frozenset(['cwd', 'path', 'threadId']),
    "workspace/read": frozenset(['cwd', 'limit', 'offset', 'path', 'threadId']),
    "workspace/write": frozenset(['content', 'cwd', 'expectedMtime', 'path', 'threadId']),
    "workspace/pickDirectory": frozenset(['initial']),
    "workspace/pickFiles": frozenset(['initial', 'multiple']),
    "workspace/import": frozenset(['cwd', 'dest', 'files', 'threadId']),
    "workspace/importFromDialog": frozenset(['cwd', 'dest', 'initial', 'threadId']),
    "review/start": frozenset(['delivery', 'target', 'threadId']),
    "agent/spawn": frozenset(['role', 'task', 'threadId', 'worktree']),
    "agent/list": frozenset(['threadId']),
    "agent/wait": frozenset(['childThreadId', 'timeout']),
    "agent/steer": frozenset(['childThreadId', 'input']),
    "agent/interrupt": frozenset(['childThreadId']),
    "agent/close": frozenset(['childThreadId']),
    "skills/list": frozenset(['cwd']),
    "skills/read": frozenset(['cwd', 'name']),
    "hooks/list": frozenset(['cwd']),
    "plugin/list": frozenset([]),
    "plugin/install": frozenset(['path', 'source']),
    "plugin/uninstall": frozenset(['name']),
    "mcpServer/configure": frozenset(['config', 'name']),
    "mcpServer/remove": frozenset(['name']),
    "mcpServerStatus/list": frozenset([]),
    "mcpServer/tools/list": frozenset(['name']),
    "mcpServer/tool/call": frozenset(['arguments', 'name', 'tool']),
    "mcpServer/resources/list": frozenset(['name']),
    "mcpServer/resource/read": frozenset(['name', 'uri']),
    "mcpServer/prompts/list": frozenset(['name']),
    "mcpServer/prompt/get": frozenset(['arguments', 'name', 'prompt']),
    "client/command": frozenset(['argument', 'command', 'threadId']),
    "client/command/list": frozenset([]),
    "command/exec": frozenset(['command', 'cwd', 'networkAccess', 'pty', 'threadId']),
    "command/read": frozenset(['offset', 'sessionId']),
    "command/write": frozenset(['data', 'sessionId']),
    "command/resize": frozenset(['columns', 'rows', 'sessionId']),
    "command/terminate": frozenset(['sessionId']),
    "command/list": frozenset([]),
    "automation/create": frozenset(['cwd', 'intervalSeconds', 'permissionProfile', 'prompt', 'runAt', 'threadId']),
    "automation/list": frozenset([]),
    "automation/delete": frozenset(['automationId']),
    "browser/action": frozenset(['action', 'confirmed', 'experimentalEnabled']),
    "memory/read": frozenset([]),
    "memory/write": frozenset(['consent', 'key', 'value']),
    "memory/delete": frozenset(['key']),
    "config/read": frozenset(['cwd', 'profile']),
    "config/value/write": frozenset(['cwd', 'key', 'scope', 'value']),
    "config/batchWrite": frozenset(['cwd', 'scope', 'values']),
    "doctor": frozenset(['cwd']),
}
RPC_PARAM_ADDITIONAL: frozenset[str] = frozenset(
    [
        "browser/action",
    ]
)
RPC_PARAM_TYPES: dict[str, dict[str, str]] = {
    'initialize': {'clientInfo': 'ClientInfo', 'capabilities': 'InitializeCapabilities|null'},
    'thread/start': {'cwd?': 'string', 'name?': 'string', 'model?': 'string', 'permissionProfile?': 'PermissionProfile', 'confirmed?': 'boolean'},
    'thread/resume': {'threadId': 'string'},
    'thread/read': {'threadId': 'string', 'includeTurns?': 'boolean', 'includeItems?': 'boolean'},
    'thread/list': {'archived?': 'boolean|null', 'searchTerm?': 'string'},
    'thread/status': {'threadId': 'string'},
    'thread/fork': {'threadId': 'string', 'lastTurnId?': 'string|null', 'beforeTurnId?': 'string|null'},
    'thread/name/set': {'threadId': 'string', 'name': 'string'},
    'thread/goal/set': {'threadId': 'string', 'goal': 'string'},
    'thread/goal/get': {'threadId': 'string'},
    'thread/goal/clear': {'threadId': 'string'},
    'thread/permissions/set': {'threadId': 'string', 'permissionProfile': 'PermissionProfile', 'confirmed?': 'boolean'},
    'thread/model/set': {'threadId': 'string', 'model': 'string'},
    'thread/archive': {'threadId': 'string'},
    'thread/unarchive': {'threadId': 'string'},
    'thread/delete': {'threadId': 'string'},
    'thread/compact/start': {'threadId': 'string'},
    'thread/events/list': {'threadId': 'string', 'after?': 'integer'},
    'turn/start': {'threadId': 'string', 'input': 'UserInput[]', 'cwd?': 'string|null', 'model?': 'string|null', 'permissions?': 'string|null', 'approvalPolicy?': 'TurnApprovalPolicy|null', 'sandboxPolicy?': 'SandboxPolicy|null', 'effort?': 'string|null', 'summary?': 'ReasoningSummary|null', 'serviceTier?': 'string|null', 'personality?': 'Personality|null', 'clientUserMessageId?': 'string|null', 'responsesapiClientMetadata?': 'JsonObject|null', 'additionalContext?': 'AdditionalContext|null', 'environments?': 'JsonObject[]|null', 'runtimeWorkspaceRoots?': 'string[]|null', 'approvalsReviewer?': 'ApprovalsReviewer|null', 'outputSchema?': 'unknown|null', 'collaborationMode?': 'CollaborationMode|null', 'multiAgentMode?': 'unknown|null'},
    'turn/read': {'turnId': 'string'},
    'turn/list': {'threadId': 'string'},
    'turn/steer': {'threadId': 'string', 'expectedTurnId': 'string', 'input': 'UserInput[]', 'clientUserMessageId?': 'string|null', 'responsesapiClientMetadata?': 'JsonObject|null', 'additionalContext?': 'AdditionalContext|null'},
    'turn/interrupt': {'threadId': 'string', 'turnId': 'string'},
    'approval/list': {'threadId?': 'string'},
    'approval/resolve': {'threadId': 'string', 'requestId': 'string', 'decision': 'ApprovalDecision', 'comment?': 'string', 'scope?': 'ApprovalScope'},
    'git/diff': {'threadId': 'string', 'maxBytes?': 'integer'},
    'git/action': {'threadId': 'string', 'action': 'string', 'paths?': 'string[]', 'confirmed?': 'boolean'},
    'workspace/list': {'threadId?': 'string', 'cwd?': 'string', 'path?': 'string'},
    'workspace/read': {'threadId?': 'string', 'cwd?': 'string', 'path': 'string', 'offset?': 'integer', 'limit?': 'integer'},
    'workspace/write': {'threadId?': 'string', 'cwd?': 'string', 'path': 'string', 'content': 'string', 'expectedMtime?': 'number'},
    'workspace/pickDirectory': {'initial?': 'string'},
    'workspace/pickFiles': {'initial?': 'string', 'multiple?': 'boolean'},
    'workspace/import': {'threadId?': 'string', 'cwd?': 'string', 'dest?': 'string', 'files': 'JsonObject[]'},
    'workspace/importFromDialog': {'threadId?': 'string', 'cwd?': 'string', 'dest?': 'string', 'initial?': 'string'},
    'review/start': {'threadId': 'string', 'target': 'ReviewTarget', 'delivery?': 'ReviewDelivery|null'},
    'agent/spawn': {'threadId': 'string', 'task': 'string', 'role?': 'string', 'worktree?': 'boolean|null'},
    'agent/list': {'threadId': 'string'},
    'agent/wait': {'childThreadId': 'string', 'timeout?': 'number|null'},
    'agent/steer': {'childThreadId': 'string', 'input': 'string'},
    'agent/interrupt': {'childThreadId': 'string'},
    'agent/close': {'childThreadId': 'string'},
    'skills/list': {'cwd?': 'string'},
    'skills/read': {'name': 'string', 'cwd?': 'string'},
    'hooks/list': {'cwd?': 'string'},
    'plugin/list': {},
    'plugin/install': {'source?': 'string', 'path?': 'string'},
    'plugin/uninstall': {'name': 'string'},
    'mcpServer/configure': {'name': 'string', 'config': 'JsonObject'},
    'mcpServer/remove': {'name': 'string'},
    'mcpServerStatus/list': {},
    'mcpServer/tools/list': {'name': 'string'},
    'mcpServer/tool/call': {'name': 'string', 'tool': 'string', 'arguments?': 'JsonObject'},
    'mcpServer/resources/list': {'name': 'string'},
    'mcpServer/resource/read': {'name': 'string', 'uri': 'string'},
    'mcpServer/prompts/list': {'name': 'string'},
    'mcpServer/prompt/get': {'name': 'string', 'prompt': 'string', 'arguments?': 'JsonObject'},
    'client/command': {'threadId': 'string', 'command': 'string', 'argument?': 'string'},
    'client/command/list': {},
    'command/exec': {'threadId': 'string', 'command': 'string', 'cwd?': 'string', 'pty?': 'boolean', 'networkAccess?': 'boolean'},
    'command/read': {'sessionId': 'string', 'offset?': 'integer'},
    'command/write': {'sessionId': 'string', 'data': 'string'},
    'command/resize': {'sessionId': 'string', 'rows': 'integer', 'columns': 'integer'},
    'command/terminate': {'sessionId': 'string'},
    'command/list': {},
    'automation/create': {'prompt': 'string', 'cwd?': 'string', 'runAt?': 'number|null', 'intervalSeconds?': 'number', 'permissionProfile?': 'PermissionProfile', 'threadId?': 'string'},
    'automation/list': {},
    'automation/delete': {'automationId': 'string'},
    'browser/action': {'action': 'string', 'experimentalEnabled?': 'boolean', 'confirmed?': 'boolean'},
    'memory/read': {},
    'memory/write': {'key': 'string', 'value': 'unknown', 'consent?': 'boolean'},
    'memory/delete': {'key': 'string'},
    'config/read': {'cwd?': 'string', 'profile?': 'string'},
    'config/value/write': {'cwd?': 'string', 'scope?': 'string', 'key': 'string', 'value': 'unknown'},
    'config/batchWrite': {'cwd?': 'string', 'scope?': 'string', 'values': 'JsonObject'},
    'doctor': {'cwd?': 'string'},
}
RPC_RESULT_TYPES: dict[str, str] = {'initialize': 'InitializeResponse', 'thread/start': 'ThreadStartResponse', 'thread/resume': 'ThreadResumeResponse', 'thread/read': 'ThreadReadResponse', 'thread/list': 'ThreadListResponse', 'thread/status': 'ThreadStatusResponse', 'thread/fork': 'ThreadForkResponse', 'thread/name/set': 'ThreadNameSetResponse', 'thread/goal/set': 'ThreadGoalSetResponse', 'thread/goal/get': 'ThreadGoalGetResponse', 'thread/goal/clear': 'ThreadGoalClearResponse', 'thread/permissions/set': 'ThreadPermissionsSetResponse', 'thread/model/set': 'ThreadModelSetResponse', 'thread/archive': 'ThreadArchiveResponse', 'thread/unarchive': 'ThreadUnarchiveResponse', 'thread/delete': 'ThreadDeleteResponse', 'thread/compact/start': 'ThreadCompactStartResponse', 'thread/events/list': 'ThreadEventsListResponse', 'turn/start': 'TurnStartResponse', 'turn/read': 'TurnReadResponse', 'turn/list': 'TurnListResponse', 'turn/steer': 'TurnSteerResponse', 'turn/interrupt': 'TurnInterruptResponse', 'approval/list': 'ApprovalListResponse', 'approval/resolve': 'JsonObject', 'git/diff': 'GitDiffResponse', 'git/action': 'GitActionResponse', 'workspace/list': 'WorkspaceListResponse', 'workspace/read': 'WorkspaceReadResponse', 'workspace/write': 'WorkspaceWriteResponse', 'workspace/pickDirectory': 'WorkspacePickDirectoryResponse', 'workspace/pickFiles': 'WorkspacePickFilesResponse', 'workspace/import': 'WorkspaceImportResponse', 'workspace/importFromDialog': 'WorkspaceImportFromDialogResponse', 'review/start': 'ReviewStartResponse', 'agent/spawn': 'AgentSpawnResponse', 'agent/list': 'AgentListResponse', 'agent/wait': 'JsonObject', 'agent/steer': 'AgentSteerResponse', 'agent/interrupt': 'AgentInterruptResponse', 'agent/close': 'AgentCloseResponse', 'skills/list': 'SkillsListResponse', 'skills/read': 'SkillsReadResponse', 'hooks/list': 'HooksListResponse', 'plugin/list': 'PluginListResponse', 'plugin/install': 'PluginInstallResponse', 'plugin/uninstall': 'PluginUninstallResponse', 'mcpServer/configure': 'McpServerConfigureResponse', 'mcpServer/remove': 'McpServerRemoveResponse', 'mcpServerStatus/list': 'McpServerStatusListResponse', 'mcpServer/tools/list': 'McpServerToolsListResponse', 'mcpServer/tool/call': 'McpServerToolCallResponse', 'mcpServer/resources/list': 'McpServerResourcesListResponse', 'mcpServer/resource/read': 'McpServerResourceReadResponse', 'mcpServer/prompts/list': 'McpServerPromptsListResponse', 'mcpServer/prompt/get': 'McpServerPromptGetResponse', 'client/command': 'ClientCommandResponse', 'client/command/list': 'ClientCommandListResponse', 'command/exec': 'CommandExecResponse', 'command/read': 'CommandReadResponse', 'command/write': 'CommandWriteResponse', 'command/resize': 'CommandResizeResponse', 'command/terminate': 'CommandTerminateResponse', 'command/list': 'CommandListResponse', 'automation/create': 'AutomationCreateResponse', 'automation/list': 'AutomationListResponse', 'automation/delete': 'AutomationDeleteResponse', 'browser/action': 'BrowserActionResponse', 'memory/read': 'MemoryReadResponse', 'memory/write': 'MemoryWriteResponse', 'memory/delete': 'MemoryDeleteResponse', 'config/read': 'ConfigReadResponse', 'config/value/write': 'ConfigValueWriteResponse', 'config/batchWrite': 'ConfigBatchWriteResponse', 'doctor': 'JsonObject'}

def _matches_protocol_type(value: object, expected: str) -> bool:
    if '|' in expected:
        return any(_matches_protocol_type(value, option) for option in expected.split('|'))
    if expected.endswith('[]'):
        return isinstance(value, list) and all(_matches_protocol_type(item, expected[:-2]) for item in value)
    if expected == 'unknown':
        return True
    if expected == 'null':
        return value is None
    if expected == 'boolean':
        return isinstance(value, bool)
    if expected == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == 'string':
        return isinstance(value, str)
    definition = PROTOCOL_TYPE_DEFINITIONS.get(expected, {})
    if enum := definition.get('enum'):
        return value in enum
    if item_type := definition.get('map'):
        return isinstance(value, dict) and all(
            _matches_protocol_type(item, item_type) for item in value.values()
        )
    if variants := definition.get('variants'):
        if not isinstance(value, dict):
            return False
        variant = next((item for item in variants if item['type'] == value.get('type')), None)
        if variant is None:
            return False
        fields = variant.get('fields', {})
        required = {name for name in fields if not name.endswith('?')} | {'type'}
        allowed = {name.removesuffix('?') for name in fields} | {'type'}
        return required <= value.keys() <= allowed and all(
            _matches_protocol_type(item, fields[name] if name in fields else fields[f'{name}?'])
            for name, item in value.items()
            if name != 'type'
        )
    if not isinstance(value, dict):
        return False
    fields = definition.get('fields', {})
    required = {name for name in fields if not name.endswith('?')}
    allowed = {name.removesuffix('?') for name in fields}
    return (
        required <= value.keys()
        and (definition.get('additional') or value.keys() <= allowed)
        and all(
            _matches_protocol_type(item, fields[name] if name in fields else fields[f'{name}?'])
            for name, item in value.items()
            if name in allowed
        )
    )

def _validate_protocol_value(value: object, expected: str, name: str) -> None:
    if not _matches_protocol_type(value, expected):
        raise ValueError(f"param '{name}' must be {expected}")

def validate_rpc_params(method: str, params: object) -> None:
    if method not in RPC_PARAM_REQUIRED:
        return
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    if missing := RPC_PARAM_REQUIRED[method] - params.keys():
        raise ValueError(f"missing required params: {', '.join(sorted(missing))}")
    if method not in RPC_PARAM_ADDITIONAL and (unknown := params.keys() - RPC_PARAM_ALLOWED[method]):
        raise ValueError(f"unknown params: {', '.join(sorted(unknown))}")
    for name, value in params.items():
        types = RPC_PARAM_TYPES[method]
        key = name if name in types else f'{name}?'
        if key in types:
            _validate_protocol_value(value, types[key], name)

def validate_rpc_result(method: str, result: object) -> None:
    if expected := RPC_RESULT_TYPES.get(method):
        if not _matches_protocol_type(result, expected):
            raise ValueError(f"result for '{method}' must be {expected}")

CLIENT_NOTIFICATION_PARAM_REQUIRED: dict[str, frozenset[str]] = {
    "initialized": frozenset([]),
}
CLIENT_NOTIFICATION_PARAM_ALLOWED: dict[str, frozenset[str]] = {
    "initialized": frozenset([]),
}
CLIENT_NOTIFICATION_PARAM_TYPES: dict[str, dict[str, str]] = {
    'initialized': {},
}

def validate_client_notification_params(method: str, params: object) -> None:
    if method not in CLIENT_NOTIFICATION_PARAM_REQUIRED:
        raise ValueError(f"unknown client notification: {method}")
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    if missing := CLIENT_NOTIFICATION_PARAM_REQUIRED[method] - params.keys():
        raise ValueError(f"missing required params: {', '.join(sorted(missing))}")
    if unknown := params.keys() - CLIENT_NOTIFICATION_PARAM_ALLOWED[method]:
        raise ValueError(f"unknown params: {', '.join(sorted(unknown))}")
    for name, value in params.items():
        types = CLIENT_NOTIFICATION_PARAM_TYPES[method]
        _validate_protocol_value(value, types[name if name in types else f'{name}?'], name)

SERVER_NOTIFICATION_PARAM_REQUIRED: dict[str, frozenset[str]] = {
    "error": frozenset(['error', 'threadId', 'turnId', 'willRetry']),
    "thread/started": frozenset(['thread']),
    "thread/name/updated": frozenset(['threadId']),
    "thread/goal/updated": frozenset(['goal', 'threadId', 'turnId']),
    "thread/goal/cleared": frozenset(['threadId']),
    "thread/model/updated": frozenset(['model', 'threadId']),
    "thread/permissions/updated": frozenset(['permissionProfile', 'threadId']),
    "thread/archived": frozenset(['threadId']),
    "thread/unarchived": frozenset(['threadId']),
    "turn/started": frozenset(['threadId', 'turn']),
    "turn/completed": frozenset(['threadId', 'turn']),
    "item/started": frozenset(['item', 'startedAtMs', 'threadId', 'turnId']),
    "item/completed": frozenset(['completedAtMs', 'item', 'threadId', 'turnId']),
    "item/agentMessage/delta": frozenset(['delta', 'itemId', 'threadId', 'turnId']),
    "item/reasoning/textDelta": frozenset(['contentIndex', 'delta', 'itemId', 'threadId', 'turnId']),
    "item/reasoning/summaryTextDelta": frozenset(['delta', 'itemId', 'summaryIndex', 'threadId', 'turnId']),
    "item/commandExecution/outputDelta": frozenset(['delta', 'itemId', 'threadId', 'turnId']),
    "thread/compacted": frozenset(['threadId', 'turnId']),
    "agent/spawned": frozenset(['childThreadId', 'role', 'threadId', 'worktree']),
}
SERVER_NOTIFICATION_PARAM_ALLOWED: dict[str, frozenset[str]] = {
    "error": frozenset(['error', 'threadId', 'turnId', 'willRetry']),
    "thread/started": frozenset(['thread']),
    "thread/name/updated": frozenset(['threadId', 'threadName']),
    "thread/goal/updated": frozenset(['goal', 'threadId', 'turnId']),
    "thread/goal/cleared": frozenset(['threadId']),
    "thread/model/updated": frozenset(['model', 'threadId']),
    "thread/permissions/updated": frozenset(['permissionProfile', 'threadId']),
    "thread/archived": frozenset(['threadId']),
    "thread/unarchived": frozenset(['threadId']),
    "turn/started": frozenset(['threadId', 'turn']),
    "turn/completed": frozenset(['threadId', 'turn']),
    "item/started": frozenset(['item', 'startedAtMs', 'threadId', 'turnId']),
    "item/completed": frozenset(['completedAtMs', 'item', 'threadId', 'turnId']),
    "item/agentMessage/delta": frozenset(['delta', 'itemId', 'threadId', 'turnId']),
    "item/reasoning/textDelta": frozenset(['contentIndex', 'delta', 'itemId', 'threadId', 'turnId']),
    "item/reasoning/summaryTextDelta": frozenset(['delta', 'itemId', 'summaryIndex', 'threadId', 'turnId']),
    "item/commandExecution/outputDelta": frozenset(['delta', 'itemId', 'threadId', 'turnId']),
    "thread/compacted": frozenset(['threadId', 'turnId']),
    "agent/spawned": frozenset(['childThreadId', 'role', 'threadId', 'worktree']),
}
SERVER_NOTIFICATION_PARAM_TYPES: dict[str, dict[str, str]] = {
    'error': {'error': 'CodexTurnError', 'willRetry': 'boolean', 'threadId': 'string', 'turnId': 'string'},
    'thread/started': {'thread': 'CodexThread'},
    'thread/name/updated': {'threadId': 'string', 'threadName?': 'string'},
    'thread/goal/updated': {'threadId': 'string', 'turnId': 'string|null', 'goal': 'CodexThreadGoal'},
    'thread/goal/cleared': {'threadId': 'string'},
    'thread/model/updated': {'threadId': 'string', 'model': 'string'},
    'thread/permissions/updated': {'threadId': 'string', 'permissionProfile': 'PermissionProfile'},
    'thread/archived': {'threadId': 'string'},
    'thread/unarchived': {'threadId': 'string'},
    'turn/started': {'threadId': 'string', 'turn': 'CodexTurn'},
    'turn/completed': {'threadId': 'string', 'turn': 'CodexTurn'},
    'item/started': {'item': 'ThreadItem', 'threadId': 'string', 'turnId': 'string', 'startedAtMs': 'integer'},
    'item/completed': {'item': 'ThreadItem', 'threadId': 'string', 'turnId': 'string', 'completedAtMs': 'integer'},
    'item/agentMessage/delta': {'threadId': 'string', 'turnId': 'string', 'itemId': 'string', 'delta': 'string'},
    'item/reasoning/textDelta': {'threadId': 'string', 'turnId': 'string', 'itemId': 'string', 'delta': 'string', 'contentIndex': 'integer'},
    'item/reasoning/summaryTextDelta': {'threadId': 'string', 'turnId': 'string', 'itemId': 'string', 'delta': 'string', 'summaryIndex': 'integer'},
    'item/commandExecution/outputDelta': {'threadId': 'string', 'turnId': 'string', 'itemId': 'string', 'delta': 'string'},
    'thread/compacted': {'threadId': 'string', 'turnId': 'string'},
    'agent/spawned': {'threadId': 'string', 'childThreadId': 'string', 'role': 'string', 'worktree': 'string'},
}

def validate_server_notification_params(method: str, params: object) -> None:
    if method not in SERVER_NOTIFICATION_PARAM_REQUIRED:
        raise ValueError(f"unknown server notification: {method}")
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    if missing := SERVER_NOTIFICATION_PARAM_REQUIRED[method] - params.keys():
        raise ValueError(f"missing required params: {', '.join(sorted(missing))}")
    if unknown := params.keys() - SERVER_NOTIFICATION_PARAM_ALLOWED[method]:
        raise ValueError(f"unknown params: {', '.join(sorted(unknown))}")
    for name, value in params.items():
        types = SERVER_NOTIFICATION_PARAM_TYPES[method]
        _validate_protocol_value(value, types[name if name in types else f'{name}?'], name)

SERVER_REQUEST_PARAM_TYPES: dict[str, dict[str, str]] = {
    'item/commandExecution/requestApproval': {'threadId': 'string', 'turnId': 'string', 'itemId': 'string', 'startedAtMs': 'integer', 'approvalId?': 'string|null', 'environmentId': 'string|null', 'reason?': 'string|null', 'networkApprovalContext?': 'JsonObject|null', 'command?': 'string|null', 'cwd?': 'string|null', 'commandActions?': 'JsonObject[]|null', 'additionalPermissions?': 'JsonObject|null', 'proposedExecpolicyAmendment?': 'JsonObject|null', 'proposedNetworkPolicyAmendments?': 'JsonObject[]|null', 'availableDecisions?': 'CommandExecutionApprovalDecision[]|null'},
    'item/fileChange/requestApproval': {'threadId': 'string', 'turnId': 'string', 'itemId': 'string', 'startedAtMs': 'integer', 'reason?': 'string|null', 'grantRoot?': 'string|null'},
}
SERVER_REQUEST_RESULT_TYPES: dict[str, str] = {'item/commandExecution/requestApproval': 'ItemCommandExecutionRequestApprovalResponse', 'item/fileChange/requestApproval': 'ItemFileChangeRequestApprovalResponse'}

def validate_server_request_params(method: str, params: object) -> None:
    types = SERVER_REQUEST_PARAM_TYPES.get(method)
    if types is None:
        raise ValueError(f"unknown server request: {method}")
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    required = {name for name in types if not name.endswith('?')}
    allowed = {name.removesuffix('?') for name in types}
    if missing := required - params.keys():
        raise ValueError(f"missing required params: {', '.join(sorted(missing))}")
    if unknown := params.keys() - allowed:
        raise ValueError(f"unknown params: {', '.join(sorted(unknown))}")
    for name, value in params.items():
        _validate_protocol_value(value, types[name if name in types else f'{name}?'], name)

def validate_server_request_result(method: str, result: object) -> None:
    if expected := SERVER_REQUEST_RESULT_TYPES.get(method):
        if not _matches_protocol_type(result, expected):
            raise ValueError(f"result for '{method}' must be {expected}")
