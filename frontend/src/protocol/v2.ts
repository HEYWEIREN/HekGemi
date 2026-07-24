// Generated from protocol/v2.json. Do not edit.
export const PROTOCOL_VERSION = "2.0" as const;
export type RequestId = number | string;
export type RpcMethod = "initialize" | "thread/start" | "thread/resume" | "thread/read" | "thread/list" | "thread/status" | "thread/fork" | "thread/name/set" | "thread/goal/set" | "thread/goal/get" | "thread/goal/clear" | "thread/permissions/set" | "thread/model/set" | "thread/archive" | "thread/unarchive" | "thread/delete" | "thread/compact/start" | "thread/events/list" | "turn/start" | "turn/read" | "turn/list" | "turn/steer" | "turn/interrupt" | "approval/list" | "approval/resolve" | "git/diff" | "git/action" | "workspace/list" | "workspace/read" | "workspace/write" | "workspace/pickDirectory" | "workspace/pickFiles" | "workspace/import" | "workspace/importFromDialog" | "review/start" | "agent/spawn" | "agent/list" | "agent/wait" | "agent/steer" | "agent/interrupt" | "agent/close" | "skills/list" | "skills/read" | "hooks/list" | "plugin/list" | "plugin/install" | "plugin/uninstall" | "mcpServer/configure" | "mcpServer/remove" | "mcpServerStatus/list" | "mcpServer/tools/list" | "mcpServer/tool/call" | "mcpServer/resources/list" | "mcpServer/resource/read" | "mcpServer/prompts/list" | "mcpServer/prompt/get" | "client/command" | "client/command/list" | "command/exec" | "command/read" | "command/write" | "command/resize" | "command/terminate" | "command/list" | "automation/create" | "automation/list" | "automation/delete" | "browser/action" | "memory/read" | "memory/write" | "memory/delete" | "config/read" | "config/value/write" | "config/batchWrite" | "doctor";
export type ClientNotificationMethod = "initialized";
export type ServerNotificationMethod = "error" | "thread/started" | "thread/name/updated" | "thread/goal/updated" | "thread/goal/cleared" | "thread/model/updated" | "thread/permissions/updated" | "thread/archived" | "thread/unarchived" | "turn/started" | "turn/completed" | "item/started" | "item/completed" | "item/agentMessage/delta" | "item/reasoning/textDelta" | "item/reasoning/summaryTextDelta" | "item/commandExecution/outputDelta" | "thread/compacted" | "agent/spawned";
export type ServerRequestMethod = "item/commandExecution/requestApproval" | "item/fileChange/requestApproval";
export type EventType = "thread/started" | "thread/name/updated" | "thread/goal/updated" | "thread/goal/cleared" | "thread/model/updated" | "thread/permissions/updated" | "thread/context/updated" | "thread/archived" | "thread/unarchived" | "thread/forked" | "turn/started" | "turn/completed" | "turn/failed" | "turn/interrupted" | "turn/limited" | "item/created" | "item/started" | "item/delta" | "item/completed" | "item/tool_started" | "item/tool_completed" | "item/tool_interrupted" | "item/model_response" | "approval/required" | "approval/resolved" | "model/call_started" | "model/call_completed" | "model/call_failed" | "agent/checkpoint" | "agent/spawned" | "client/command" | "git/action";
export type ItemType = "user_message" | "assistant_message" | "reasoning" | "tool" | "approval" | "review_finding" | "compaction" | "error" | "model_attempt" | "checkpoint" | "model_response" | "client_command" | "user_shell";

export type PermissionProfile = "read-only" | "workspace-write" | "danger-full-access";

export type ThreadStatus = "idle" | "running" | "closed";

export type ProtocolTurnStatus = "running" | "completed" | "interrupted" | "failed" | "limited";

export type ApprovalDecision = "approve" | "reject";

export type ApprovalScope = "once" | "turn" | "thread";

export type CommandExecutionApprovalDecision = "accept" | "acceptForSession" | "decline" | "cancel";

export type FileChangeApprovalDecision = "accept" | "acceptForSession" | "decline" | "cancel";

export type TurnApprovalPolicy = "untrusted" | "on-request" | "never";

export type ReasoningSummary = "auto" | "concise" | "detailed" | "none";

export type Personality = "none" | "friendly" | "pragmatic";

export type NetworkAccess = "restricted" | "enabled";

export type ApprovalsReviewer = "user" | "auto_review" | "guardian_subagent";

export type AdditionalContextKind = "untrusted" | "application";

export type AdditionalContext = Record<string, AdditionalContextEntry>;

export type CollaborationModeKind = "plan" | "default";

export type ImageDetail = "auto" | "low" | "high" | "original";

export type CodexTurnStatus = "inProgress" | "completed" | "interrupted" | "failed";

