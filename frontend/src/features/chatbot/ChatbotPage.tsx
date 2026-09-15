import { Dispatch, FormEvent, SetStateAction, useEffect, useRef, useState } from "react";
import { api } from "../../api/client";

export interface Exchange {
  question: string;
  answer: string;
  cached: boolean;
  sourceCount: number;
}

// Shown in place of the answer while waiting for the first streamed token —
// the LLM call is the slow step (see llm_gemini.py), so this fills that gap
// with football-flavoured "thinking" text instead of a blank bubble.
const THINKING_WORDS = [
  "Reading the play…",
  "Lining up the pass…",
  "Checking the offside line…",
  "Taking a touch…",
  "Splitting the defence…",
  "Finding the through ball…",
  "Tracking back…",
  "Scanning the pitch…",
  "Weighing the options…",
  "Playing it short…",
  "Setting the wall…",
  "Checking VAR…",
];

interface ChatbotPageProps {
  conversationId: string | null;
  setConversationId: Dispatch<SetStateAction<string | null>>;
  exchanges: Exchange[];
  setExchanges: Dispatch<SetStateAction<Exchange[]>>;
}

// CLAUDE.md §7 query lifecycle — this page is a thin client over
// POST /chatbot/query; all of the actual pipeline (cache, guardrails,
// retrieval, re-ranking, live-match context) lives in chatbot-service.
// conversationId/exchanges are owned by Shell (App.tsx), not local state,
// so the conversation survives switching to another tab and back — this
// component would otherwise unmount on every tab switch (App.tsx only
// renders the active tab) and lose everything held in local useState.
export function ChatbotPage({ conversationId, setConversationId, exchanges, setExchanges }: ChatbotPageProps) {
  const [question, setQuestion] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [thinkingWord, setThinkingWord] = useState(THINKING_WORDS[0]);
  const threadEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    threadEndRef.current?.scrollIntoView({ block: "end" });
  }, [exchanges]);

  useEffect(() => {
    if (!pending) return;
    setThinkingWord(THINKING_WORDS[Math.floor(Math.random() * THINKING_WORDS.length)]);
    const interval = setInterval(() => {
      setThinkingWord((prev) => {
        const remaining = THINKING_WORDS.filter((w) => w !== prev);
        return remaining[Math.floor(Math.random() * remaining.length)];
      });
    }, 1400);
    return () => clearInterval(interval);
  }, [pending]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!question.trim() || pending) return;
    const asked = question.trim();
    setQuestion("");
    setPending(true);
    setError(null);
    try {
      // Streamed: "meta" opens a new exchange with an empty answer, each
      // "token" appends to it — renders as a typewriter effect instead of
      // waiting for the full answer (chatbot-service now streams ND-JSON;
      // see app/routers/chatbot.py). Only one submission is ever in flight
      // (the form is disabled while pending), so updating "the last
      // exchange" on each token is unambiguous.
      await api.chatbotQueryStream({ conversation_id: conversationId, question: asked }, (event) => {
        if (event.type === "meta") {
          setConversationId(event.conversation_id);
          setExchanges((prev) => [
            ...prev,
            { question: asked, answer: "", cached: event.cached, sourceCount: event.retrieved_chunk_ids.length },
          ]);
        } else if (event.type === "token") {
          setExchanges((prev) => {
            if (prev.length === 0) return prev;
            const last = prev[prev.length - 1];
            return [...prev.slice(0, -1), { ...last, answer: last.answer + event.text }];
          });
        }
      });
    } catch (err) {
      const message = err instanceof Error ? err.message : "Something went wrong";
      if (message.startsWith("429")) {
        setError("You're asking too fast — please wait a moment before trying again.");
      } else {
        setError(message);
      }
    } finally {
      setPending(false);
    }
  }

  async function handleClear() {
    if (exchanges.length === 0 && !conversationId) return;
    if (!window.confirm("Clear this conversation? This can't be undone.")) return;
    setError(null);
    try {
      if (conversationId) {
        await api.deleteChatbotConversation(conversationId);
      }
    } catch (err) {
      // Best-effort: even if the server-side delete fails (e.g. already
      // gone), still reset the visible thread — the user asked to clear it.
      const message = err instanceof Error ? err.message : "Something went wrong";
      setError(message);
    } finally {
      setConversationId(null);
      setExchanges([]);
    }
  }

  return (
    <section className="playmaker">
      <div className="playmaker-header">
        <span className="playmaker-icon">&#9099;</span>
        <h2>Playmaker</h2>
        {(exchanges.length > 0 || conversationId) && (
          <button type="button" className="playmaker-clear-btn" onClick={handleClear}>
            Clear conversation
          </button>
        )}
      </div>
      <p className="playmaker-subtitle">ask anything about football</p>

      <div className="playmaker-thread">
        {exchanges.length === 0 && <p className="muted">No questions yet — ask something below.</p>}
        {exchanges.map((ex, i) => {
          const isThinking = pending && i === exchanges.length - 1 && ex.answer === "";
          return (
            <div key={i} className="chatbot-exchange">
              <div className="bubble-row mine">
                <div className="bubble">{ex.question}</div>
              </div>
              <div className="playmaker-bot-row">
                <span className="playmaker-bot-avatar">&#9099;</span>
                <div className="playmaker-bot-content">
                  <div className="bubble">
                    <span className={isThinking ? "chat-content thinking" : "chat-content"}>
                      {isThinking ? thinkingWord : ex.answer}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          );
        })}
        <div ref={threadEndRef} />
      </div>

      {error && <p className="error">{error}</p>}
      <form className="playmaker-input-bar" onSubmit={handleSubmit}>
        <input
          placeholder="Ask a football question…"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          disabled={pending}
        />
        <button type="submit" className="send-btn" aria-label="Ask" disabled={pending}>
          {pending ? "…" : <>&uarr;</>}
        </button>
      </form>
    </section>
  );
}
