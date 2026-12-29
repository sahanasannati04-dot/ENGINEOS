
const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  "http://127.0.0.1:8000/api/v1"
).replace(/\/+$/, "");

const TOKEN_KEY = "engineos_access_token";

export type JsonObject = Record<string, unknown>;

export interface User {
  id: number;
  email: string;
  full_name: string;
  is_active: boolean;
  is_superuser: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type?: string;
}

export interface Project {
  id: number;
  name: string;
  description: string | null;
  status: string;
  owner_id: number;
  created_at: string;
  updated_at: string;
}

export interface Repository {
  id: number;
  name: string;
  url: string;
  default_branch: string;
  language: string | null;
  status: string;
  workspace_id?: string | null;
  project_id: number;
  created_at: string;
  updated_at: string;
}

export interface RepositoryCreate {
  name: string;
  url: string;
  default_branch?: string;
  language?: string | null;
}

export interface Conversation {
  id: number;
  user_id: number;
  repository_id: number | null;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessage {
  id: number;
  conversation_id: number;
  role: string;
  content: string;
  tool_steps?: AgentToolStep[] | null;
  sources?: RepositorySource[] | null;
  created_at: string;
}

export interface ConversationDetail extends Conversation {
  messages: ConversationMessage[];
}

export interface AgentToolStep {
  step: number;
  tool_name: string;
  arguments: JsonObject;
  result: unknown;
}

export interface AgentResponse {
  repository_id: number;
  question: string;
  answer: string;
  intent: string;
  intent_confidence: number;
  steps: AgentToolStep[];
}

export interface RepositorySource {
  path: string;
  symbol_name: string | null;
  start_line: number | null;
  end_line: number | null;
  chunk_type: string;
  relevance_score: number;
}

export interface RepositoryAnswer {
  repository_id: number;
  question: string;
  answer: string;
  intent: string;
  intent_confidence: number;
  sources: RepositorySource[];
}

export interface CodeProposal {
  repository_path?: string;
  file_path: string;
  original_content: string;
  proposed_content: string;
  diff: string;
  is_new_file?: boolean;
}

export interface ModificationResult {
  repository_id: number;
  modification_id: number;
  file_path?: string;
  status: string;
  applied?: boolean;
  rolled_back?: boolean;
  approval_required?: boolean;
  is_new_file?: boolean;
  recovery_status?: string;
  validation?: JsonObject;
  corrective_modification_id?: number | null;
  next_action?: string;
}

export interface WorkflowTask {
  task_id: number;
  position: number;
  title: string;
  description: string;
  stage: string;
  status: string;
  dependencies: number[];
  acceptance_criteria: string[];
  attempts: number;
  result: JsonObject | null;
  error_message: string | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface EngineeringWorkflow {
  workflow_id: number;
  repository_id: number;
  requirement: string;
  objective: string;
  status: string;
  plan: JsonObject;
  approval_required: boolean;
  progress: number;
  total_tasks: number;
  completed_tasks: number;
  final_report: JsonObject | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  tasks: WorkflowTask[];
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public detail?: unknown
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function getToken(): string | null {
  if (typeof window === "undefined") {
    return null;
  }

  return window.sessionStorage.getItem(TOKEN_KEY);
}

export function saveToken(token: string): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.setItem(TOKEN_KEY, token);
  }
}

export function clearToken(): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.removeItem(TOKEN_KEY);
  }
}

function getErrorMessage(
  detail: unknown,
  fallback: string
): string {
  if (typeof detail === "string") {
    return detail;
  }

  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (item && typeof item === "object") {
          const error = item as JsonObject;
          return String(error.msg || "Invalid input");
        }

        return String(item);
      })
      .join("; ");
  }

  return fallback;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  authenticated = true
): Promise<T> {
  const headers = new Headers(options.headers);

  headers.set("Accept", "application/json");

  if (
    options.body &&
    !(options.body instanceof URLSearchParams) &&
    !(options.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }

  if (authenticated) {
    const token = getToken();

    if (!token) {
      throw new ApiError("Please sign in first.", 401);
    }

    headers.set("Authorization", `Bearer ${token}`);
  }

  let response: Response;
  let text: string;

  const method = (options.method || "GET").toUpperCase();
  const timeoutMs =
    method === "GET" || method === "HEAD"
      ? 30000
      : 300000;

  const timeoutSignal = AbortSignal.timeout(timeoutMs);

  const signal = options.signal
    ? AbortSignal.any([options.signal, timeoutSignal])
    : timeoutSignal;

  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers,
      signal,
      cache: "no-store",
    });

    text = await response.text();

  } catch {
    if (timeoutSignal.aborted) {
      throw new ApiError(
        "Request timed out. Check the operation status before retrying.",
        408
      );
    }

    if (options.signal?.aborted) {
      throw new ApiError(
        "Request cancelled.",
        0
      );
    }

    throw new ApiError(
      "Unable to connect to the backend. Check the server connection.",
      0
    );
  }

  let data: unknown = null;

  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }

  if (!response.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data
        ? (data as JsonObject).detail
        : data;

    throw new ApiError(
      getErrorMessage(
        detail,
        `Request failed (${response.status}).`
      ),
      response.status,
      detail
    );
  }

  return data as T;
}