export type CodexTurnItemsView = "notLoaded" | "summary" | "full";

export type CommandExecutionSource = "agent" | "userShell" | "unifiedExecStartup" | "unifiedExecInteraction";

export type CommandExecutionStatus = "inProgress" | "completed" | "failed" | "declined";

export type PatchApplyStatus = "inProgress" | "completed" | "failed" | "declined";

export type ReviewDelivery = "inline" | "detached";

export type CodexThreadGoalStatus = "active" | "paused" | "blocked" | "usageLimited" | "budgetLimited" | "complete";

export type JsonObject = Record<string, unknown>;

export type AdditionalContextEntry = {
  value: string;
  kind: AdditionalContextKind;
};

export type CollaborationSettings = {
  model: string;
  reasoning_effort: string | null;
  developer_instructions: string | null;
};

export type CollaborationMode = {
  mode: CollaborationModeKind;
  settings: CollaborationSettings;
};

export type SandboxPolicy = { type: 'dangerFullAccess'; } | { type: 'readOnly'; networkAccess?: boolean; } | { type: 'externalSandbox'; networkAccess?: NetworkAccess; } | { type: 'workspaceWrite'; writableRoots?: Array<string>; networkAccess?: boolean; excludeTmpdirEnvVar?: boolean; excludeSlashTmp?: boolean; };

export type Thread = {
  id: string;
  cwd: string;
  status: ThreadStatus;
  name: string;
  goal: string;
  model: string;
  permission_profile: PermissionProfile;
  git_info: JsonObject;
  approval_policy: string;
  network_access: boolean;
  reasoning_effort: string;
  reasoning_summary: string;
  service_tier: string | null;
  personality: string;
  collaboration_mode: string;
  developer_instructions: string;
  additional_context: AdditionalContext;
  parent_thread_id: string | null;
  forked_from_id: string | null;
  archived: boolean;
  created_at: number;
  updated_at: number;
  last_seq: number;
};

export type Turn = {
  id: string;
  thread_id: string;
  kind: string;
  context: JsonObject;
  status: ProtocolTurnStatus;
  started_at: number;
  ended_at: number | null;
  usage: JsonObject;
  error: string;
  final_output: string;
};

export type ByteRange = {
  start: number;
  end: number;
};

export type TextElement = {
  byteRange: ByteRange;
  placeholder: string | null;
};

export type UserInput = { type: 'text'; text: string; text_elements?: Array<TextElement>; } | { type: 'image'; url: string; detail?: ImageDetail; } | { type: 'localImage'; path: string; detail?: ImageDetail; } | { type: 'audio'; url: string; } | { type: 'localAudio'; path: string; } | { type: 'skill'; name: string; path: string; } | { type: 'mention'; name: string; path: string; };

export type Item = {
  id: string;
  type: ItemType;
  status: string;
  content: string | Array<UserInput>;
  summary: string;
  output: string;
  callId: string;
  name: string;
  isError: boolean;
  metadata: JsonObject;
};

export type Event = {
  id: string;
  thread_id: string;
  turn_id: string | null;
  seq: number;
  type: EventType;
  timestamp: number;
  data: JsonObject;
};

export type TerminalSession = {
  id: string;
  cwd: string;
  pid: number;
  running: boolean;
  returncode: number | null;
  output: string;
  offset: number;
};

export type DiffFile = {
  status: string;
  path: string;
};

export type ClientInfo = {
  name: string;
  title: string | null;
  version: string;
};

export type InitializeCapabilities = {
  experimentalApi: boolean;
  requestAttestation: boolean;
  mcpServerOpenaiFormElicitation?: boolean;
  optOutNotificationMethods?: Array<string> | null;
};

export type CodexThreadStatus = { type: 'notLoaded'; } | { type: 'idle'; } | { type: 'systemError'; } | { type: 'active'; activeFlags: Array<string>; };

export type ReviewTarget = { type: 'uncommittedChanges'; } | { type: 'baseBranch'; branch: string; } | { type: 'commit'; sha: string; title?: string | null; } | { type: 'custom'; instructions: string; };

export type PatchChangeKind = { type: 'add'; } | { type: 'delete'; } | { type: 'update'; move_path: string | null; };

export type CodexTurnError = {
  message: string;
  codexErrorInfo: JsonObject | null;
  additionalDetails: string | null;
};

export type CodexGitInfo = {
  sha: string | null;
  branch: string | null;
  originUrl: string | null;
};

export type FileUpdateChange = {
  path: string;
  kind: PatchChangeKind;
  diff: string;
};

