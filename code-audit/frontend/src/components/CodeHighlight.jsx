import { useEffect, useRef, useState } from 'react'
import hljs from 'highlight.js'
import FixPreview from './FixPreview'
import api from '../api/client'

const LANGUAGE_MAP = {
  python: 'python',
  javascript: 'javascript',
  typescript: 'typescript',
  java: 'java',
  go: 'go',
  rust: 'rust',
  c: 'c',
  cpp: 'cpp',
  csharp: 'csharp',
  ruby: 'ruby',
  php: 'php',
  swift: 'swift',
  kotlin: 'kotlin',
  scala: 'scala',
  bash: 'bash',
  sql: 'sql',
  html: 'xml',
  css: 'css',
}

export default function CodeHighlight({
  code,
  language,
  filePath,
  startLine,
  endLine,
  highlightLines = [],
  projectId,
  content,
  issueDescription,
  onFixApplied,
  showFixButton = true,
}) {
  const codeRef = useRef(null)
  const [showFixPreview, setShowFixPreview] = useState(false)

  useEffect(() => {
    if (codeRef.current) {
      delete codeRef.current.dataset.highlighted
      hljs.highlightElement(codeRef.current)
    }
  }, [code, language])

  const lang = LANGUAGE_MAP[language] || 'plaintext'
  const lines = code.split('\n')

  const sourceData = {
    file_path: filePath,
    start_line: startLine,
    end_line: endLine,
    language,
    content: content || code,
  }

  const handleFixClick = (e) => {
    e.stopPropagation()
    setShowFixPreview(true)
  }

  const handleFixSuccess = (result) => {
    onFixApplied?.(result)
  }

  return (
    <div className="code-block-wrapper">
      <div className="code-block">
        {filePath && (
          <div className="code-header">
            <span className="code-path">{filePath}</span>
            {startLine && endLine && (
              <span className="code-lines">L{startLine}-L{endLine}</span>
            )}
            <span className="code-lang">{language}</span>
            {showFixButton && projectId && (
              <button
                className="fix-btn"
                onClick={handleFixClick}
                title="一键修复此代码段的安全漏洞"
              >
                🔧 一键修复
              </button>
            )}
          </div>
        )}
        <div className="code-body">
          <div className="line-numbers">
            {lines.map((_, i) => {
              const lineNum = (startLine || 1) + i
              const isHighlighted = highlightLines.includes(lineNum)
              return (
                <span
                  key={i}
                  className={`line-num ${isHighlighted ? 'highlighted-line' : ''}`}
                >
                  {lineNum}
                </span>
              )
            })}
          </div>
          <pre className="code-content">
            <code ref={codeRef} className={`language-${lang}`}>
              {code}
            </code>
          </pre>
        </div>
      </div>

      {showFixPreview && (
        <FixPreview
          projectId={projectId}
          source={sourceData}
          issueDescription={issueDescription || '代码存在潜在的安全漏洞，需要修复'}
          onClose={() => setShowFixPreview(false)}
          onSuccess={handleFixSuccess}
          api={api}
        />
      )}
    </div>
  )
}
