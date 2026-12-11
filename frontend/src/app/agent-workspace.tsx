
"use client";

import SafeMarkdown from "./safe-markdown";

import {
  useState,
  useEffect,
  useCallback,
  type FormEvent,
} from "react";

import engineApi, {
  listRepositoryConversations,
  type Conversation,
  type Repository,
  type AgentToolStep,
  type RepositorySource,
} from "@/lib/engine-api";

interface Props {
  projectId: number;
  repository: Repository;
}

interface Message {
  role: "user" | "assistant";
  content: string;
  steps?: AgentToolStep[];
  sources?: RepositorySource[];
}

export default function AgentWorkspace({
  projectId,
  repository,
}: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState<"agent" | "repository">(
    "agent"
  );

  const [conversationId, setConversationId] =
    useState<number | null>(null);

  const [historyId, setHistoryId] = useState("");
  const [history, setHistory] = useState<Conversation[]>([]);
  const [historyError, setHistoryError] = useState("");

  const refreshHistory = useCallback(async () => {
    try {
      const items = await listRepositoryConversations(
        repository.id
      );
      setHistory(items);
      setHistoryError("");
    } catch (err) {
      setHistoryError(
        err instanceof Error
          ? err.message
          : "Unable to load conversation history."
      );
    }
  }, [repository.id]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void refreshHistory();
    }, 0);

    return () => window.clearTimeout(timer);
  }, [refreshHistory]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function sendQuestion(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    const request = question.trim();

    if (!request || busy) return;

    setBusy(true);
    setError("");
    setQuestion("");

    setMessages((previous) => [
      ...previous,
      { role: "user", content: request },
    ]);

    let activeConversationId = conversationId;

    try {

      if (activeConversationId === null) {
        const conversation =
          await engineApi.createConversation(
            repository.id,
            request.slice(0, 100)
          );

        activeConversationId = conversation.id;

        setConversationId(conversation.id);
      }

      if (mode === "agent") {
        const result = await engineApi.askAgent(
          projectId,
          repository.id,
          request,
          activeConversationId
        );

        setMessages((previous) => [
          ...previous,
          {
            role: "assistant",
            content: result.answer,
            steps: result.steps,
          },
        ]);
      } else {
        const result = await engineApi.askRepository(
          projectId,
          repository.id,
          request,
          activeConversationId
        );

        setMessages((previous) => [
          ...previous,
          {
            role: "assistant",
            content: result.answer,
            sources: result.sources,
          },
        ]);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "The AI request failed."
      );

      setQuestion(request);

      if (activeConversationId !== null) {
        try {
          const saved = await engineApi.getConversation(
            activeConversationId
          );

          setMessages(
            saved.messages
              .filter(
                (item) =>
                  item.role === "user" ||
                  item.role === "assistant"
              )
              .map((item) => ({
                role: item.role as "user" | "assistant",
                content: item.content,
                steps: item.tool_steps ?? undefined,
                sources: item.sources ?? undefined,
              }))
          );
        } catch {
          setMessages((previous) => previous.slice(0, -1));
        }
      } else {
        setMessages((previous) => previous.slice(0, -1));
      }
    } finally {
      setBusy(false);
      void refreshHistory();
    }
  }

  async function loadConversation() {
    const id = Number(historyId);

    if (!Number.isSafeInteger(id) || id <= 0) {
      setError("Enter a valid conversation ID.");
      return;
    }

    setBusy(true);
    setError("");

    try {
      const result =
        await engineApi.getConversation(id);

      if (result.repository_id !== repository.id) {
        throw new Error(
          "This conversation belongs to another repository."
        );
      }

      setMessages(
        result.messages
          .filter(
            (message) =>
              message.role === "user" ||
              message.role === "assistant"
          )
          .map((message) => ({
            role: message.role as "user" | "assistant",
            content: message.content,
            steps: message.tool_steps ?? undefined,
            sources: message.sources ?? undefined,
          }))
      );

      setConversationId(result.id);
      setHistoryId("");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to load conversation."
      );
    } finally {
      setBusy(false);
    }
  }

  function newConversation() {
    setMessages([]);
    setConversationId(null);
    setQuestion("");
    setError("");
  }

  return (
    <section
      className="panel agent-workspace"
      id="agent-workspace"
    >
      <div className="panel-heading">
        <div>
          <h2>AI Engineering Agent</h2>
          <p>Active repository: {repository.name}</p>
        </div>

        <button
          className="subtle-button"
          disabled={busy}
          onClick={newConversation}
        >
          New conversation
        </button>
      </div>

      <div className="agent-toolbar">
        <button
          className={
            mode === "agent"
              ? "primary-button"
              : "subtle-button"
          }
          disabled={busy}
          onClick={() => setMode("agent")}
        >
          Engineering agent
        </button>

        <button
          className={
            mode === "repository"
              ? "primary-button"
              : "subtle-button"
          }
          disabled={busy}
          onClick={() => setMode("repository")}
        >
          Repository Q&A
        </button>
      </div>

      <div className="agent-history">
        <label htmlFor="saved-conversation">
          Saved conversations
        </label>

        <select
          id="saved-conversation"
          value={historyId}
          disabled={busy}
          onChange={(event) =>
            setHistoryId(event.target.value)
          }
        >
          <option value="">
            Select a conversation
          </option>

          {history.map((item) => (
            <option
              key={item.id}
              value={String(item.id)}
            >
              #{item.id} - {item.title || "Untitled conversation"}
            </option>
          ))}
        </select>

        <button
          type="button"
          className="subtle-button"
          disabled={busy}
          onClick={() => void refreshHistory()}
        >
          Refresh history
        </button>

        {historyError && (
          <p role="alert" className="project-error">
            {historyError}
          </p>
        )}

        <p>
          Conversation ID:{" "}
          {conversationId ?? "New conversation"}
        </p>

        <input
          type="number"
          min="1"
          aria-label="Conversation ID"
          placeholder="Previous conversation ID"
          value={historyId}
          disabled={busy}
          onChange={(event) =>
            setHistoryId(event.target.value)
          }
        />

        <button
          className="subtle-button"
          disabled={busy || !historyId}
          onClick={() => void loadConversation()}
        >
          Load history
        </button>
      </div>

      {error && (
        <p
          className="project-message project-error"
          role="alert"
        >
          {error}
        </p>
      )}

      <div
        className="agent-messages"
        aria-live="polite"
      >
        {messages.length === 0 && (
          <div className="agent-empty">
            <h3>What would you like to build?</h3>

            <p>
              Explore your repository, investigate bugs,
              generate tests or prepare code changes.
            </p>

            <div className="agent-suggestions">
              {[
                "Explain the repository architecture.",
                "Identify potential bugs in this repository.",
                "Analyze the important functions and classes.",
                "Suggest improvements to the existing tests.",
              ].map((suggestion) => (
                <button
                  key={suggestion}
                  className="subtle-button"
                  disabled={busy}
                  onClick={() => setQuestion(suggestion)}
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((message, index) => (
          <article
            key={index}
            className={`agent-message ${message.role}`}
          >
            <strong>
              {message.role === "user"
                ? "You"
                : "ENGINEOS"}
            </strong>

            <div className="agent-message-content">
              {message.role === "assistant" ? (
                <SafeMarkdown content={message.content} />
              ) : (
                message.content
              )}
            </div>

            {message.sources &&
              message.sources.length > 0 && (
                <div className="agent-sources">
                  <h4>Repository sources</h4>

                  {message.sources.map(
                    (source, sourceIndex) => (
                      <div
                        className="agent-source"
                        key={sourceIndex}
                      >
                        <strong>{source.path}</strong>

                        <p>
                          {source.symbol_name ||
                            "Repository content"}
                        </p>

                        <small>
                          Lines {source.start_line ?? "?"}
                          {" - "}
                          {source.end_line ?? "?"}
                        </small>
                      </div>
                    )
                  )}
                </div>
              )}

            {message.steps &&
              message.steps.length > 0 && (
                <details className="agent-tool-results">
                  <summary>
                    Tool execution (
                    {message.steps.length})
                  </summary>

                  {message.steps.map((step, stepIndex) => (
                    <div
                      key={stepIndex}
                      className="agent-tool-step"
                    >
                      <strong>
                        Step {step.step}: {step.tool_name}
                      </strong>

                      <pre>
                        {JSON.stringify(
                          step.result,
                          null,
                          2
                        )}
                      </pre>
                    </div>
                  ))}
                </details>
              )}
          </article>
        ))}

        {busy && (
          <p className="agent-processing">
            ENGINEOS is processing your request...
          </p>
        )}
      </div>

      <form
        className="agent-input-form"
        onSubmit={sendQuestion}
      >
        <textarea
          value={question}
          disabled={busy}
          aria-label="Engineering question"
          placeholder="Ask ENGINEOS about your repository..."
          rows={4}
          onChange={(event) =>
            setQuestion(event.target.value)
          }
        />

        <button
          type="submit"
          className="primary-button"
          disabled={busy || !question.trim()}
        >
          {busy ? "Processing..." : "Send request"}
        </button>
      </form>

      <p className="agent-safety-note">
        Proposed code changes require explicit approval
        before they can be applied.
      </p>
    </section>
  );
}