export type ThreadItem = { type: 'userMessage'; id: string; clientId: string | null; content: Array<UserInput>; } | { type: 'agentMessage'; id: string; text: string; phase: string | null; memoryCitation: JsonObject | null; } | { type: 'reasoning'; id: string; summary: Array<string>; content: Array<string>; } | { type: 'reviewFinding'; id: string; title: string; body: string; file: string; start: number | null; end: number | null; priority: number; } | { type: 'commandExecution'; id: string; command: string; cwd: string; processId: string | null; source: CommandExecutionSource; status: CommandExecutionStatus; commandActions: Array<JsonObject>; aggregatedOutput: string | null; exitCode: number | null; durationMs: number | null; } | { type: 'fileChange'; id: string; changes: Array<FileUpdateChange>; status: PatchApplyStatus; } | { type: 'contextCompaction'; id: string; };

export type CodexTurn = {
  id: string;
  items: Array<ThreadItem>;
  itemsView: CodexTurnItemsView;
  status: CodexTurnStatus;
  error: CodexTurnError | null;
  startedAt: number | null;
  completedAt: number | null;
  durationMs: number | null;
};

export type CodexThread = {
  id: string;
  sessionId: string;
  forkedFromId: string | null;
  parentThreadId: string | null;
  preview: string;
  ephemeral: boolean;
  modelProvider: string;
  createdAt: number;
  updatedAt: number;
  recencyAt: number | null;
  status: CodexThreadStatus;
  path: string | null;
  cwd: string;
  cliVersion: string;
  source: string;
  threadSource: string | null;
  agentNickname: string | null;
  agentRole: string | null;
  gitInfo: CodexGitInfo | null;
  name: string | null;
  turns: Array<CodexTurn>;
};

export type CodexThreadGoal = {
  threadId: string;
  objective: string;
  status: CodexThreadGoalStatus;
  tokenBudget: number | null;
  tokensUsed: number;
  timeUsedSeconds: number;
  createdAt: number;
  updatedAt: number;
};

export type WorkspaceEntry = {
  name: string;
  path: string;
  type: string;
  size: number;
  mtime: number;
};

export type InitializeParams = {
  clientInfo: ClientInfo;
  capabilities: InitializeCapabilities | null;
};

export type InitializeResponse = {
  userAgent: string;
  codexHome: string;
  platformFamily: string;
  platformOs: string;
  protocolVersion: string;
  serverInfo: JsonObject;
  capabilities: JsonObject;
};

export type ThreadStartParams = {
  cwd?: string;
  name?: string;
  model?: string;
  permissionProfile?: PermissionProfile;
  confirmed?: boolean;
};

export type ThreadStartResponse = {
  thread: CodexThread;
};

export type ThreadResumeParams = {
  threadId: string;
};

export type ThreadResumeResponse = {
  thread: CodexThread;
  model: string;
  permissionProfile: PermissionProfile;
  usage: JsonObject;
  turns: Array<CodexTurn>;
  items: Array<ThreadItem>;
  events: Array<Event>;
  cursor: number;
  pendingApprovals: Array<JsonObject>;
};

export type ThreadReadParams = {
  threadId: string;
  includeTurns?: boolean;
  includeItems?: boolean;
};

export type ThreadReadResponse = {
  thread: CodexThread;
  model: string;
  permissionProfile: PermissionProfile;
  usage: JsonObject;
  turns?: Array<CodexTurn>;
  items?: Array<ThreadItem>;
};

export type ThreadListParams = {
  archived?: boolean | null;
  searchTerm?: string;
};

export type ThreadListResponse = {
  data: Array<CodexThread>;
};

export type ThreadStatusParams = {
  threadId: string;
};

export type ThreadStatusResponse = {
  thread: CodexThread;
  permissionProfile: PermissionProfile;
  usage: JsonObject;
  mode: string;
  maturity: string;
  model: JsonObject;
  calls: JsonObject;
  activity: JsonObject;
  sandbox: JsonObject;
  git: JsonObject;
};

export type ThreadForkParams = {
  threadId: string;
  lastTurnId?: string | null;
  beforeTurnId?: string | null;
};

export type ThreadForkResponse = {
  thread: CodexThread;
};

export type ThreadNameSetParams = {
  threadId: string;
  name: string;
};

export type ThreadNameSetResponse = {
  thread: CodexThread;
};

export type ThreadGoalSetParams = {
  threadId: string;
  goal: string;
};

export type ThreadGoalSetResponse = {
  thread: CodexThread;
};

export type ThreadGoalGetParams = {
  threadId: string;
};

export type ThreadGoalGetResponse = {
  goal: string;
};

export type ThreadGoalClearParams = {
  threadId: string;
};

export type ThreadGoalClearResponse = {
  thread: CodexThread;
};

export type ThreadPermissionsSetParams = {
  threadId: string;
  permissionProfile: PermissionProfile;
  confirmed?: boolean;
};

export type ThreadPermissionsSetResponse = {
  thread: CodexThread;
};

export type ThreadModelSetParams = {
  threadId: string;
  model: string;
};

