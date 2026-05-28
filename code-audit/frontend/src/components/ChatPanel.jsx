import { useState, useRef, useEffect } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import CodeHighlight from './CodeHighlight'
import { auditCode, parseSSEStream } from '../api/client'

export default function ChatPanel({ projectId }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [sources, setSources] = useState([])
  const [sourcesWithContent, setSourcesWithContent] = useState([])
  const chatEndRef = useRef(null)

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  useEffect(() => {
    const handleAuditQuery = (e) => {
      handleSend(e.detail)
    }
    window.addEventListener('audit-query', handleAuditQuery)
    return () => window.removeEventListener('audit-query', handleAuditQuery)
  }, [projectId, loading])

  const handleSend = async (question) => {
    const q = question || input.trim()
    if (!q || !projectId || loading) return

    setInput('')
    setSources([])
    setSourcesWithContent([])
    setLoading(true)

    const userMsg = { role: 'user', content: q }
    setMessages(prev => [...prev, userMsg])

    try {
      const stream = await auditCode(projectId, q, true)

      let assistantContent = ''
      setMessages(prev => [...prev, { role: 'assistant', content: '' }])

      parseSSEStream(
        stream,
        (chunk) => {
          assistantContent += chunk
          setMessages(prev => {
            const updated = [...prev]
            updated[updated.length - 1] = {
              role: 'assistant',
              content: assistantContent,
            }
            return updated
          })
        },
        (srcs) => {
          setSources(srcs)
        },
        () => {
          setLoading(false)
        }
      )
    } catch (err) {
      setMessages(prev => [
        ...prev,
        { role: 'assistant', content: `❌ 审计失败: ${err.message}` },
      ])
      setLoading(false)
    }
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  return (
    <div className="chat-panel">
      <div className="panel-header">
        <h2>🛡️ 安全审计对话</h2>
        {projectId && <span className="project-id">项目: {projectId}</span>}
      </div>

      <div className="chat-messages">
        {messages.length === 0 && (
          <div className="chat-empty">
            <div className="empty-icon">🔒</div>
            <h3>代码安全审计助手</h3>
            <p>上传项目后，在此输入安全相关的疑问，AI 将基于代码上下文进行分析</p>
            <div className="example-queries">
              <p>示例问题：</p>
              <ul>
                <li>检查是否有 SQL 注入漏洞</li>
                <li>是否存在硬编码的 API 密钥？</li>
                <li>分析开源协议合规性</li>
                <li>有没有不安全的反序列化？</li>
              </ul>
            </div>
          </div>
        )}

        {messages.map((msg, i) => (
          <div key={i} className={`chat-message ${msg.role}`}>
            <div className="message-avatar">
              {msg.role === 'user' ? '👤' : '🤖'}
            </div>
            <div className="message-body">
              {msg.role === 'assistant' ? (
                <div className="markdown-body">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>
                    {msg.content}
                  </ReactMarkdown>
                </div>
              ) : (
                <p>{msg.content}</p>
              )}
            </div>
          </div>
        ))}

        {loading && (
          <div className="chat-message assistant">
            <div className="message-avatar">🤖</div>
            <div className="message-body">
              <div className="typing-indicator">
                <span></span><span></span><span></span>
              </div>
            </div>
          </div>
        )}

        <div ref={chatEndRef} />
      </div>

      {sources.length > 0 && (
        <div className="sources-section">
          <div className="sources-bar">
            <span className="sources-label">📎 关联代码片段</span>
            <span className="sources-count">{sources.length} 处</span>
          </div>
          <div className="sources-code-list">
            {sources.map((source, i) => (
              <CodeHighlight
                key={i}
                code={source.content || `// 来自 ${source.file_path}:L${source.start_line}-L${source.end_line}`}
                language={source.language || 'plaintext'}
                filePath={source.file_path}
                startLine={source.start_line}
                endLine={source.end_line}
                content={source.content}
                projectId={projectId}
                issueDescription={messages[messages.length - 1]?.content || '存在安全漏洞'}
              />
            ))}
          </div>
        </div>
      )}

      <div className="chat-input-area">
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={projectId ? '输入安全审计问题...' : '请先上传项目...'}
          disabled={!projectId || loading}
          rows={2}
        />
        <button
          className="send-btn"
          onClick={() => handleSend()}
          disabled={!input.trim() || !projectId || loading}
        >
          {loading ? '⏳' : '🚀'}
        </button>
      </div>
    </div>
  )
}