function post<T>(
  path: string,
  body?: unknown
): Promise<T> {
  return request<T>(path, {
    method: "POST",
    ...(body !== undefined
      ? { body: JSON.stringify(body) }
      : {}),
  });
}

function conversationQuery(
  conversationId?: number | null
): string {
  return conversationId != null
    ? `?conversation_id=${encodeURIComponent(conversationId)}`
    : "";
}

function modificationPath(
  projectId: number,
  repositoryId: number,
  modificationId: number
): string {
  return (
    `/agent-questions/${projectId}/${repositoryId}` +
    `/modifications/${modificationId}`
  );
}

export const engineApi = {
  // Health

  health(): Promise<JsonObject> {
    return request<JsonObject>("/health", {}, false);
  },

  // Authentication

  register(
    email: string,
    fullName: string,
    password: string
  ): Promise<JsonObject> {
    return request<JsonObject>(
      "/auth/register",
      {
        method: "POST",
        body: JSON.stringify({
          email,
          full_name: fullName,
          password,
        }),
      },
      false
    );
  },

  async login(
    email: string,
    password: string
  ): Promise<TokenResponse> {
    const body = new URLSearchParams({
      username: email,
      password,
    });

    const result = await request<TokenResponse>(
      "/auth/login",
      {
        method: "POST",
        headers: {
          "Content-Type":
            "application/x-www-form-urlencoded",
        },
        body,
      },
      false
    );

    saveToken(result.access_token);

    return result;
  },

  me(): Promise<User> {
    return request<User>("/auth/me");
  },

  logout(): void {
    clearToken();
  },

  // Projects

  listProjects(): Promise<Project[]> {
    return request<Project[]>("/projects");
  },

  createProject(
    name: string,
    description?: string
  ): Promise<Project> {
    return post<Project>("/projects", {
      name,
      description: description || null,
    });
  },

  // Repositories

  createRepository(
    projectId: number,
    repository: RepositoryCreate
  ): Promise<Repository> {
    return post<Repository>(
      `/repositories/${projectId}`,
      {
        ...repository,
        default_branch:
          repository.default_branch || "main",
      }
    );
  },

  listRepositories(
    projectId: number
  ): Promise<Repository[]> {
    return request<Repository[]>(
      `/repositories/project/${projectId}`
    );
  },

  getRepository(
    repositoryId: number
  ): Promise<Repository> {
    return request<Repository>(
      `/repositories/${repositoryId}`
    );
  },

  retryRepository(repositoryId: number): Promise<Repository> {
    return request<Repository>(
      `/repositories/${repositoryId}/retry`,
      { method: "POST" }
    );
  },

  deleteRepository(
    repositoryId: number
  ): Promise<void> {
    return request<void>(
      `/repositories/${repositoryId}`,
      { method: "DELETE" }
    );
  },

  verifyRepository(
    repositoryId: number
  ): Promise<JsonObject> {
    return request<JsonObject>(
      `/repositories/${repositoryId}/verify`
    );
  },

  // Repository intelligence

  askRepository(
    projectId: number,
    repositoryId: number,
    question: string,
    conversationId?: number | null
  ): Promise<RepositoryAnswer> {
    return post<RepositoryAnswer>(
      `/repository-questions/${projectId}/${repositoryId}` +
        conversationQuery(conversationId),
      { question }
    );
  },

  // AI engineering agent

  askAgent(
    projectId: number,
    repositoryId: number,
    question: string,
    conversationId?: number | null
  ): Promise<AgentResponse> {
    return post<AgentResponse>(
      `/agent-questions/${projectId}/${repositoryId}` +
        conversationQuery(conversationId),
      { question }
    );
  },

  // Controlled code modifications

  approveModification(
    projectId: number,
    repositoryId: number,
    modificationId: number
  ): Promise<ModificationResult> {
    return post<ModificationResult>(
      modificationPath(
        projectId,
        repositoryId,
        modificationId
      ) + "/approve"
    );
  },

  rejectModification(
    projectId: number,
    repositoryId: number,
    modificationId: number
  ): Promise<ModificationResult> {
    return post<ModificationResult>(
      modificationPath(
        projectId,
        repositoryId,
        modificationId
      ) + "/reject"
    );
  },

  rollbackModification(
    projectId: number,
    repositoryId: number,
    modificationId: number
  ): Promise<ModificationResult> {
    return post<ModificationResult>(
      modificationPath(
        projectId,
        repositoryId,
        modificationId
      ) + "/rollback"
    );
  },

  resolveRecovery(
    projectId: number,
    repositoryId: number,
    modificationId: number
  ): Promise<ModificationResult> {
    return post<ModificationResult>(
      modificationPath(
        projectId,
        repositoryId,
        modificationId
      ) + "/resolve-recovery"
    );
  },

  // Conversations

  createConversation(
    repositoryId: number,
    title?: string
  ): Promise<Conversation> {
    return post<Conversation>("/conversations", {
      repository_id: repositoryId,
      title: title || null,
    });
  },

  getConversation(
    conversationId: number
  ): Promise<ConversationDetail> {
    return request<ConversationDetail>(
      `/conversations/${conversationId}`
    );
  },

  createConversationMessage(
    conversationId: number,
    role: string,
    content: string
  ): Promise<ConversationMessage> {
    const query = new URLSearchParams({
      role,
      content,
    });

    return post<ConversationMessage>(
      `/conversations/${conversationId}/messages?${query}`
    );
  },

  // Engineering workflows

  createWorkflow(
    repositoryId: number,
    requirement: string
  ): Promise<EngineeringWorkflow> {
    return post<EngineeringWorkflow>(
      `/engineering-workflows/repository/${repositoryId}`,
      { requirement }
    );
  },

  listWorkflows(
    repositoryId: number
  ): Promise<EngineeringWorkflow[]> {
    return request<EngineeringWorkflow[]>(
      `/engineering-workflows/repository/${repositoryId}`
    );
  },

  getWorkflow(
    workflowId: number
  ): Promise<EngineeringWorkflow> {
    return request<EngineeringWorkflow>(
      `/engineering-workflows/${workflowId}`
    );
  },

  approveWorkflow(
    workflowId: number
  ): Promise<EngineeringWorkflow> {
    return post<EngineeringWorkflow>(
      `/engineering-workflows/${workflowId}/approve`
    );
  },

  executeNextTask(
    workflowId: number
  ): Promise<EngineeringWorkflow> {
    return post<EngineeringWorkflow>(
      `/engineering-workflows/${workflowId}/execute-next`
    );
  },

  executeWorkflow(
    workflowId: number
  ): Promise<EngineeringWorkflow> {
    return post<EngineeringWorkflow>(
      `/engineering-workflows/${workflowId}/execute`
    );
  },

  reconcileWorkflow(
    workflowId: number
  ): Promise<EngineeringWorkflow> {
    return post<EngineeringWorkflow>(
      `/engineering-workflows/${workflowId}/reconcile`
    );
  },

  resumeWorkflow(
    workflowId: number
  ): Promise<EngineeringWorkflow> {
    return post<EngineeringWorkflow>(
      `/engineering-workflows/${workflowId}/resume`
    );
  },

  retryWorkflowTask(
    workflowId: number,
    taskId: number
  ): Promise<EngineeringWorkflow> {
    return post<EngineeringWorkflow>(
      `/engineering-workflows/${workflowId}/tasks/${taskId}/retry`
    );
  },
};

export default engineApi;





export interface ModificationSummary {
  modification_id: number;
  repository_id: number;
  parent_modification_id: number | null;
  file_path: string;
  status: string;
  is_new_file: boolean;
  approval_required: boolean;
  recovery_attempt: number;
  recovery_status: string;
  created_at: string;
  updated_at: string;
  approved_at: string | null;
  applied_at: string | null;
  rolled_back_at: string | null;
}

export interface ModificationReview
  extends ModificationSummary {
  original_content: string;
  proposed_content: string;
  applied_content: string | null;
  diff: string;
}

export function listRepositoryConversations(
  repositoryId: number,
): Promise<Conversation[]> {
  return request<Conversation[]>(
    `/conversations/repository/${repositoryId}`,
  );
}

export function listRepositoryModifications(
  projectId: number,
  repositoryId: number,
): Promise<ModificationSummary[]> {
  return request<ModificationSummary[]>(
    `/agent-questions/${projectId}/${repositoryId}/modifications`,
  );
}

export function getModificationReview(
  projectId: number,
  repositoryId: number,
  modificationId: number,
): Promise<ModificationReview> {
  return request<ModificationReview>(
    `/agent-questions/${projectId}/${repositoryId}/modifications/${modificationId}`,
  );
}