export type ThreadModelSetResponse = {
  thread: CodexThread;
};

export type ThreadArchiveParams = {
  threadId: string;
};

export type ThreadArchiveResponse = {
  thread: CodexThread;
};

export type ThreadUnarchiveParams = {
  threadId: string;
};

export type ThreadUnarchiveResponse = {
  thread: CodexThread;
};

export type ThreadDeleteParams = {
  threadId: string;
};

export type ThreadDeleteResponse = {
};

export type ThreadCompactStartParams = {
  threadId: string;
};

export type ThreadCompactStartResponse = {
};

export type ThreadEventsListParams = {
  threadId: string;
  after?: number;
};

export type ThreadEventsListResponse = {
  data: Array<Event>;
};

export type TurnStartParams = {
  threadId: string;
  input: Array<UserInput>;
  cwd?: string | null;
  model?: string | null;
  permissions?: string | null;
  approvalPolicy?: TurnApprovalPolicy | null;
  sandboxPolicy?: SandboxPolicy | null;
  effort?: string | null;
  summary?: ReasoningSummary | null;
  serviceTier?: string | null;
  personality?: Personality | null;
  clientUserMessageId?: string | null;
  responsesapiClientMetadata?: JsonObject | null;
  additionalContext?: AdditionalContext | null;
  environments?: Array<JsonObject> | null;
  runtimeWorkspaceRoots?: Array<string> | null;
  approvalsReviewer?: ApprovalsReviewer | null;
  outputSchema?: unknown | null;
  collaborationMode?: CollaborationMode | null;
  multiAgentMode?: unknown | null;
};

export type TurnStartResponse = {
  turn: CodexTurn;
};

export type TurnReadParams = {
  turnId: string;
};

export type TurnReadResponse = {
  turn: CodexTurn;
};

export type TurnListParams = {
  threadId: string;
};

export type TurnListResponse = {
  data: Array<CodexTurn>;
};

export type TurnSteerParams = {
  threadId: string;
  expectedTurnId: string;
  input: Array<UserInput>;
  clientUserMessageId?: string | null;
  responsesapiClientMetadata?: JsonObject | null;
  additionalContext?: AdditionalContext | null;
};

export type TurnSteerResponse = {
  turnId: string;
};

export type TurnInterruptParams = {
  threadId: string;
  turnId: string;
};

export type TurnInterruptResponse = {
};

export type ApprovalListParams = {
  threadId?: string;
};

export type ApprovalListResponse = {
  data: Array<JsonObject>;
};

export type ApprovalResolveParams = {
  threadId: string;
  requestId: string;
  decision: ApprovalDecision;
  comment?: string;
  scope?: ApprovalScope;
};

export type ApprovalResolveResponse = JsonObject;

export type GitDiffParams = {
  threadId: string;
  maxBytes?: number;
};

export type GitDiffResponse = {
  available: boolean;
  patch: string;
  files: Array<DiffFile>;
  dirty: boolean;
  truncated: boolean;
  source?: string;
};

export type GitActionParams = {
  threadId: string;
  action: string;
  paths?: Array<string>;
  confirmed?: boolean;
};

export type GitActionResponse = {
  output: string;
  returncode: number;
};

export type WorkspaceListParams = {
  threadId?: string;
  cwd?: string;
  path?: string;
};

export type WorkspaceListResponse = {
  root: string;
  path: string;
  entries: Array<WorkspaceEntry>;
};

export type WorkspaceReadParams = {
  threadId?: string;
  cwd?: string;
  path: string;
  offset?: number;
  limit?: number;
};

export type WorkspaceReadResponse = {
  path: string;
  binary: boolean;
  truncated: boolean;
  content: string;
  size: number;
  mtime: number;
};

export type WorkspaceWriteParams = {
  threadId?: string;
  cwd?: string;
  path: string;
  content: string;
  expectedMtime?: number;
};

export type WorkspaceWriteResponse = {
  path: string;
  size: number;
  mtime: number;
};

export type WorkspacePickDirectoryParams = {
  initial?: string;
};

export type WorkspacePickDirectoryResponse = {
  path: string;
};

export type WorkspacePickFilesParams = {
  initial?: string;
  multiple?: boolean;
};

export type WorkspacePickFilesResponse = {
  paths: Array<string>;
};

export type WorkspaceImportParams = {
  threadId?: string;
  cwd?: string;
  dest?: string;
  files: Array<JsonObject>;
};

export type WorkspaceImportResponse = {
  root: string;
  written: Array<JsonObject>;
};

export type WorkspaceImportFromDialogParams = {
  threadId?: string;
  cwd?: string;
  dest?: string;
  initial?: string;
};

export type WorkspaceImportFromDialogResponse = {
  root: string;
  written: Array<JsonObject>;
  cancelled: boolean;
};

