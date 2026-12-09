
import { useEffect, useRef, useState } from 'react'
import './App.css'

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '')
  .trim()
  .replace(/\/+$/, '')

function apiUrl(path) {
  return API_BASE_URL
    ? `${API_BASE_URL}${path.replace(/^\/api/, '')}`
    : path
}

const suggestedPrompts = [
  {
    title: 'Explain a concept',
    prompt: 'Explain how APIs work using a simple everyday example.',
  },
  {
    title: 'Help me write',
    prompt: 'Help me write a friendly introduction for a project README.',
  },
  {
    title: 'Plan my next steps',
    prompt: 'Give me a beginner-friendly plan for learning Python.',
  },
]

function createId() {
  return `${Date.now().toString(36)}-${Math.random()
    .toString(36)
    .slice(2)}`
}

function App() {
  const [messages, setMessages] = useState([])
  const [draft, setDraft] = useState('')
  const [backendStatus, setBackendStatus] = useState('checking')
  const [busyId, setBusyId] = useState(null)

  const bottomRef = useRef(null)
  const abortControllerRef = useRef(null)

  useEffect(() => {
    let active = true

    async function checkBackend() {
      try {
        const response = await fetch(apiUrl('/api/health'))

        if (!response.ok) {
          throw new Error('Backend health check failed')
        }

        const result = await response.json()

        if (active) {
          setBackendStatus(
            result.status === 'healthy' ? 'online' : 'offline',
          )
        }
      } catch {
        if (active) {
          setBackendStatus('offline')
        }
      }
    }

    checkBackend()
    const intervalId = window.setInterval(checkBackend, 15000)

    return () => {
      active = false
      window.clearInterval(intervalId)
    }
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({
      behavior: 'smooth',
      block: 'end',
    })
  }, [messages])

  useEffect(
    () => () => {
      abortControllerRef.current?.abort()
    },
    [],
  )

  async function requestReply(messageText, assistantId, history) {
    const controller = new AbortController()
    abortControllerRef.current = controller
    setBusyId(assistantId)

    try {
      const response = await fetch(apiUrl('/api/chat'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: messageText,
          history,
        }),
        signal: controller.signal,
      })

      const result = await response.json().catch(() => null)

      if (!response.ok) {
        const detail =
          typeof result?.detail === 'string'
            ? result.detail
            : Array.isArray(result?.detail)
              ? result.detail.map((item) => item.msg).join(' ')
              : response.status === 502
                ? 'Could not reach the backend. Please try again shortly.'
                : 'NexaBot could not complete that request. Please try again.'

        throw new Error(detail)
      }

      if (
        typeof result?.response !== 'string' ||
        !result.response.trim()
      ) {
        throw new Error(
          'The backend returned an empty reply. Please try again.',
        )
      }

      setMessages((current) =>
        current.map((item) =>
          item.id === assistantId
            ? {
                ...item,
                content: result.response,
                pending: false,
                error: false,
              }
            : item,
        ),
      )
    } catch (error) {
      if (error.name === 'AbortError') {
        return
      }

      const errorMessage =
        error instanceof TypeError
          ? 'Could not reach the backend. Please check your connection and retry.'
          : error.message

      setMessages((current) =>
        current.map((item) =>
          item.id === assistantId
            ? {
                ...item,
                content: errorMessage,
                pending: false,
                error: true,
              }
            : item,
        ),
      )
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null
        setBusyId(null)
      }
    }
  }

  function sendMessage(text) {
    const messageText = text.trim()

    if (!messageText || busyId) {
      return
    }

    const history = messages
      .filter((item) => !item.pending && !item.error)
      .filter(
        (item) =>
          item.role === 'user' || item.role === 'assistant',
      )
      .slice(-8)
      .map(({ role, content }) => ({ role, content }))

    const assistantId = createId()

    setMessages((current) => [
      ...current,
      {
        id: createId(),
        role: 'user',
        content: messageText,
      },
      {
        id: assistantId,
        role: 'assistant',
        content: '',
        pending: true,
        retryText: messageText,
        retryHistory: history,
      },
    ])

    setDraft('')
    requestReply(messageText, assistantId, history)
  }

  function handleSubmit(event) {
    event.preventDefault()
    sendMessage(draft)
  }

  function handleKeyDown(event) {
    if (
      event.key === 'Enter' &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault()
      sendMessage(draft)
    }
  }

  function retryMessage(message) {
    if (busyId || !message.retryText) {
      return
    }

    setMessages((current) =>
      current.map((item) =>
        item.id === message.id
          ? {
              ...item,
              content: '',
              pending: true,
              error: false,
            }
          : item,
      ),
    )

    requestReply(
      message.retryText,
      message.id,
      message.retryHistory,
    )
  }

  function startNewChat() {
    abortControllerRef.current?.abort()
    abortControllerRef.current = null

    setBusyId(null)
    setMessages([])
    setDraft('')
  }

  const statusLabel = {
    checking: 'Checking backend',
    online: 'Backend online',
    offline: 'Backend offline',
  }[backendStatus]

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="/" aria-label="NexaBot home">
          <span className="brand-mark" aria-hidden="true">
            N
          </span>
          <span>NexaBot AI</span>
        </a>

        <button
          className="new-chat-button"
          onClick={startNewChat}
          type="button"
        >
          <span aria-hidden="true">+</span>
          New chat
        </button>

        <div className="sidebar-note">
          <span className="sidebar-note-icon" aria-hidden="true">
            ✦
          </span>
          <p>Your AI workspace for ideas and learning.</p>
        </div>

        <div className="sidebar-footer">
          <span className={`status-dot status-${backendStatus}`} />
          <span>{statusLabel}</span>
          <p>AI-powered help for learning, writing and coding.</p>
        </div>
      </aside>

      <main className="chat-panel">
        <header className="topbar">
          <div>
            <p className="eyebrow">YOUR AI WORKSPACE</p>
            <h1>
              {messages.length
                ? 'Conversation'
                : 'NexaBot AI - Free AI Chat Assistant'}
            </h1>
          </div>

          <div
            className={`connection-pill connection-${backendStatus}`}
          >
            <span className={`status-dot status-${backendStatus}`} />
            {statusLabel}
          </div>
        </header>

        <section
          className="conversation"
          aria-label="Chat conversation"
        >
          {messages.length === 0 ? (
            <div className="welcome">
              <div className="welcome-orb" aria-hidden="true">
                <span>✦</span>
              </div>

              <p className="eyebrow">CURIOUS? START HERE.</p>

              <h2>What can I help you explore?</h2>

              <p className="welcome-copy">
                Meet NexaBot AI, your AI chat assistant for
                learning, coding, writing and exploring new ideas.
              </p>

              <div className="seo-intro">
                <h3>What is NexaBot AI?</h3>
                <p>
                  NexaBot is an AI assistant that helps you
                  understand concepts, explore technical topics,
                  brainstorm ideas and work through everyday
                  questions.
                </p>

                <h3>How can you use NexaBot?</h3>
                <p>
                  Ask questions, learn Python, get help with
                  coding, brainstorm projects and improve your
                  writing. Start by entering a question in the
                  chat box.
                </p>
              </div>

              <div className="suggestion-grid">
                {suggestedPrompts.map((item) => (
                  <button
                    className="suggestion-card"
                    key={item.title}
                    onClick={() => sendMessage(item.prompt)}
                    type="button"
                  >
                    <span>{item.title}</span>
                    <span className="suggestion-prompt">
                      {item.prompt}
                    </span>
                    <span
                      className="suggestion-arrow"
                      aria-hidden="true"
                    >
                      ↗
                    </span>
                  </button>
                ))}
              </div>

              <p className="setup-hint">
                Ask questions and explore ideas with NexaBot AI.
              </p>
            </div>
          ) : (
            <div className="message-list" aria-live="polite">
              {messages.map((message) => (
                <article
                  className={`message-row message-${message.role}`}
                  key={message.id}
                >
                  {message.role === 'assistant' && (
                    <span
                      className="message-avatar"
                      aria-hidden="true"
                    >
                      N
                    </span>
                  )}

                  <div
                    className={`message-bubble${
                      message.error ? ' message-error' : ''
                    }`}
                  >
                    {message.pending ? (
                      <div className="thinking" role="status">
                        <span
                          className="thinking-dots"
                          aria-hidden="true"
                        >
                          <i />
                          <i />
                          <i />
                        </span>
                        <span>Thinking</span>
                      </div>
                    ) : (
                      <p>{message.content}</p>
                    )}

                    {message.error && (
                      <button
                        className="retry-button"
                        disabled={Boolean(busyId)}
                        onClick={() => retryMessage(message)}
                        type="button"
                      >
                        Retry
                      </button>
                    )}
                  </div>
                </article>
              ))}

              <div ref={bottomRef} />
            </div>
          )}
        </section>

        <div className="composer-wrap">
          <form className="composer" onSubmit={handleSubmit}>
            <label
              className="visually-hidden"
              htmlFor="chat-input"
            >
              Message NexaBot
            </label>

            <textarea
              id="chat-input"
              maxLength={4000}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Message NexaBot..."
              rows="1"
              value={draft}
            />

            <button
              aria-label="Send message"
              className="send-button"
              disabled={!draft.trim() || Boolean(busyId)}
              type="submit"
            >
              <svg viewBox="0 0 20 20" aria-hidden="true">
                <path d="M10 15V5m0 0L6 9m4-4 4 4" />
              </svg>
            </button>
          </form>

          <p className="composer-hint">
            Enter to send <span>·</span> Shift + Enter for a new line
          </p>
        </div>
      </main>
    </div>
  )
}

export default App