export type ReviewStartParams = {
  threadId: string;
  target: ReviewTarget;
  delivery?: ReviewDelivery | null;
};

export type ReviewStartResponse = {
  turn: CodexTurn;
  reviewThreadId: string;
};

export type AgentSpawnParams = {
  threadId: string;
  task: string;
  role?: string;
  worktree?: boolean | null;
};

export type AgentSpawnResponse = {
  thread: CodexThread;
};

export type AgentListParams = {
  threadId: string;
};

export type AgentListResponse = {
  data: Array<JsonObject>;
};

export type AgentWaitParams = {
  childThreadId: string;
  timeout?: number | null;
};

export type AgentWaitResponse = JsonObject;

export type AgentSteerParams = {
  childThreadId: string;
  input: string;
};

export type AgentSteerResponse = {
  turnId: string;
};

export type AgentInterruptParams = {
  childThreadId: string;
};

export type AgentInterruptResponse = {
  thread: CodexThread;
};

export type AgentCloseParams = {
  childThreadId: string;
};

export type AgentCloseResponse = {
  thread: CodexThread;
};

export type SkillsListParams = {
  cwd?: string;
};

export type SkillsListResponse = {
  data: Array<JsonObject>;
};

export type SkillsReadParams = {
  name: string;
  cwd?: string;
};

export type SkillsReadResponse = {
  skill: JsonObject;
};

export type HooksListParams = {
  cwd?: string;
};

export type HooksListResponse = {
  data: Array<JsonObject>;
};

export type PluginListParams = {
};

export type PluginListResponse = {
  data: Array<JsonObject>;
};

export type PluginInstallParams = {
  source?: string;
  path?: string;
};

export type PluginInstallResponse = {
  plugin: JsonObject;
};

export type PluginUninstallParams = {
  name: string;
};

export type PluginUninstallResponse = {
};

export type McpServerConfigureParams = {
  name: string;
  config: JsonObject;
};

export type McpServerConfigureResponse = {
};

export type McpServerRemoveParams = {
  name: string;
};

export type McpServerRemoveResponse = {
};

export type McpServerStatusListParams = {
};

export type McpServerStatusListResponse = {
  data: Array<JsonObject>;
};

export type McpServerToolsListParams = {
  name: string;
};

export type McpServerToolsListResponse = {
  data: Array<JsonObject>;
};

export type McpServerToolCallParams = {
  name: string;
  tool: string;
  arguments?: JsonObject;
};

export type McpServerToolCallResponse = {
  result: unknown;
};

export type McpServerResourcesListParams = {
  name: string;
};

export type McpServerResourcesListResponse = {
  data: Array<JsonObject>;
};

export type McpServerResourceReadParams = {
  name: string;
  uri: string;
};

export type McpServerResourceReadResponse = {
  resource: JsonObject;
};

export type McpServerPromptsListParams = {
  name: string;
};

export type McpServerPromptsListResponse = {
  data: Array<JsonObject>;
};

export type McpServerPromptGetParams = {
  name: string;
  prompt: string;
  arguments?: JsonObject;
};

export type McpServerPromptGetResponse = {
  prompt: JsonObject;
};

export type ClientCommandParams = {
  threadId: string;
  command: string;
  argument?: string;
};

export type ClientCommandResponse = {
  accepted: boolean;
  handled: boolean;
  command: string;
  event: Event;
};

export type ClientCommandListParams = {
};

export type ClientCommandListResponse = {
  data: Array<JsonObject>;
};

export type CommandExecParams = {
  threadId: string;
  command: string;
  cwd?: string;
  pty?: boolean;
  networkAccess?: boolean;
};

export type CommandExecResponse = {
  session: TerminalSession;
};

export type CommandReadParams = {
  sessionId: string;
  offset?: number;
};

export type CommandReadResponse = {
  session: TerminalSession;
};

export type CommandWriteParams = {
  sessionId: string;
  data: string;
};

export type CommandWriteResponse = {
  session: TerminalSession;
};

export type CommandResizeParams = {
  sessionId: string;
  rows: number;
  columns: number;
};

export type CommandResizeResponse = {
  session: TerminalSession;
};

export type CommandTerminateParams = {
  sessionId: string;
};

export type CommandTerminateResponse = {
  session: TerminalSession;
};

export type CommandListParams = {
};

export type CommandListResponse = {
  data: Array<TerminalSession>;
};

export type AutomationCreateParams = {
  prompt: string;
  cwd?: string;
  runAt?: number | null;
  intervalSeconds?: number;
  permissionProfile?: PermissionProfile;
  threadId?: string;
};

export type AutomationCreateResponse = {
  automation: JsonObject;
};

export type AutomationListParams = {
};

export type AutomationListResponse = {
  data: Array<JsonObject>;
};

export type AutomationDeleteParams = {
  automationId: string;
};

export type AutomationDeleteResponse = {
};

export type BrowserActionParams = {
  action: string;
  experimentalEnabled?: boolean;
  confirmed?: boolean;
  [key: string]: unknown;
};

export type BrowserActionResponse = {
  result: JsonObject;
};

export type MemoryReadParams = {
};

export type MemoryReadResponse = {
  data: JsonObject;
};

export type MemoryWriteParams = {
  key: string;
  value: unknown;
  consent?: boolean;
};

export type MemoryWriteResponse = {
  data: JsonObject;
};

export type MemoryDeleteParams = {
  key: string;
};

export type MemoryDeleteResponse = {
  data: JsonObject;
};

export type ConfigReadParams = {
  cwd?: string;
  profile?: string;
};

export type ConfigReadResponse = {
  config: JsonObject;
  cwd: string;
  sources: Array<string>;
  projectTrusted: boolean;
};

export type ConfigValueWriteParams = {
  cwd?: string;
  scope?: string;
  key: string;
  value: unknown;
};

export type ConfigValueWriteResponse = {
  path: string;
};

export type ConfigBatchWriteParams = {
  cwd?: string;
  scope?: string;
  values: JsonObject;
};

export type ConfigBatchWriteResponse = {
  path: string;
};

export type DoctorParams = {
  cwd?: string;
};

export type DoctorResponse = JsonObject;

export type ItemCommandExecutionRequestApprovalParams = {
  threadId: string;
  turnId: string;
  itemId: string;
  startedAtMs: number;
  approvalId?: string | null;
  environmentId: string | null;
  reason?: string | null;
  networkApprovalContext?: JsonObject | null;
  command?: string | null;
  cwd?: string | null;
  commandActions?: Array<JsonObject> | null;
  additionalPermissions?: JsonObject | null;
  proposedExecpolicyAmendment?: JsonObject | null;
  proposedNetworkPolicyAmendments?: Array<JsonObject> | null;
  availableDecisions?: Array<CommandExecutionApprovalDecision> | null;
};

export type ItemCommandExecutionRequestApprovalResponse = {
  decision: CommandExecutionApprovalDecision;
};

export type ItemFileChangeRequestApprovalParams = {
  threadId: string;
  turnId: string;
  itemId: string;
  startedAtMs: number;
  reason?: string | null;
  grantRoot?: string | null;
};

export type ItemFileChangeRequestApprovalResponse = {
  decision: FileChangeApprovalDecision;
};

export type InitializedParams = {
};

export type ErrorNotificationParams = {
  error: CodexTurnError;
  willRetry: boolean;
  threadId: string;
  turnId: string;
};

export type ThreadStartedNotificationParams = {
  thread: CodexThread;
};

export type ThreadNameUpdatedNotificationParams = {
  threadId: string;
  threadName?: string;
};

export type ThreadGoalUpdatedNotificationParams = {
  threadId: string;
  turnId: string | null;
  goal: CodexThreadGoal;
};

export type ThreadGoalClearedNotificationParams = {
  threadId: string;
};

export type ThreadModelUpdatedNotificationParams = {
  threadId: string;
  model: string;
};

export type ThreadPermissionsUpdatedNotificationParams = {
  threadId: string;
  permissionProfile: PermissionProfile;
};

export type ThreadArchivedNotificationParams = {
  threadId: string;
};

export type ThreadUnarchivedNotificationParams = {
  threadId: string;
};

export type TurnStartedNotificationParams = {
  threadId: string;
  turn: CodexTurn;
};

export type TurnCompletedNotificationParams = {
  threadId: string;
  turn: CodexTurn;
};

export type ItemStartedNotificationParams = {
  item: ThreadItem;
  threadId: string;
  turnId: string;
  startedAtMs: number;
};

export type ItemCompletedNotificationParams = {
  item: ThreadItem;
  threadId: string;
  turnId: string;
  completedAtMs: number;
};

export type ItemAgentMessageDeltaNotificationParams = {
  threadId: string;
  turnId: string;
  itemId: string;
  delta: string;
};

export type ItemReasoningTextDeltaNotificationParams = {
  threadId: string;
  turnId: string;
  itemId: string;
  delta: string;
  contentIndex: number;
};

export type ItemReasoningSummaryTextDeltaNotificationParams = {
  threadId: string;
  turnId: string;
  itemId: string;
  delta: string;
  summaryIndex: number;
};

export type ItemCommandExecutionOutputDeltaNotificationParams = {
  threadId: string;
  turnId: string;
  itemId: string;
  delta: string;
};

export type ThreadCompactedNotificationParams = {
  threadId: string;
  turnId: string;
};

export type AgentSpawnedNotificationParams = {
  threadId: string;
  childThreadId: string;
  role: string;
  worktree: string;
};

export interface RpcSchema {
  "initialize": { params: InitializeParams; result: InitializeResponse };
  "thread/start": { params: ThreadStartParams; result: ThreadStartResponse };
  "thread/resume": { params: ThreadResumeParams; result: ThreadResumeResponse };
  "thread/read": { params: ThreadReadParams; result: ThreadReadResponse };
  "thread/list": { params: ThreadListParams; result: ThreadListResponse };
  "thread/status": { params: ThreadStatusParams; result: ThreadStatusResponse };
  "thread/fork": { params: ThreadForkParams; result: ThreadForkResponse };
  "thread/name/set": { params: ThreadNameSetParams; result: ThreadNameSetResponse };
  "thread/goal/set": { params: ThreadGoalSetParams; result: ThreadGoalSetResponse };
  "thread/goal/get": { params: ThreadGoalGetParams; result: ThreadGoalGetResponse };
  "thread/goal/clear": { params: ThreadGoalClearParams; result: ThreadGoalClearResponse };
  "thread/permissions/set": { params: ThreadPermissionsSetParams; result: ThreadPermissionsSetResponse };
  "thread/model/set": { params: ThreadModelSetParams; result: ThreadModelSetResponse };
  "thread/archive": { params: ThreadArchiveParams; result: ThreadArchiveResponse };
  "thread/unarchive": { params: ThreadUnarchiveParams; result: ThreadUnarchiveResponse };
  "thread/delete": { params: ThreadDeleteParams; result: ThreadDeleteResponse };
  "thread/compact/start": { params: ThreadCompactStartParams; result: ThreadCompactStartResponse };
  "thread/events/list": { params: ThreadEventsListParams; result: ThreadEventsListResponse };
  "turn/start": { params: TurnStartParams; result: TurnStartResponse };
  "turn/read": { params: TurnReadParams; result: TurnReadResponse };
  "turn/list": { params: TurnListParams; result: TurnListResponse };
  "turn/steer": { params: TurnSteerParams; result: TurnSteerResponse };
  "turn/interrupt": { params: TurnInterruptParams; result: TurnInterruptResponse };
  "approval/list": { params: ApprovalListParams; result: ApprovalListResponse };
  "approval/resolve": { params: ApprovalResolveParams; result: ApprovalResolveResponse };
  "git/diff": { params: GitDiffParams; result: GitDiffResponse };
  "git/action": { params: GitActionParams; result: GitActionResponse };
  "workspace/list": { params: WorkspaceListParams; result: WorkspaceListResponse };
  "workspace/read": { params: WorkspaceReadParams; result: WorkspaceReadResponse };
  "workspace/write": { params: WorkspaceWriteParams; result: WorkspaceWriteResponse };
  "workspace/pickDirectory": { params: WorkspacePickDirectoryParams; result: WorkspacePickDirectoryResponse };
  "workspace/pickFiles": { params: WorkspacePickFilesParams; result: WorkspacePickFilesResponse };
  "workspace/import": { params: WorkspaceImportParams; result: WorkspaceImportResponse };
  "workspace/importFromDialog": { params: WorkspaceImportFromDialogParams; result: WorkspaceImportFromDialogResponse };
  "review/start": { params: ReviewStartParams; result: ReviewStartResponse };
  "agent/spawn": { params: AgentSpawnParams; result: AgentSpawnResponse };
  "agent/list": { params: AgentListParams; result: AgentListResponse };
  "agent/wait": { params: AgentWaitParams; result: AgentWaitResponse };
  "agent/steer": { params: AgentSteerParams; result: AgentSteerResponse };
  "agent/interrupt": { params: AgentInterruptParams; result: AgentInterruptResponse };
  "agent/close": { params: AgentCloseParams; result: AgentCloseResponse };
  "skills/list": { params: SkillsListParams; result: SkillsListResponse };
  "skills/read": { params: SkillsReadParams; result: SkillsReadResponse };
  "hooks/list": { params: HooksListParams; result: HooksListResponse };
  "plugin/list": { params: PluginListParams; result: PluginListResponse };
  "plugin/install": { params: PluginInstallParams; result: PluginInstallResponse };
  "plugin/uninstall": { params: PluginUninstallParams; result: PluginUninstallResponse };
  "mcpServer/configure": { params: McpServerConfigureParams; result: McpServerConfigureResponse };
  "mcpServer/remove": { params: McpServerRemoveParams; result: McpServerRemoveResponse };
  "mcpServerStatus/list": { params: McpServerStatusListParams; result: McpServerStatusListResponse };
  "mcpServer/tools/list": { params: McpServerToolsListParams; result: McpServerToolsListResponse };
  "mcpServer/tool/call": { params: McpServerToolCallParams; result: McpServerToolCallResponse };
  "mcpServer/resources/list": { params: McpServerResourcesListParams; result: McpServerResourcesListResponse };
  "mcpServer/resource/read": { params: McpServerResourceReadParams; result: McpServerResourceReadResponse };
  "mcpServer/prompts/list": { params: McpServerPromptsListParams; result: McpServerPromptsListResponse };
  "mcpServer/prompt/get": { params: McpServerPromptGetParams; result: McpServerPromptGetResponse };
  "client/command": { params: ClientCommandParams; result: ClientCommandResponse };
  "client/command/list": { params: ClientCommandListParams; result: ClientCommandListResponse };
  "command/exec": { params: CommandExecParams; result: CommandExecResponse };
  "command/read": { params: CommandReadParams; result: CommandReadResponse };
  "command/write": { params: CommandWriteParams; result: CommandWriteResponse };
  "command/resize": { params: CommandResizeParams; result: CommandResizeResponse };
  "command/terminate": { params: CommandTerminateParams; result: CommandTerminateResponse };
  "command/list": { params: CommandListParams; result: CommandListResponse };
  "automation/create": { params: AutomationCreateParams; result: AutomationCreateResponse };
  "automation/list": { params: AutomationListParams; result: AutomationListResponse };
  "automation/delete": { params: AutomationDeleteParams; result: AutomationDeleteResponse };
  "browser/action": { params: BrowserActionParams; result: BrowserActionResponse };
  "memory/read": { params: MemoryReadParams; result: MemoryReadResponse };
  "memory/write": { params: MemoryWriteParams; result: MemoryWriteResponse };
  "memory/delete": { params: MemoryDeleteParams; result: MemoryDeleteResponse };
  "config/read": { params: ConfigReadParams; result: ConfigReadResponse };
  "config/value/write": { params: ConfigValueWriteParams; result: ConfigValueWriteResponse };
  "config/batchWrite": { params: ConfigBatchWriteParams; result: ConfigBatchWriteResponse };
  "doctor": { params: DoctorParams; result: DoctorResponse };
}
export type RpcParams<M extends RpcMethod> = RpcSchema[M]["params"];
export type RpcResult<M extends RpcMethod> = RpcSchema[M]["result"];
export type ClientRequest = {
  [M in RpcMethod]: { method: M; id: RequestId; params: RpcParams<M> };
}[RpcMethod];
export type ClientNotification =
  | { method: "initialized"; params: InitializedParams }
;
export type ServerNotification =
  | { method: "error"; params: ErrorNotificationParams }
  | { method: "thread/started"; params: ThreadStartedNotificationParams }
  | { method: "thread/name/updated"; params: ThreadNameUpdatedNotificationParams }
  | { method: "thread/goal/updated"; params: ThreadGoalUpdatedNotificationParams }
  | { method: "thread/goal/cleared"; params: ThreadGoalClearedNotificationParams }
  | { method: "thread/model/updated"; params: ThreadModelUpdatedNotificationParams }
  | { method: "thread/permissions/updated"; params: ThreadPermissionsUpdatedNotificationParams }
  | { method: "thread/archived"; params: ThreadArchivedNotificationParams }
  | { method: "thread/unarchived"; params: ThreadUnarchivedNotificationParams }
  | { method: "turn/started"; params: TurnStartedNotificationParams }
  | { method: "turn/completed"; params: TurnCompletedNotificationParams }
  | { method: "item/started"; params: ItemStartedNotificationParams }
  | { method: "item/completed"; params: ItemCompletedNotificationParams }
  | { method: "item/agentMessage/delta"; params: ItemAgentMessageDeltaNotificationParams }
  | { method: "item/reasoning/textDelta"; params: ItemReasoningTextDeltaNotificationParams }
  | { method: "item/reasoning/summaryTextDelta"; params: ItemReasoningSummaryTextDeltaNotificationParams }
  | { method: "item/commandExecution/outputDelta"; params: ItemCommandExecutionOutputDeltaNotificationParams }
  | { method: "thread/compacted"; params: ThreadCompactedNotificationParams }
  | { method: "agent/spawned"; params: AgentSpawnedNotificationParams }
;
export interface ServerRequestSchema {
  "item/commandExecution/requestApproval": { params: ItemCommandExecutionRequestApprovalParams; result: ItemCommandExecutionRequestApprovalResponse };
  "item/fileChange/requestApproval": { params: ItemFileChangeRequestApprovalParams; result: ItemFileChangeRequestApprovalResponse };
}
export type ServerRequest = {
  [M in ServerRequestMethod]: { id: RequestId; method: M; params: ServerRequestSchema[M]["params"] }
}[ServerRequestMethod];
export type RpcSuccess<M extends RpcMethod> = { id: RequestId; result: RpcResult<M> };
export type RpcFailure = { id: RequestId; error: { code: number; message: string; data?: unknown } };
export type ProtocolEvent = Event;
